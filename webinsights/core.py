"""The engine: reads the browsers, checks websites one after the other, and puts together what is known of each one."""
from __future__ import annotations

import itertools
import logging
import secrets
import threading
import time
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path

from webinsights import browsers, devtools, risk
from webinsights.companies import PURPOSES, company_of, same_owner
from webinsights.cookies import KINDS, meaning_of
from webinsights.machine import FACTS
from webinsights.sites import host_of, is_local, readable, site_of
from webinsights.store import Store
from webinsights.watch import CannotOpen, Seen, Visit, Watch, clean_address
from webinsights.winapi import in_use

log = logging.getLogger("webinsights.core")

AT_ONCE = 2             # more at the same time makes websites slow, and then not everything is seen
IDLE = 45               # seconds the browser for checks stays ready
AGAIN = 7 * 86400       # a check younger than this doesn't have to be done again


@dataclass
class Job:
    id: int
    site: str
    address: str
    state: str = "waiting"      # waiting, running, done, failed or stopped
    problem: str = ""
    began: float = 0
    ended: float = 0
    visit: Visit | None = None
    stop: threading.Event = field(default_factory=threading.Event)

    def line(self) -> dict:
        live = {}
        if self.visit and self.state == "running":
            with self.visit.lock:
                seen = list(self.visit.sites.values())
                live = {"others": sum(len(s.others) for s in seen), "lookups": len({what for s in seen for what, _ in s.lookups})}
        return {"id": self.id, "site": self.site, "name": readable(self.site), "state": self.state, "problem": self.problem, "began": self.began, "ended": self.ended, **live}


