"""Watches what websites do in a browser of their own: what they look up, what they keep, and which companies they bring along.

Nothing is changed in the user's own browsers, and none of it is sent anywhere. The values of cookies are only looked at
to tell an ID from a setting, and never kept.
"""
from __future__ import annotations

import json
import logging
import re
import secrets
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable
from urllib.parse import unquote, urlsplit

from webinsights.companies import place_of
from webinsights.devtools import Browser, Closed, Refused
from webinsights.sites import host_of, is_local, site_of

log = logging.getLogger("webinsights.watch")
HOOK = Path(__file__).with_name("hook.js").read_text(encoding="utf-8")

# Seconds. Pages with many adverts keep bringing in more for minutes; after 20 seconds about nine tenths of it has been seen.
LOADING, SHORTEST, LONGEST, QUIET = 25, 5, 20, 2.5
TRYING = 40             # seconds after which no other way of opening a website is tried
MOST = 5000             # of everything a website can make long
SCREEN = (1536, 864)    # of the hidden browser: a common size

# Every website's own script can be made to say these, so nothing else is believed
LOOKUPS = frozenset("""browser language processor memory touch plugins wish battery programs version connection screen timezone devices voices
keyboard disk address origin payment graphics drawing sound fonts location camera microphone screenshare notifications clipboard hardware idle
cookies_read cookies_set storage_read storage_set database files background typing mouse motion fields local extensions""".split())


class CannotOpen(Exception):
    """The message is shown to the user. unsafe: a browser would warn before opening it."""

    def __init__(self, message: str, unsafe: bool = False):
        super().__init__(message)
        self.unsafe = unsafe


def clean_address(text: str) -> str:
    """What someone types as an address: takealot.com, or a whole one copied from a browser."""
    given = text.strip()
    if not given or len(given) > 2000 or any(c.isspace() or ord(c) < 32 for c in given):
        raise CannotOpen("Type the address of a website, such as example.com.")
    if "://" not in given:
        given = "https://" + given
    try:
        parts = urlsplit(given)
        host, _ = parts.hostname or "", parts.port
    except ValueError:
        host, parts = "", None
    if not host or parts.scheme not in ("http", "https"):
        raise CannotOpen("That isn't the address of a website.")
    if "." not in host.strip(".") and not is_local(host):
        raise CannotOpen(f"“{host}” isn't a whole address. Did you mean {host}.com?")
    if parts.username is not None or parts.password is not None:
        raise CannotOpen("Leave the sign-in out of the address.")
    return parts._replace(fragment="", path=parts.path or "/").geturl()


@dataclass
class Other:
    """Another website that a page brings along."""
    requests: int = 0
    bytes: int = 0
    kinds: set[str] = field(default_factory=set)
    places: set[str] = field(default_factory=set)       # its parts, as far as they do different things: see companies.place_of
    plain: bool = False         # asked without encryption
    cookies: set[str] = field(default_factory=set)      # names of cookies that went along with a request
    told: set[str] = field(default_factory=set)         # facts about the computer that were seen on their way to it


@dataclass
class Seen:
    """Everything one website did while it was watched."""
    site: str
    host: str = ""
    started: float = field(default_factory=time.time)
    last: float = field(default_factory=time.time)
    pages: int = 0
    encrypted: bool | None = None
    certificate: dict = field(default_factory=dict)
    status: int = 0
    problem: str = ""
    lookups: dict[tuple[str, str], set[str]] = field(default_factory=dict)      # (what, whose script) -> names
    others: dict[str, Other] = field(default_factory=dict)
    set_cookies: dict[tuple[str, str], set[str]] = field(default_factory=dict)      # (host, name) -> whose script or server
    cookies: list[dict] = field(default_factory=list)
    storage: dict = field(default_factory=dict)
    saved: list[int] = field(default_factory=lambda: [0, 0])       # files kept in the cache, and their size
    hops: set[str] = field(default_factory=set)         # websites it passed through on the way here

    def note(self, what: str, who: str, name: str = "") -> None:
        if (what, who) not in self.lookups and len(self.lookups) >= MOST:
            return
        names = self.lookups.setdefault((what, who), set())
        if name and len(names) < 200:
            names.add(name)

    def other(self, site: str) -> Other:
        return self.others.setdefault(site, Other()) if site in self.others or len(self.others) < MOST else Other()

    def summary(self) -> dict:
        return {"site": self.site, "host": self.host, "started": self.started, "seconds": round(self.last - self.started, 1), "pages": self.pages,
                "encrypted": self.encrypted, "certificate": self.certificate, "status": self.status, "problem": self.problem,
                "lookups": [{"what": what, "who": who, "names": sorted(names)} for (what, who), names in sorted(self.lookups.items())],
                "others": [{"site": site, "requests": o.requests, "bytes": o.bytes, "kinds": sorted(o.kinds), "places": sorted(o.places), "plain": o.plain, "cookies": len(o.cookies),
                            "told": sorted(o.told)} for site, o in sorted(self.others.items(), key=lambda entry: -entry[1].requests)],
                "cookies": self.cookies, "storage": {**self.storage, "saved": self.saved[0], "saved_bytes": self.saved[1]}, "hops": sorted(self.hops)}


