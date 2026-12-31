"""What one browser profile keeps for each website, in the same form for every browser."""
from __future__ import annotations

from dataclasses import dataclass, field

from webinsights.companies import place_of
from webinsights.sites import host_of, site_of

MOST = 50_000           # cookies, and websites
MAYBE_ID = 16           # a value at least this long can hold a number that only one visitor has


@dataclass
class Site:
    site: str
    last: float = 0             # when it was last used, in seconds since 1970
    visited: bool = False       # False for one that only came along with others, such as an advertiser
    cookies: list[dict] = field(default_factory=list)
    storage: dict = field(default_factory=dict)
    access: list[dict] = field(default_factory=list)
    cached: list[int] = field(default_factory=lambda: [0, 0])       # files and bytes
    others: dict[str, dict] = field(default_factory=dict)

    def used(self, when: float) -> None:
        self.last = max(self.last, when)

    def fetched(self, size: int) -> None:
        """A file that was kept to show this website faster. Browsers also fetch a few for themselves, so one or two don't count as a visit."""
        self.cached = [self.cached[0] + 1, self.cached[1] + size]
        self.visited |= self.cached[0] >= 3

    def keep(self, what: str, amount: int) -> None:
        self.storage[what] = self.storage.get(what, 0) + amount

    def other(self, address: str, files: int = 0, size: int = 0) -> None:
        """Something from another website that was fetched or saved while this one was open."""
        name = site_of(host_of(address))
        if name and name != self.site and (name in self.others or len(self.others) < 2000):
            entry = self.others.setdefault(name, {"site": name, "files": 0, "bytes": 0, "places": []})
            entry["files"] += files
            entry["bytes"] += size
            place = place_of(address)
            if place not in entry["places"] and len(entry["places"]) < 20:
                entry["places"].append(place)

    def as_dict(self) -> dict:
        return {"site": self.site, "last": self.last, "visited": self.visited, "cookies": self.cookies, "storage": self.storage, "access": self.access,
                "cache": {"files": self.cached[0], "bytes": self.cached[1]}, "others": sorted(self.others.values(), key=lambda o: -o["files"])}


@dataclass
class Reading:
    sites: dict[str, Site] = field(default_factory=dict)
    cookies: str = ""           # read, locked (the browser is open), none, or damaged
    cache: str = ""             # read, none, or unknown
    settings: dict = field(default_factory=dict)

    def site(self, name: str) -> Site | None:
        if name in self.sites:
            return self.sites[name]
        if not name or len(self.sites) >= MOST:
            return None
        self.sites[name] = found = Site(name)
        return found

    def of(self, address: str) -> Site | None:
        return self.site(site_of(host_of(address)))