class Core:
    def __init__(self, store: Store, folder: Path):
        self.store, self.visits = store, folder / "visits"
        self.ready = threading.Event()          # the browsers were read once
        self.reading = False
        self.cleared = False                    # nothing is read by itself after the user cleared everything
        self.jobs: deque[Job] = deque(maxlen=200)
        self.session: Session | None = None
        self._numbers = itertools.count(1)
        self._found: list[browsers.Browser] = []
        self._read_lock, self._jobs_lock, self._watch_lock = threading.Lock(), threading.Condition(), threading.Lock()
        self._watch: Watch | None = None
        self._busy, self._last_job = 0, 0.0
        self._stopped = threading.Event()
        self._known: tuple[int, dict] = (-1, {})

    def start(self) -> None:
        for old in list(self.visits.glob("*")) if self.visits.is_dir() else []:
            devtools.delete(old)
        self.store.forget(self.store.setting("keep_days", 90))
        threading.Thread(target=self._follow, name="browsers", daemon=True).start()
        for number in range(AT_ONCE):
            threading.Thread(target=self._work, name=f"checks {number}", daemon=True).start()

    def stop(self) -> None:
        self._stopped.set()
        self.stop_checks()
        if self.session:
            self.session.stop()
        with self._jobs_lock:
            self._jobs_lock.notify_all()
        self._close_watch()

    # ------------------------------------------------------------ the browsers

    def browsers(self) -> list[browsers.Browser]:
        return self._found

    def read_browsers(self) -> None:
        with self._read_lock:
            self.reading, self.cleared = True, False
            try:
                self._found = browsers.installed()
                for browser in self._found:
                    for profile in browser.profiles:
                        self._read_profile(browser, profile)
                self.store.keep_profiles([profile.key for browser in self._found for profile in browser.profiles])
            finally:
                self.reading = False
                self.ready.set()

    def _read_profile(self, browser: browsers.Browser, profile: browsers.Profile) -> None:
        if not self._stopped.is_set():
            self.store.save_reading(profile.key, {"browser": browser.id, "browser_name": browser.name, "name": profile.name}, browsers.read(profile))

    def _follow(self) -> None:
        """Reads everything now and then, and the cookies of a browser as soon as it is closed."""
        last = 0.0
        while not self._stopped.wait(0 if not last else 5):
            if self.cleared:
                continue
            try:
                if time.monotonic() - last > 600 or not last:
                    self.read_browsers()
                    last = time.monotonic()
                    continue
                locked = {row["key"] for row in self.store.profiles() if row.get("cookies") == "locked"}
                for browser in self._found:
                    for profile in browser.profiles:
                        if profile.key in locked and not in_use(_cookie_file(profile)) and not self._stopped.is_set():
                            with self._read_lock:
                                self._read_profile(browser, profile)
            except Exception:
                log.exception("could not read the browsers")
                last = last or time.monotonic()
                self.ready.set()

    def close_and_read(self, id_: str) -> str:
        """Closes a browser, reads its cookies, and brings it back. Returns what went wrong, if anything."""
        browser = next((b for b in self._found if b.id == id_), None)
        if not browser or not browser.program:
            return "WebInsights doesn't know how to start that browser again, so it won't close it."
        if browser.open:
            try:
                windows = browsers.close(browser)
            except browsers.StillOpen:
                return f"{browser.name} didn't close. It may be asking you something. Close it yourself, and WebInsights reads its cookies then."
            try:
                self.read_browsers()
            finally:
                browsers.reopen(browser, windows)
        else:
            self.read_browsers()
        return ""

    # ------------------------------------------------------------ checking

    def checker(self) -> browsers.Browser | None:
        able = {b.id: b for b in self._found if b.checks}
        return able.get(self.store.setting("checks_with", "")) or able.get("chrome") or next(iter(able.values()), None)

    def check(self, address: str) -> Job:
        clean = clean_address(address)
        site = site_of(host_of(clean))
        if not self.checker():
            raise CannotOpen("Checking websites needs Google Chrome or Microsoft Edge, and neither was found.")
        with self._jobs_lock:
            for job in self.jobs:
                if job.site == site and job.state in ("waiting", "running"):
                    return job
            job = Job(next(self._numbers), site, clean)
            self.jobs.append(job)
            self._jobs_lock.notify()
        return job

    def most_used(self, number: int) -> list[str]:
        """Websites the user goes to that weren't checked lately, the most recent first."""
        now, known = time.time(), self.known()
        due = [k for k in known.values() if k["visited"] and not is_local(k["site"]) and "." in k["site"] and now - (k["checked_at"] or 0) > AGAIN]
        return [k["site"] for k in sorted(due, key=lambda k: -k["last"])[:number]]

    def stop_checks(self) -> None:
        with self._jobs_lock:
            for job in self.jobs:
                if job.state in ("waiting", "running"):
                    job.stop.set()
                    if job.state == "waiting":
                        job.state = "stopped"

    def _work(self) -> None:
        while not self._stopped.is_set():
            with self._jobs_lock:
                job = next((job for job in self.jobs if job.state == "waiting"), None)
                if job is None:
                    self._jobs_lock.wait(5)
                    quiet = not self._busy and time.monotonic() - self._last_job > IDLE
                else:
                    job.state, job.began, quiet = "running", time.time(), False
                    self._busy += 1
            if job is None:
                if quiet and self._watch:
                    self._close_watch()
                continue
            try:
                self._check(job)
            finally:
                with self._jobs_lock:
                    self._busy -= 1
                    self._last_job = time.monotonic()

    def _check(self, job: Job) -> None:
        def begun(visit: Visit) -> None:
            job.visit = visit

        try:
            seen = self._browser().check(job.address, job.stop, begun)
            if job.stop.is_set():
                job.state = "stopped"
            else:
                self.store.save_check(seen.site, "check", {**seen.summary(), "asked": job.site})
                job.site, job.state = seen.site, "done"
        except CannotOpen as exc:
            job.problem, job.state = str(exc), "stopped" if job.stop.is_set() else "failed"
            if exc.unsafe and not job.stop.is_set():
                self.store.save_check(job.site, "check", {"site": job.site, "started": job.began, "refused": str(exc)})
        except devtools.Refused as exc:
            log.warning("a check failed: %s", exc)
            job.problem, job.state = "The browser for checks stopped. Try again.", "stopped" if job.stop.is_set() else "failed"
        except Exception:
            log.exception("a check failed")
            job.problem, job.state = "Something went wrong while checking it.", "failed"
        finally:
            job.ended, job.visit = time.time(), None

    def _browser(self) -> Watch:
        with self._watch_lock:
            if self._watch is None or self._watch.closed:
                program = self.checker()
                if not program or self._stopped.is_set():
                    raise CannotOpen("No browser to check with.")
                self._watch = Watch(program.program, self.visits / secrets.token_hex(6), hidden=True, extra=program.extra)
            return self._watch

    def _close_watch(self) -> None:
        with self._watch_lock:
            if self._watch:
                self._watch.close()
                self._watch = None

    # ------------------------------------------------------------ looking around together

    def watch(self, address: str) -> None:
        clean, program = clean_address(address), self.checker()
        if not program:
            raise CannotOpen("This needs Google Chrome or Microsoft Edge, and neither was found.")
        if self.session and self.session.open:
            raise CannotOpen("Close the window you are already watching first.")
        self.session = Session(self, program, clean)

    # ------------------------------------------------------------ what is known

    def clear(self) -> None:
        """Forgets everything. The browsers are read again when the user asks for it, or at the next start."""
        self.stop_checks()
        with self._read_lock:
            self.cleared = True
            self.store.forget()
        self.jobs.clear()

    def known(self) -> dict[str, dict]:
        """Every website, with its risk. Worked out again only when something changed."""
        version = self.store.version
        if self._known[0] == version:
            return self._known[1]
        kept, seen, found = self.store.kept(), self.store.latest(), {}
        for site in kept.keys() | seen.keys():
            places, visits = kept.get(site, {}), seen.get(site, [])
            together, last_visit = joined(list(places.values())), merged(visits)
            judged = risk.assess(site, last_visit, together)
            following = [f for f in risk.followers(site, last_visit, together) if f.tracks]
            asked, company = {look["what"] for look in (last_visit or {}).get("lookups", [])}, company_of(site)
            found[site] = {
                "site": site, "name": readable(site), "score": judged.score, "level": judged.level, "checked": judged.checked, "checked_at": visits[0]["started"] if visits else None,
                "last": max((p["last"] for p in places.values()), default=0), "visited": any(p["visited"] for p in places.values()), "local": is_local(site),
                "owner": company.name if company else "", "purpose": PURPOSES[company.purpose].label if company and company.purpose in PURPOSES else "",
                "companies": len(following), "top": [f.name for f in following[:3]], "cookies": len({(c["domain"], c["name"]) for source in (last_visit, together) for c in (source or {}).get("cookies", [])}),
                "print": bool(risk.fingerprinters(site, last_visit)), "looks": [FACTS[w].label for w in FACTS if w in asked and (FACTS[w].telling == 2 or FACTS[w].group == "access")],
                "access": sorted({a["what"] for p in places.values() for a in p["access"] if a["allowed"]}), "in": sorted({key.split("/")[0] for key in places})}
        self._known = (version, found)
        return found

    def site(self, name: str) -> dict | None:
        places, checks = self.store.kept(name).get(name, {}) if name else {}, self.store.checks(name)
        if not places and not checks:
            return None
        visits = [next(c for c in checks if c["how"] == how) for how in ("check", "watch") if any(c["how"] == how for c in checks)]
        visits.sort(key=lambda visit: -visit["started"])
        seen, together = merged(visits), joined(list(places.values()))
        judged = risk.assess(name, seen, together)
        profiles = {row["key"]: row for row in self.store.profiles()}
        several = {key.split("/")[0] for key in profiles if sum(other.split("/")[0] == key.split("/")[0] for other in profiles) > 1}
        company = company_of(name)
        return {
            "site": name, "name": readable(name), "local": is_local(name), "owner": company.owner if company else "", "risk": judged.as_dict(), "visited": any(p["visited"] for p in places.values()),
            "last": max((p["last"] for p in places.values()), default=0),
            "visit": {key: seen.get(key) for key in ("started", "seconds", "status", "encrypted", "certificate", "hops", "host", "refused", "pages")} | {"how": [v["how"] for v in visits]} if seen else None,
            "looks": looks(name, seen), "cookies": cookies(name, seen, places, profiles, several), "others": others(name, seen, together),
            "kept": [{"browser": profiles.get(key, {}).get("browser", key.split("/")[0]), "place": _place(key, profiles, several), "cookies": len(p["cookies"]), "cookies_at": profiles.get(key, {}).get("cookies_at", 0),
                      "cookies_state": profiles.get(key, {}).get("cookies", ""), "storage": p["storage"], "cache": p["cache"], "last": p["last"], "access": p["access"]} for key, p in sorted(places.items())],
            "saved": (seen or {}).get("storage", {}),
            "history": [{"started": c["started"], "how": c["how"], "score": risk.assess(name, c, None).score} for c in checks[:10]]}

    def companies(self) -> list[dict]:
        """Who can follow the user, over all websites that were visited or checked."""
        kept, seen, found = self.store.kept(), self.store.latest(), {}
        for site in kept.keys() | seen.keys():
            places, visits = list(kept.get(site, {}).values()), seen.get(site, [])
            if not visits and not any(p["visited"] for p in places):
                continue
            last_visit = merged(visits)
            prints = {name for who in risk.fingerprinters(site, last_visit) for name in [risk._named(who)]}
            for follower in risk.followers(site, last_visit, joined(places)):
                entry = found.setdefault(follower.name, {"name": follower.name, "purposes": set(), "sites": {}, "cookies": set(), "tracks": False, "prints": set()})
                entry["purposes"].add(follower.purpose)
                entry["sites"][site] = follower.ids > 0
                entry["cookies"] |= follower.cookies
                entry["tracks"] |= follower.tracks
                if follower.name in prints:
                    entry["prints"].add(site)
        order = list(PURPOSES)
        out = []
        for entry in found.values():
            best = min(entry["purposes"], key=lambda p: order.index(p) if p in order else len(order))
            out.append({"name": entry["name"], "purpose": PURPOSES[best].label if best in PURPOSES else "", "text": PURPOSES[best].text if best in PURPOSES else "", "tracks": entry["tracks"],
                        "sites": sorted(entry["sites"]), "marks": sum(entry["sites"].values()), "cookies": sorted(entry["cookies"])[:40], "prints": sorted(entry["prints"])})
        return sorted(out, key=lambda c: (not c["tracks"], -len(c["sites"]), c["name"].lower()))

    def looked(self) -> dict[str, list[str]]:
        """Which checked websites looked up each fact about the computer."""
        found: dict[str, set[str]] = {}
        for site, visits in self.store.latest().items():
            for visit in visits:
                for look in visit.get("lookups", []):
                    found.setdefault(look["what"], set()).add(site)
        return {what: sorted(sites) for what, sites in found.items()}


