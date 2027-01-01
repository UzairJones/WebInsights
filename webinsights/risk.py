"""The risk of a website, from 0 to 100, and the reasons for it.

It is about privacy and safety on the website itself: who follows you, how well your computer can be recognised, whether what you type
is protected, what the website may use, and what it keeps. Every point can be traced to something that was seen. Whether a shop is
honest can't be seen this way, and the app says so.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field

from webinsights.companies import PURPOSES, Company, _table, company_of, owner_of, purpose_of, same_owner
from webinsights.cookies import meaning_of
from webinsights.machine import FACTS
from webinsights.sites import site_of

PARTS = {       # most points each part can add
    "tracking": ("Following you", 40),
    "machine": ("Recognising your computer", 25),
    "security": ("Protection", 40),
    "access": ("Access", 15),
    "keeps": ("What it keeps", 10),
}
MEDIUM, HIGH = 20, 50
LONG = 180          # days. A cookie that recognises you for longer than this is meant to


@dataclass
class Reason:
    part: str
    points: int
    title: str
    text: str
    advice: str = ""


@dataclass
class Follower:
    """A company that can recognise the visitor, and how it was noticed."""
    name: str
    purpose: str = ""
    sites: set[str] = field(default_factory=set)
    cookies: set[str] = field(default_factory=set)
    ids: int = 0            # cookies that tell this visitor from all others

    @property
    def tracks(self) -> bool:
        return self.ids > 0 or (self.purpose in PURPOSES and PURPOSES[self.purpose].tracks)


@dataclass
class Risk:
    score: int
    level: str              # low, medium or high
    checked: bool           # False when it is only known from what the browsers keep, or it didn't show a check its page
    parts: dict[str, int]
    reasons: list[Reason]

    def as_dict(self) -> dict:
        return asdict(self)


def level_of(score: int) -> str:
    return "high" if score >= HIGH else "medium" if score >= MEDIUM else "low"


def followers(site: str, seen: dict | None, kept: dict | None) -> list[Follower]:
    """Everyone else on a website, the most telling first: from a check, and from what the user's browsers keep."""
    found: dict[str, Follower] = {}
    places: dict[str, list[str]] = {}

    def add(place: str) -> Follower:
        company, whole = company_of(place), site_of(place.split("/")[0])
        name = company.name if company else whole
        entry = found.setdefault(name, Follower(name))
        entry.sites.add(whole)
        places.setdefault(name, []).append(place)
        return entry

    others = [place for source in (seen, kept) for other in (source or {}).get("others", []) for place in other.get("places") or [other["site"]]]
    for other in others:
        if not same_owner(site, other):
            add(other)
    for cookie in (seen or {}).get("cookies", []) + (kept or {}).get("cookies", []):
        meaning = meaning_of(cookie["name"], cookie["domain"])
        if same_owner(site, cookie["domain"]):
            # Statistics and adverts often keep their cookie under the website's own name
            company = _company_named(meaning.company, meaning.kind) if meaning.follows and meaning.sure else None
            if company and not _is_own(site, company):
                entry = found.setdefault(company.name, Follower(company.name))
                entry.cookies.add(cookie["name"])
                entry.purpose = entry.purpose or company.purpose
        else:
            entry = add(cookie["domain"])
            entry.cookies.add(cookie["name"])
            entry.ids += bool(cookie.get("id")) and (cookie.get("days") is None or cookie["days"] > 1) and meaning.kind not in ("guard", "choice", "works")
    for name, entry in found.items():
        best = purpose_of(places.get(name, []))
        if best:
            entry.purpose = best.purpose
    order = list(PURPOSES)
    return sorted(found.values(), key=lambda f: (not f.tracks, order.index(f.purpose) if f.purpose in order else len(order), -len(f.cookies), f.name.lower()))


def _company_named(name: str, kind: str) -> Company | None:
    return (_names().get(name) or Company(name, kind)) if name else None


def _names() -> dict[str, Company]:
    if not _NAMES:
        order = list(PURPOSES)
        for company in _table().values():
            known = _NAMES.get(company.name)
            if company.purpose and (known is None or order.index(company.purpose) < order.index(known.purpose)):
                _NAMES[company.name] = company
    return _NAMES