@dataclass
class Request:
    seen: Seen
    host: str
    visit: "Visit"
    kept: bool = False      # its answer stays in the browser's cache


@dataclass
class Tab:
    target: str         # also the id of its main frame
    visit: "Visit"
    session: str
    site: str = ""
    address: str = ""
    loaded: float = 0
    failed: str = ""
    documents: dict[str, dict] = field(default_factory=dict)       # answers that may become the page in this tab
    sites: dict[str, str] = field(default_factory=dict)            # a page that was in this tab -> its website
    ready: threading.Event = field(default_factory=threading.Event)       # everything is in place to watch it


class Visit:
    """One clean start: its own cookies and storage, which nothing else shares."""

    def __init__(self, context: str):
        self.context, self.lock = context, threading.RLock()
        self.sites: dict[str, Seen] = {}
        self.tabs: dict[str, Tab] = {}
        self.busy: set[str] = set()         # requests that aren't answered yet
        self.active = time.monotonic()

    def seen(self, site: str) -> Seen:
        with self.lock:
            return self.sites.setdefault(site, Seen(site))


class Watch:
    def __init__(self, program: str, folder: Path, hidden: bool, extra: tuple[str, ...] = ()):
        self.hidden, self._name = hidden, "w" + secrets.token_hex(12)
        self._hook = HOOK.replace("%NAME%", self._name).replace("%PERSON%", "" if hidden else "yes")
        self._visits: dict[str, Visit] = {}
        self._sessions: dict[str, Tab] = {}
        self._requests: dict[str, Request] = {}
        self._early: dict[str, list[dict]] = {}         # details of a request that arrived before the request itself
        self.browser = Browser(program, folder, self._event, hidden,
                               (*(("--screen-info={%dx%d}" % SCREEN,) if hidden else ()), *extra))
        try:
            version = self.browser.call("Browser.getVersion", timeout=40)
            self._agent = _agent(version.get("userAgent", ""), version.get("product", "")) if hidden else None
            self.browser.call("Target.setAutoAttach", {"autoAttach": True, "waitForDebuggerOnStart": True, "flatten": True})
        except Refused:
            self.browser.close()
            raise

    @property
    def closed(self) -> bool:
        return self.browser.closed.is_set()

    def close(self) -> None:
        self.browser.close()

    # ------------------------------------------------------------ opening

    def visit(self) -> Visit:
        context = self.browser.call("Target.createBrowserContext", {"disposeOnDetach": True})["browserContextId"]
        # A page can start a download by itself, and that would end up among the user's own files
        self.browser.call("Browser.setDownloadBehavior", {"behavior": "deny", "browserContextId": context})
        self._visits[context] = visit = Visit(context)
        return visit

    def open(self, visit: Visit, address: str, stop: threading.Event | None = None) -> Tab:
        """A new tab. Its address is asked for only after the tab is being watched."""
        window = {} if self.hidden else {"newWindow": True}
        target = self.browser.call("Target.createTarget", {"url": "about:blank", "browserContextId": visit.context, **window})["targetId"]
        tab = visit.tabs.get(target)            # the browser tells about a new tab before it answers
        if tab is None or not tab.ready.wait(15) or self.closed:
            raise CannotOpen("The browser didn't open a tab.")
        self.go(tab, address, stop)
        return tab

    def go(self, tab: Tab, address: str, stop: threading.Event | None = None) -> None:
        tab.loaded, tab.failed, tab.address = 0, "", address
        answer = self.browser.call("Page.navigate", {"url": address}, tab.session, LOADING, stop)
        tab.failed = answer.get("errorText", "")

    def check(self, address: str, stop: threading.Event | None = None, begun: Callable[[Visit], None] = lambda visit: None) -> Seen:
        """Opens a website the way a first-time visitor would, touches nothing, and says what it did."""
        stop, visit = stop or threading.Event(), self.visit()
        begun(visit)
        try:
            tab, problems, end = None, [], time.monotonic() + TRYING
            for attempt in _attempts(address):
                try:
                    if tab is None:
                        tab = self.open(visit, attempt, stop)
                    else:
                        self.go(tab, attempt, stop)
                    problems.append(tab.failed)
                except Closed:
                    raise CannotOpen("The browser closed unexpectedly.") from None
                except Refused:
                    problems.append("net::ERR_TIMED_OUT")
                if problems[-1] in ("", "net::ERR_ABORTED") or stop.is_set() or time.monotonic() > end:
                    break
            if problems[-1] and not (tab and tab.site):
                problem = min(problems, key=_says_little)
                raise CannotOpen(_explain(problem), unsafe=_unsafe(problem))
            self._settle(visit, tab, stop)
            if not tab.site:
                raise CannotOpen("The website didn't answer in time.")
            self.collect(visit, everything=True)
            return visit.sites[tab.site]
        finally:
            self.end(visit)

    def _settle(self, visit: Visit, tab: Tab, stop: threading.Event) -> None:
        begun = time.monotonic()
        while not stop.wait(0.1) and not self.closed:
            passed = time.monotonic() - begun
            if tab.failed == "crashed":
                raise CannotOpen("The page crashed.")
            quiet = tab.loaded and not visit.busy and time.monotonic() - visit.active > QUIET
            if passed > LONGEST or (passed > SHORTEST and quiet):
                return

    def end(self, visit: Visit) -> None:
        self._visits.pop(visit.context, None)
        self.browser.post("Target.disposeBrowserContext", {"browserContextId": visit.context})
        with visit.lock:
            gone = set(map(id, visit.sites.values()))
        for number in [number for number, request in list(self._requests.items()) if id(request.seen) in gone]:
            self._requests.pop(number, None)
        if not self._visits:
            self._early.clear()

    # ------------------------------------------------------------ what is kept

    def collect(self, visit: Visit, everything: bool = False) -> None:
        """Reads the cookies and the amounts of storage. With everything, all cookies count as those of the one website visited."""
        for tab in list(visit.tabs.values()):
            if tab.site:
                self._measure(tab)
        try:
            jar = self.browser.call("Storage.getCookies", {"browserContextId": visit.context})["cookies"]
        except Refused:
            return
        with visit.lock:
            for seen in visit.sites.values():
                seen.cookies = _cookies(seen, jar, everything)

    def _measure(self, tab: Tab) -> None:
        parts = urlsplit(tab.address)
        seen, origin, found = tab.visit.seen(tab.site), f"{parts.scheme}://{parts.netloc}", {}
        try:
            usage = self.browser.call("Storage.getUsageAndQuota", {"origin": origin}, tab.session, timeout=6)
            sizes = {part["storageType"]: int(part["usage"]) for part in usage.get("usageBreakdown", [])}
            found.update(database=sizes.get("indexeddb", 0), files=sizes.get("cache_storage", 0), background=sizes.get("service_workers", 0))
            key = self.browser.call("Storage.getStorageKeyForFrame", {"frameId": tab.target}, tab.session, timeout=6)["storageKey"]
            for name, lasting in (("local", True), ("session", False)):
                entries = self.browser.call("DOMStorage.getDOMStorageItems", {"storageId": {"storageKey": key, "isLocalStorage": lasting}}, tab.session, timeout=6)["entries"]
                found[name], found[name + "_bytes"] = len(entries), sum(len(k) + len(v) for k, v in entries)
        except Refused:
            pass
        with tab.visit.lock:
            for name, value in found.items():
                seen.storage[name] = max(value, seen.storage.get(name, 0))

    # ------------------------------------------------------------ what the browser tells

    def _event(self, session: str, method: str, params: dict) -> None:
        handle = getattr(self, "_on_" + method.replace(".", "_"), None)
        if handle:
            handle(self._sessions.get(session), params)
        elif method == "closed":
            for visit in list(self._visits.values()):
                visit.tabs.clear()

    def _on_Target_attachedToTarget(self, parent: Tab | None, params: dict) -> None:
        session, info = params["sessionId"], params["targetInfo"]
        kind, post = info.get("type"), self.browser.post
        visit = self._visits.get(info.get("browserContextId", ""))
        if kind == "page" and visit:
            tab = Tab(info["targetId"], visit, session)
            with visit.lock:
                visit.tabs[tab.target] = tab
        elif parent:
            tab = parent
        elif visit and kind in ("service_worker", "shared_worker"):
            tab = Tab("", visit, session, site_of(host_of(info.get("url", ""))))
        else:
            tab = None
        if tab:
            self._sessions[session] = tab
            post("Runtime.enable", session=session)         # without this, the next page doesn't get the binding
            post("Runtime.addBinding", {"name": self._name}, session)
            if kind in ("page", "iframe"):
                if self._agent:
                    post("Emulation.setUserAgentOverride", self._agent, session)
                post("Page.enable", session=session)
                if kind == "page":
                    post("Page.setPrerenderingAllowed", {"isAllowed": False}, session)
                post("Page.addScriptToEvaluateOnNewDocument", {"source": self._hook, "runImmediately": True}, session)
                post("Target.setAutoAttach", {"autoAttach": True, "waitForDebuggerOnStart": True, "flatten": True}, session)
            else:
                post("Runtime.evaluate", {"expression": self._hook}, session)
            post("Network.enable", {"maxPostDataSize": 65536}, session)
        started = kind == "page" and tab
        post("Runtime.runIfWaitingForDebugger", session=session, then=(lambda _: tab.ready.set()) if started else None)

    def _on_Target_detachedFromTarget(self, _, params: dict) -> None:
        tab = self._sessions.pop(params.get("sessionId", ""), None)
        if tab and tab.session == params.get("sessionId"):
            with tab.visit.lock:
                tab.visit.tabs.pop(tab.target, None)

    def _on_Page_frameNavigated(self, tab: Tab | None, params: dict) -> None:
        frame = params["frame"]
        if not tab or frame["id"] != tab.target:
            return
        host = host_of(frame["url"])
        tab.address, tab.site = frame["url"], site_of(host)
        if not tab.site:
            return
        answer = tab.documents.pop(frame.get("loaderId", ""), {})
        tab.documents.clear()
        if len(tab.sites) < MOST:
            tab.sites[frame.get("loaderId", "")] = tab.site
        seen = tab.visit.seen(tab.site)
        with tab.visit.lock:
            seen.host, seen.last = host, time.time()
            seen.pages += 1
            encrypted = frame["url"].startswith("https:") or is_local(host)
            seen.encrypted = encrypted if seen.encrypted is None else seen.encrypted and encrypted
            seen.hops |= answer.get("hops", set()) - {tab.site}
            self._answered(seen, answer)
            for early in self._early.pop(frame.get("loaderId", ""), []):
                self._set_cookies(seen, host, early)

    def _answered(self, seen: Seen, answer: dict) -> None:
        if "status" in answer:
            seen.status = answer["status"]
            seen.certificate = answer["certificate"] or seen.certificate

    def _on_Inspector_targetCrashed(self, tab: Tab | None, _) -> None:
        if tab:
            tab.failed = "crashed"

    def _on_Page_loadEventFired(self, tab: Tab | None, _) -> None:
        if tab:
            tab.loaded = time.monotonic()

    def _on_Page_javascriptDialogOpening(self, tab: Tab | None, _) -> None:
        if tab and self.hidden:         # nobody is there to answer
            for session in [name for name, owner in self._sessions.items() if owner is tab]:
                self.browser.post("Page.handleJavaScriptDialog", {"accept": False}, session)

    def _on_Runtime_bindingCalled(self, tab: Tab | None, params: dict) -> None:
        if not tab or not tab.site or params.get("name") != self._name or len(params.get("payload", "")) > 4000:
            return
        try:
            what, who, name, host = json.loads(params["payload"])
        except (ValueError, TypeError):
            return
        if what not in LOOKUPS or not all(isinstance(part, str) for part in (who, name, host)):
            return
        seen, whose = tab.visit.seen(tab.site), _whose(who, tab.site)
        tab.visit.active = time.monotonic()
        with tab.visit.lock:
            seen.last = time.time()
            if what == "extensions" or who.startswith("chrome-extension:"):
                return
            seen.note(what, whose, name if what == "storage_set" else "")
            if what == "cookies_set" and name.strip() and len(seen.set_cookies) < MOST:
                seen.set_cookies.setdefault((host.lower(), name.strip()), set()).add(whose)

    # ------------------------------------------------------------ requests

    def _on_Network_requestWillBeSent(self, tab: Tab | None, params: dict) -> None:
        if not tab:
            return
        number, request, visit = params["requestId"], params["request"], tab.visit
        address = request.get("url", "")
        if params.get("type") == "Document" and params.get("frameId") == tab.target:
            if len(tab.documents) < 50:
                document = tab.documents.setdefault(params.get("loaderId", ""), {"hops": set()})
                if "redirectResponse" in params:
                    document["hops"].add(site_of(host_of(params["redirectResponse"].get("url", ""))))
            return
        site = tab.sites.get(params.get("loaderId", ""), tab.site)
        if not site:
            return
        visit.active = time.monotonic()
        seen = visit.seen(site)
        self._ask(seen, address, params, request, visit)
        host = host_of(address)
        if host and len(self._requests) < 20 * MOST:
            visit.busy.add(number)
            self._requests[number] = Request(seen, host, visit)
            for early in self._early.pop(number, []):
                self._set_cookies(seen, host, early)

    def _ask(self, seen: Seen, address: str, params: dict, request: dict, visit: Visit) -> None:
        host = host_of(address)
        with visit.lock:
            if address.startswith(("chrome-extension:", "moz-extension:")):
                return seen.note("extensions", _starter(params, seen.site))
            if not host:
                return
            site = site_of(host)
            if is_local(host) and not is_local(seen.site):
                return seen.note("local", _starter(params, seen.site))
            plain = address.startswith(("http:", "ws:")) and not is_local(host)
            if site == seen.site:
                return
            other = seen.other(site)
            other.requests += 1
            other.kinds.add(str(params.get("type", ""))[:20])
            other.plain |= plain
            if len(other.places) < 20:
                other.places.add(place_of(address))
            other.told |= _facts_in(address, request.get("postData", ""), SCREEN if self.hidden else None)

    def _on_Network_webSocketCreated(self, tab: Tab | None, params: dict) -> None:
        if tab and tab.site:
            self._ask(tab.visit.seen(tab.site), params.get("url", ""), {**params, "type": "WebSocket"}, {}, tab.visit)

    def _on_Network_requestWillBeSentExtraInfo(self, _, params: dict) -> None:
        known = self._requests.get(params.get("requestId", ""))
        if not known:
            return
        site = site_of(known.host)
        sent = {entry["cookie"]["name"] for entry in params.get("associatedCookies", []) if not entry.get("blockedReasons")}
        if sent and site != known.seen.site:
            with known.visit.lock:
                other = known.seen.other(site)
                if len(other.cookies) < 300:
                    other.cookies |= sent

    def _on_Network_responseReceivedExtraInfo(self, tab: Tab | None, params: dict) -> None:
        if not any(name.lower() == "set-cookie" for name in params.get("headers", {})):
            return
        number = params.get("requestId", "")
        known = self._requests.get(number)
        if known:
            self._set_cookies(known.seen, known.host, params)
        elif tab and number in tab.sites:       # the page itself
            self._set_cookies(tab.visit.seen(tab.sites[number]), tab.visit.seen(tab.sites[number]).host, params)
        elif len(self._early) < MOST:
            self._early.setdefault(number, []).append(params)

    def _set_cookies(self, seen: Seen, host: str, params: dict) -> None:
        refused = {entry.get("cookieLine", "") for entry in params.get("blockedCookies", [])}
        lines = next((value for name, value in params["headers"].items() if name.lower() == "set-cookie"), "")
        for line in lines.split("\n"):
            name = line.split(";")[0].split("=")[0].strip()
            if name and line not in refused and len(seen.set_cookies) < MOST:
                domain = re.search(r";\s*domain\s*=\s*\.?([^;\s]+)", line, re.IGNORECASE)
                seen.set_cookies.setdefault(((domain[1] if domain else host).lower(), name), set()).add(site_of(host))

    def _on_Network_responseReceived(self, tab: Tab | None, params: dict) -> None:
        if not tab:
            return
        answer, number = params["response"], params["requestId"]
        if params.get("type") == "Document" and params.get("frameId") == tab.target:
            details = answer.get("securityDetails") or {}
            document = {"status": int(answer.get("status", 0)), "certificate": {
                "issuer": str(details.get("issuer", ""))[:100], "until": details.get("validTo", 0), "protocol": str(details.get("protocol", ""))[:20]} if details else {}}
            loader = params.get("loaderId", "")
            if tab.sites.get(loader) == tab.site and tab.site:
                with tab.visit.lock:
                    self._answered(tab.visit.seen(tab.site), document)
            elif len(tab.documents) < 50:
                tab.documents.setdefault(loader, {"hops": set()}).update(document)
        elif number in self._requests and _kept(answer):
            self._requests[number].kept = True

    def _on_Network_loadingFinished(self, _, params: dict) -> None:
        self._done(params, int(params.get("encodedDataLength", 0)))

    def _on_Network_loadingFailed(self, tab: Tab | None, params: dict) -> None:
        self._done(params, 0)

    def _done(self, params: dict, size: int) -> None:
        known = self._requests.pop(params.get("requestId", ""), None)
        self._early.pop(params.get("requestId", ""), None)
        if not known:
            return
        seen, visit, site = known.seen, known.visit, site_of(known.host)
        visit.busy.discard(params["requestId"])
        visit.active = time.monotonic()
        with visit.lock:
            if known.kept:
                seen.saved = [seen.saved[0] + 1, seen.saved[1] + size]
            if site != seen.site:
                seen.other(site).bytes += size