class Session:
    """A window of its own in which the user looks around, while WebInsights watches along."""

    def __init__(self, core: Core, browser: browsers.Browser, address: str):
        self.core, self.browser, self.address = core, browser, address
        self.began, self.open, self.problem = time.time(), True, ""
        self.visit: Visit | None = None
        self.recorder: Watch | None = None
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, name="watching", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._thread.join(15)

    def _run(self) -> None:
        watch = None
        try:
            watch = Watch(self.browser.program, self.core.visits / secrets.token_hex(6), hidden=False, extra=self.browser.extra)
            self.recorder, self.visit = watch, watch.visit()
            try:
                watch.open(self.visit, self.address)
            except devtools.Closed:
                pass
            except devtools.Refused:        # slow, but the window is there
                log.info("the first page didn't answer in time")
            while not self._stop.wait(1.5) and not watch.closed and self.visit.tabs:
                watch.collect(self.visit)
            if not watch.closed and self.visit.tabs:
                watch.collect(self.visit)
        except CannotOpen as exc:
            self.problem = str(exc)
        except devtools.Refused as exc:
            log.warning("watching failed: %s", exc)
            self.problem = "The browser didn't open."
        except Exception:
            log.exception("watching failed")
            self.problem = "Something went wrong while watching."
        finally:
            for seen in self.seen():
                self.core.store.save_check(seen.site, "watch", seen.summary())
            self.open = False
            if watch:
                watch.close()

    def seen(self) -> list[Seen]:
        if not self.visit:
            return []
        with self.visit.lock:
            return sorted((seen for seen in self.visit.sites.values() if seen.pages), key=lambda seen: -seen.last)

    def lines(self) -> list[dict]:
        found = []
        for seen in self.seen():
            with self.visit.lock:
                now = seen.summary()
            judged = risk.assess(seen.site, now, None)
            asked = {look["what"] for look in now["lookups"]}
            found.append({"site": seen.site, "name": readable(seen.site), "score": judged.score, "level": judged.level, "cookies": len(now["cookies"]),
                          "companies": sum(f.tracks for f in risk.followers(seen.site, now, None)), "looks": [FACTS[w].label for w in FACTS if w in asked and FACTS[w].group in ("computer", "access") and (FACTS[w].telling or FACTS[w].group == "access")]})
        return found