_NAMES: dict[str, Company] = {}


def _is_own(site: str, company: Company) -> bool:
    mine = owner_of(site)
    return bool(mine and mine.owner == company.owner)


def _listed(names: list[str], most: int = 3) -> str:
    if len(names) > most + 1:
        return ", ".join(names[:most]) + f" and {len(names) - most} more"
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1] if names else ""


def _named(site: str) -> str:
    company = company_of(site)
    return company.name if company else site


def answered(seen: dict | None) -> bool:
    """Whether a check saw the page that visitors see. Some websites give an automatic visit an error or a puzzle instead, and some
    aren't opened by the browser because of their certificate."""
    status = (seen or {}).get("status") or 200
    return bool(seen) and not seen.get("refused") and status < 400 and status != 202


def assess(site: str, seen: dict | None, kept: dict | None) -> Risk:
    reasons = [*_tracking(site, seen, kept), *_machine(site, seen), *_security(site, seen, kept), *_access(site, seen, kept), *_keeps(site, seen, kept)]
    parts = {part: min(most, sum(r.points for r in reasons if r.part == part)) for part, (_, most) in PARTS.items()}
    score = min(100, sum(parts.values()))
    return Risk(score, level_of(score), answered(seen), parts, sorted(reasons, key=lambda r: -r.points))


def _tracking(site: str, seen: dict | None, kept: dict | None) -> list[Reason]:
    found, out = followers(site, seen, kept), []
    following = [f for f in found if f.tracks]
    counting = [f for f in following if f.purpose == "stats"]
    rest = [f for f in following if f.purpose != "stats"]
    if rest:
        number = len(following)
        points = 8 if number == 1 else 14 if number <= 4 else 20 if number <= 9 else 26 if number <= 49 else 30
        title = f"{number} companies can follow you here" if number > 1 else f"{rest[0].name} can follow you here"
        text = (f"{_listed([f.name for f in following])}. " if number > 1 else "") + "They see that you were on this website, and can link that to what you do on others."
        if number == 1:
            text = "It sees that you were on this website, and can link that to what you do on others."
        out.append(Reason("tracking", points, title, text, "Choose “Reject all” when the website asks about cookies."))
    elif counting:
        out.append(Reason("tracking", 6, f"{_listed([f.name for f in counting])} count{'s' if len(counting) == 1 else ''} your visits",
                          "The website uses that for statistics about its visitors. It usually recognises you when you come back.", "Choose “Reject all” when the website asks about cookies."))
    marked = sorted({f.name for f in found if f.ids}, key=str.lower)
    if marked:
        cookies = sum(f.ids for f in found)
        out.append(Reason("tracking", 8, f"{cookies} cookies from other companies recognise you" if cookies > 1 else "A cookie from another company recognises you",
                          f"{_listed(marked)} saved a number that no other visitor has, and can read it again on every website they are on.",
                          "Block third-party cookies in your browser's settings. Then these can't recognise you any more."))
    recording = [f.name for f in found if f.purpose == "replay"]
    if recording:
        out.append(Reason("tracking", 8, "Your visit can be recorded", f"{_listed(recording)} can record how you move, scroll and click, and play it back to the website's makers.",
                          "Don't type anything here that you would not want others to read, also when you don't send it."))
    readers = sorted({_named(look["who"]) for look in (seen or {}).get("lookups", []) if look["what"] in ("typing", "fields") and _follows(site, look["who"])}, key=str.lower)
    if readers:
        out.append(Reason("tracking", 5, "Others notice what you type", f"{_listed(readers)} listen{'s' if len(readers) == 1 else ''} to the keyboard or to forms on this website. "
                          "That can be harmless, but it can also be used to read what you type before you send it.", "Don't type anything here that you would not want others to read, also when you don't send it."))
    mine = owner_of(site)
    if mine and any(c.owner == mine.owner and c.tracks for c in _table().values()):
        out.append(Reason("tracking", 10 if mine.tracks else 6, f"It belongs to {mine.owner}", f"{mine.owner} is also present on many other websites, and can add what you do here to what it knows from there.",
                          f"Look at the privacy settings of your {mine.owner} account, or don't sign in when you don't need to."))
    return out