# ---------------------------------------------------------------- small questions

def _agent(agent: str, product: str) -> dict:
    """A browser without a window calls itself Headless, and many websites then show something else than a visitor gets."""
    version = product.split("/")[-1] or "0"
    major = version.split(".")[0]
    name = "Microsoft Edge" if "Edg/" in agent else "Google Chrome"
    brands = [("Chromium", major, version), (name, major, version), ("Not.A/Brand", "24", "24.0.0.0")]
    return {"userAgent": agent.replace("HeadlessChrome", "Chrome"), "userAgentMetadata": {
        "brands": [{"brand": b, "version": short} for b, short, _ in brands], "fullVersionList": [{"brand": b, "version": full} for b, _, full in brands],
        "platform": "Windows", "platformVersion": "19.0.0", "architecture": "x86", "model": "", "mobile": False, "bitness": "64", "wow64": False}}


def _attempts(address: str) -> list[str]:
    """Like a browser: with encryption first, and then without. Some websites only answer with www. in front."""
    parts = urlsplit(address)
    hosts, ways = [parts.netloc], ["https", "http"] if parts.scheme == "https" else ["http"]
    if not parts.netloc.startswith("www.") and not is_local(parts.hostname or "") and site_of(parts.hostname or "") == parts.hostname:
        hosts.append("www." + parts.netloc)
    return [parts._replace(scheme=way, netloc=host).geturl() for host in hosts for way in ways]