# ---------------------------------------------------------------- putting things together

def _cookie_file(profile: browsers.Profile) -> Path:
    return next((p for p in (profile.folder / "Network" / "Cookies", profile.folder / "cookies.sqlite") if p.is_file()), profile.folder / "Cookies")


def _place(key: str, profiles: dict[str, dict], several: set[str]) -> str:
    about = profiles.get(key, {})
    name = about.get("browser_name") or key.split("/")[0]
    return f"{name}, {about.get('name') or key.split('/')[-1]}" if key.split("/")[0] in several else name


def joined(places: list[dict]) -> dict | None:
    """What all browsers together keep of one website."""
    if not places:
        return None
    storage: dict[str, int] = {}
    others: dict[str, dict] = {}
    for place in places:
        for name, amount in place["storage"].items():
            storage[name] = storage.get(name, 0) + amount
        for other in place["others"]:
            entry = others.setdefault(other["site"], {"site": other["site"], "files": 0, "bytes": 0, "places": []})
            entry["files"] += other["files"]
            entry["bytes"] += other["bytes"]
            entry["places"] = sorted({*entry["places"], *other["places"]})
    storage["bytes"] = sum(storage.get(name, 0) for name in ("local", "database", "files"))
    return {"cookies": [cookie for place in places for cookie in place["cookies"]], "storage": storage, "access": [entry for place in places for entry in place["access"]],
            "others": list(others.values()), "cache": {name: sum(place["cache"][name] for place in places) for name in ("files", "bytes")}}