def _follows(site: str, who: str) -> bool:
    company = company_of(who)
    return not same_owner(site, who) and bool(company and company.tracks)


def fingerprinters(site: str, seen: dict | None) -> dict[str, list[str]]:
    """Whose scripts collect enough about the computer to recognise it without a cookie, and what they ask for."""
    asked: dict[str, set[str]] = {}
    for look in (seen or {}).get("lookups", []):
        fact = FACTS.get(look["what"])
        if fact and fact.group == "computer":
            asked.setdefault(look["who"], set()).add(look["what"])
    found = {}
    for who, what in asked.items():
        telling = [name for name in what if FACTS[name].telling == 2 and name not in ("extensions", "local", "programs")]
        if len(telling) >= 2 or (telling and len(what) >= 6):
            found[who] = sorted(what, key=lambda name: (-FACTS[name].telling, name))
    return found


def _machine(site: str, seen: dict | None) -> list[Reason]:
    if not seen:
        return []
    out, prints = [], fingerprinters(site, seen)
    guards = {who for who in prints if (company := company_of(who)) and company.purpose in ("guard", "pay")}
    rest = sorted(prints.keys() - guards, key=lambda who: (who != site, who))
    for group, points, title, text in (
            (rest, 20, "It can recognise your computer without cookies", "That still works after you delete your cookies, and in a private window."),
            (sorted(guards), 8, "A check against robots looks closely at your computer", "That is meant to tell people from robots and thieves. It would also be enough to recognise you.")):
        if group:
            what = sorted({name for who in group for name in prints[who] if FACTS[name].telling == 2}, key=list(FACTS).index)
            names = [_named(who) if who != site else "The website itself" for who in group]
            out.append(Reason("machine", points, title, f"{_listed(names)} asked for: {_listed([FACTS[name].label.lower() for name in what], 6)}. {text}",
                              "A browser such as Firefox or Brave gives away less about your computer." if group is rest else ""))
    asked = {}
    for look in seen.get("lookups", []):
        asked.setdefault(look["what"], set()).add(look["who"])
    for what, title in (("local", "It looks for programs on your computer"), ("extensions", "It looks for browser extensions")):
        if what in asked:
            names = [_named(who) if who != site else "The website itself" for who in sorted(asked[what])]
            out.append(Reason("machine", 15, title, f"{_listed(names)}: {FACTS[what].text[0].lower()}{FACTS[what].text[1:]} Which ones you have can say a lot about you.",
                              "When your browser asks whether this website may reach devices on your network, choose Block." if what == "local" else ""))
    single = [what for what in asked if FACTS[what].telling == 2 and what not in ("local", "extensions") and not any(what in names for names in prints.values())]
    if single:
        single.sort(key=list(FACTS).index)
        out.append(Reason("machine", min(9, 3 * len(single)), f"It asks for {_listed([_plain(what) for what in single])}",
                          "A page rarely needs that to be shown. " + " ".join(FACTS[what].text for what in single[:2])))
    return out


def _plain(what: str) -> str:
    return {"graphics": "your graphics card", "drawing": "a hidden drawing", "sound": "a silent sound", "fonts": "your fonts", "voices": "your reading voices", "devices": "your cameras and microphones",
            "battery": "your battery", "keyboard": "your keyboard layout", "address": "your network address", "programs": "its own app"}.get(what, FACTS[what].label.lower())