def _unsafe(problem: str) -> bool:
    return "CERT" in problem or "SSL" in problem


def _says_little(problem: str) -> int:
    """After several attempts, a refused certificate says more than the closed door next to it, and an unknown name says least."""
    return 0 if _unsafe(problem) else 2 if "NAME_NOT_RESOLVED" in problem else 1


def _explain(problem: str) -> str:
    for part, meaning in (
            ("NAME_NOT_RESOLVED", "There is no website with that address."), ("INTERNET_DISCONNECTED", "This computer isn't connected to the internet."),
            ("CERT_DATE", "The browser refused to open it: its certificate has expired."), ("CERT", "The browser refused to open it: its certificate can't be trusted."),
            ("SSL", "The browser refused to open it: its encryption is broken."), ("TIMED_OUT", "The website didn't answer in time."),
            ("CONNECTION", "The website doesn't answer."), ("BLOCKED", "The browser refused to open it."), ("EMPTY_RESPONSE", "The website doesn't answer."),
            ("RESPONSE_CODE", "The website answered with an error instead of a page.")):
        if part in problem:
            return meaning
    return f"The browser could not open it ({problem.removeprefix('net::')})."


def _whose(script: str, site: str) -> str:
    return site if site_of(host_of(script)) in ("", site) else place_of(script)