def merged(visits: list[dict]) -> dict | None:
    """The last check and the last watched visit as one: whatever was seen in either counts."""
    if not visits:
        return None
    if len(visits) == 1 or any(visit.get("refused") for visit in visits):
        return visits[0]
    out = {**visits[0]}
    lookups: dict[tuple[str, str], set[str]] = {}
    others: dict[str, dict] = {}
    cookies_: dict[tuple[str, str], dict] = {}
    for visit in visits:
        for look in visit["lookups"]:
            lookups.setdefault((look["what"], look["who"]), set()).update(look["names"])
        for other in visit["others"]:
            known = others.get(other["site"])
            others[other["site"]] = {**other} if not known else {
                "site": other["site"], "requests": known["requests"] + other["requests"], "bytes": known["bytes"] + other["bytes"], "kinds": sorted({*known["kinds"], *other["kinds"]}),
                "places": sorted({*known["places"], *other["places"]}), "plain": known["plain"] or other["plain"], "cookies": max(known["cookies"], other["cookies"]), "told": sorted({*known["told"], *other["told"]})}
        for cookie in visit["cookies"]:
            cookies_.setdefault((cookie["domain"], cookie["name"]), cookie)
        for name, amount in visit["storage"].items():
            out["storage"] = {**out["storage"], name: max(amount, out["storage"].get(name, 0))}
    out["lookups"] = [{"what": what, "who": who, "names": sorted(names)} for (what, who), names in sorted(lookups.items())]
    out["others"], out["cookies"] = list(others.values()), list(cookies_.values())
    out["encrypted"] = all(visit["encrypted"] is not False for visit in visits)
    out["status"] = next((visit for visit in visits if risk.answered(visit)), visits[0]).get("status")
    out["hops"] = sorted({hop for visit in visits for hop in visit["hops"]})
    return out