def _security(site: str, seen: dict | None, kept: dict | None) -> list[Reason]:
    out = []
    if (seen or {}).get("refused"):
        out.append(Reason("security", 35, "Your browser would warn you about this website", seen["refused"], "Don't go on when your browser shows a warning, and never fill in a password or card number."))
    if seen and seen.get("encrypted") is False:
        out.append(Reason("security", 30, "It isn't encrypted", "Others on the same network can read what you see and type here, and can change it.", "Don't type passwords, card numbers or other private things here."))
    elif seen:
        plain = [other["site"] for other in seen.get("others", []) if other.get("plain")]
        if plain:
            out.append(Reason("security", 5, "Parts of the page aren't encrypted", f"What comes from {_listed(plain)} can be read and changed on the way."))
        protocol = (seen.get("certificate") or {}).get("protocol", "")
        if protocol in ("TLS 1.0", "TLS 1.1", "SSL 3.0"):
            out.append(Reason("security", 15, "Its encryption is out of date", f"It still uses {protocol}, which is no longer safe.", "Don't type passwords or card numbers here."))
    logins = {cookie["name"] for cookie in (kept or {}).get("cookies", [])
              if not cookie.get("secure") and same_owner(site, cookie["domain"]) and (m := meaning_of(cookie["name"], cookie["domain"])).kind == "login" and m.sure}
    if logins:
        out.append(Reason("security", 8, "Your sign-in is poorly protected", f"The cookie that keeps you signed in ({_listed(sorted(logins))}) may also be sent without encryption.",
                          "Sign out when you are done, above all on a network you don't know."))
    return out


GIVEN = ("location", "camera", "microphone", "screenshare", "notifications", "clipboard", "hardware", "idle")


def _access(site: str, seen: dict | None, kept: dict | None) -> list[Reason]:
    out = []
    given = [what for what in GIVEN if any(entry["what"] == what and entry["allowed"] for entry in (kept or {}).get("access", []))]
    if given:
        points = sum(3 if what == "notifications" else 6 for what in given)
        out.append(Reason("access", points, f"It may use your {_listed([_thing(what) for what in given], 8)}", "You allowed that in your browser. It stays allowed until you take it back.",
                          "Click the icon in front of the address in your browser, and switch off what it doesn't need."))
    asked = [what for what in GIVEN if what not in given and any(look["what"] == what for look in (seen or {}).get("lookups", []))]
    if asked:
        out.append(Reason("access", 5 * len(asked), f"It asks for your {_listed([_thing(what) for what in asked], 8)} right away",
                          "It did that as soon as it was opened, before anyone clicked anything.", "Choose Block when your browser asks, unless you know why the website needs it."))
    return out


def _thing(what: str) -> str:
    return {"notifications": "notifications", "hardware": "USB or Bluetooth devices", "idle": "presence", "clipboard": "copied text", "screenshare": "screen"}.get(what, FACTS[what].label.lower())


def _keeps(site: str, seen: dict | None, kept: dict | None) -> list[Reason]:
    out, seen, kept = [], seen or {}, kept or {}
    number = max(len(seen.get("cookies", [])), len(kept.get("cookies", [])))
    if number >= 50:
        out.append(Reason("keeps", 4 if number < 150 else 6, f"It leaves {number} cookies behind", "Most websites need fewer than ten.", "Delete its cookies now and then: click the icon in front of the address in your browser."))
    lasting = [cookie for cookie in seen.get("cookies", []) if cookie.get("id") and (cookie.get("days") or 0) > LONG and same_owner(site, cookie["domain"])]
    if lasting:
        longest = max(cookie["days"] for cookie in lasting)
        out.append(Reason("keeps", 3, f"It wants to recognise you for {_months(longest)}", f"{len(lasting)} of its own cookies hold{'s' if len(lasting) == 1 else ''} a number that only you have.",
                          "Use a private window when you don't want to be recognised."))
    storage = kept.get("storage", {})
    if "background" in {look["what"] for look in seen.get("lookups", [])} or storage.get("background"):
        out.append(Reason("keeps", 1, "It installs a script in your browser", "That script can run when no page of the website is open, for example to show a message."))
    size = max(sum(seen.get("storage", {}).get(name, 0) for name in ("database", "files", "local_bytes")), storage.get("bytes", 0))
    if size > 50_000_000:
        out.append(Reason("keeps", 3, f"It fills {size / 1e6:,.0f} MB of your disk", "That is what it saved itself, next to what your browser keeps to be faster."))
    return out


def _months(days: float) -> str:
    return "more than a year" if days > 366 else "a year" if days > 330 else f"{round(days / 30.4)} months"