def _starter(params: dict, site: str) -> str:
    """Whose script asked for something."""
    initiator = params.get("initiator") or {}
    frames = (initiator.get("stack") or {}).get("callFrames") or []
    return _whose(next((address for address in [*(f.get("url", "") for f in frames), initiator.get("url", "")] if host_of(address)), ""), site)


def _facts_in(address: str, body: str, screen: tuple[int, int] | None) -> set[str]:
    """Facts about the computer that can be recognised in a request."""
    text = unquote(unquote(address)) + "\n" + unquote(body or "")[:65536]
    found = set()
    if re.search(r"\b(?:Africa|America|Antarctica|Arctic|Asia|Atlantic|Australia|Europe|Indian|Pacific)/[A-Z][A-Za-z_]+", text):
        found.add("timezone")
    if (screen and all(re.search(rf"(?<!\d){side}(?!\d)", text) for side in screen)) or re.search(r"(?<!\d)\d{3,4}[xX*]\d{3,4}(?!\d)", address.split("?", 1)[-1] if "?" in address else ""):
        found.add("screen")
    if "ANGLE (" in text or "Direct3D11" in text:
        found.add("graphics")
    return found


def _kept(answer: dict) -> bool:
    headers = {name.lower(): value.lower() for name, value in answer.get("headers", {}).items()}
    rule = headers.get("cache-control", "")
    if "no-store" in rule or answer.get("fromDiskCache"):
        return False
    age = re.search(r"max-age\s*=\s*\"?(\d+)", rule)
    return int(age[1][:12]) > 0 if age else "etag" in headers or "last-modified" in headers