def looks(site: str, seen: dict | None) -> list[dict]:
    asked: dict[str, dict[str, set[str]]] = {}
    for look in (seen or {}).get("lookups", []):
        asked.setdefault(look["what"], {}).setdefault(look["who"], set()).update(look["names"])
    told: dict[str, set[str]] = {}
    for other in (seen or {}).get("others", []):
        for what in other["told"]:
            told.setdefault(what, set()).add(risk._named(other["site"]))
    return [{"what": what, "label": fact.label, "text": fact.text, "group": fact.group, "telling": fact.telling, "own": site in asked[what],
             "who": sorted({risk._named(who) for who in asked[what] if who != site}, key=str.lower), "told": sorted(told.get(what, ()), key=str.lower)}
            for what, fact in FACTS.items() if what in asked]


def cookies(site: str, seen: dict | None, places: dict[str, dict], profiles: dict[str, dict], several: set[str]) -> list[dict]:
    found: dict[tuple[str, str], dict] = {}

    def add(cookie: dict, where: str) -> None:
        key = (cookie["domain"], cookie["name"])
        if key not in found:
            meaning, own = meaning_of(*reversed(key)), same_owner(site, cookie["domain"])
            found[key] = {**{name: cookie.get(name) for name in ("name", "domain", "days", "size", "secure", "http_only", "same_site", "partitioned", "id")}, "kind": meaning.kind,
                          "label": KINDS[meaning.kind][0], "company": meaning.company, "text": meaning.text, "sure": meaning.sure, "own": own, "where": []}
        entry = found[key]
        entry["id"] = entry["id"] or cookie.get("id")
        if where not in entry["where"]:
            entry["where"].append(where)

    for key, place in sorted(places.items()):
        for cookie in place["cookies"]:
            add(cookie, _place(key, profiles, several))
    for cookie in (seen or {}).get("cookies", []):
        add(cookie, "")          # in the clean browser of the check
    order = ["ads", "stats", "login", "", "guard", "works", "settings", "choice"]
    return sorted(found.values(), key=lambda c: (order.index(c["kind"]), c["own"], c["company"].lower(), c["name"].lower()))[:2000]


def others(site: str, seen: dict | None, together: dict | None) -> list[dict]:
    amounts: dict[str, dict] = {}
    for source, count in ((seen, "requests"), (together, "files")):
        for other in (source or {}).get("others", []):
            entry = amounts.setdefault(other["site"], {"requests": 0, "files": 0, "bytes": 0, "plain": False, "told": set()})
            entry[count] += other[count]
            entry["bytes"] = max(entry["bytes"], other["bytes"])
            entry["plain"] |= other.get("plain", False)
            entry["told"] |= set(other.get("told", ()))
    out = []
    for follower in risk.followers(site, seen, together):
        purpose, parts = PURPOSES.get(follower.purpose), [amounts[s] for s in follower.sites if s in amounts]
        out.append({"name": follower.name, "purpose": purpose.label if purpose else "", "text": purpose.text if purpose else "", "tracks": follower.tracks, "sites": sorted(follower.sites),
                    "cookies": len(follower.cookies), "ids": follower.ids, "requests": sum(p["requests"] for p in parts), "files": sum(p["files"] for p in parts), "bytes": sum(p["bytes"] for p in parts),
                    "plain": any(p["plain"] for p in parts), "told": sorted({FACTS[what].label for p in parts for what in p["told"]})})
    return out