def is_id(value: str) -> bool:
    """Whether a cookie could tell one visitor from all others: long, and mixed. en-ZA or accepted=1 can't."""
    for part in re.findall(r"[A-Za-z0-9_+/-]{8,}", unquote(value)):
        digits = sum(c.isdigit() for c in part)
        if digits >= 6 and not re.fullmatch(r"1[5-9]\d{8}(\d{3})?", part):       # those are moments in time
            return True
        if digits and digits < len(part) and len(part) >= 12:
            return True
    return False


def _cookies(seen: Seen, jar: list[dict], everything: bool) -> list[dict]:
    now, found = time.time(), []
    for cookie in jar[:MOST]:
        domain = cookie["domain"].lstrip(".").lower()
        by = set()
        for (host, name), whose in seen.set_cookies.items():
            if name == cookie["name"] and (host == domain or host.endswith("." + domain)):
                by |= whose
        if not (by or everything or site_of(domain) == seen.site):
            continue
        lasts = None if cookie.get("session") else max(0.0, (cookie["expires"] - now) / 86400)
        found.append({"name": cookie["name"][:200], "domain": domain, "days": None if lasts is None else round(lasts, 2), "size": cookie.get("size", 0),
                      "secure": bool(cookie.get("secure")), "http_only": bool(cookie.get("httpOnly")), "same_site": cookie.get("sameSite", ""),
                      "partitioned": bool(cookie.get("partitionKey")), "by": sorted(by), "id": is_id(cookie.get("value", ""))})
    return sorted(found, key=lambda c: (site_of(c["domain"]) != seen.site, c["domain"], c["name"]))
