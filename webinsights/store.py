"""What WebInsights remembers between runs, in one SQLite file in the user's profile.

Holds which websites keep something in the browsers, and what was seen when a website was checked. Never the values of cookies.
"""
from __future__ import annotations

import json
import os
import sqlite3
import threading
import time
from pathlib import Path

from webinsights.kept import Reading

SCHEMA = """
CREATE TABLE IF NOT EXISTS profiles(key TEXT PRIMARY KEY, about TEXT, read_at REAL, cookies_at REAL DEFAULT 0);
CREATE TABLE IF NOT EXISTS kept(profile TEXT, site TEXT, data TEXT, PRIMARY KEY(profile, site));
CREATE TABLE IF NOT EXISTS cookies(profile TEXT, site TEXT, data TEXT, PRIMARY KEY(profile, site));
CREATE INDEX IF NOT EXISTS kept_site ON kept(site);
CREATE INDEX IF NOT EXISTS cookies_site ON cookies(site);
CREATE TABLE IF NOT EXISTS checks(id INTEGER PRIMARY KEY AUTOINCREMENT, site TEXT, how TEXT, started REAL, data TEXT);
CREATE INDEX IF NOT EXISTS checks_site ON checks(site, how, started);
CREATE TABLE IF NOT EXISTS settings(name TEXT PRIMARY KEY, value TEXT);
"""
EACH = 10       # checks to keep of one website


def data_folder() -> Path:
    return Path(os.environ.get("WEBINSIGHTS_DATA") or Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "WebInsights")


class Store:
    def __init__(self, path: Path | str):
        if str(path) != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._open = True
        self.version = 0        # goes up with every change, so pages know when to ask again
        self._db = sqlite3.connect(str(path), check_same_thread=False, isolation_level=None)
        self._db.row_factory = sqlite3.Row
        self._db.execute("PRAGMA journal_mode=WAL")
        self._db.execute("PRAGMA synchronous=NORMAL")
        self._db.execute("PRAGMA secure_delete=ON")       # what is deleted is overwritten, not just marked as free
        self._db.executescript(SCHEMA)

    def close(self) -> None:
        """Whatever was still being read or checked can finish, but isn't saved any more."""
        with self._lock:
            self._open = False
            self._db.close()

    def _all(self, sql: str, values=()) -> list[dict]:
        with self._lock:
            return [dict(row) for row in self._db.execute(sql, values)] if self._open else []

    def _change(self, *steps: tuple[str, list[tuple]]) -> None:
        """All of it, or nothing."""
        with self._lock:
            if not self._open:
                return
            self._db.execute("BEGIN")
            try:
                for sql, rows in steps:
                    self._db.executemany(sql, rows)
                self._db.execute("COMMIT")
            except BaseException:
                self._db.execute("ROLLBACK")
                raise
            self.version += 1

    # ------------------------------------------------------------ what browsers keep

    def save_reading(self, key: str, about: dict, reading: Reading) -> None:
        """Replaces what was known of this profile. Cookies that can't be read now stay as they were last time."""
        now, kept, cookies = time.time(), [], []
        for site in reading.sites.values():
            data = site.as_dict()
            found = data.pop("cookies")
            kept.append((key, site.site, json.dumps(data)))
            if found:
                cookies.append((key, site.site, json.dumps(found)))
        about = {**about, "settings": reading.settings, "cookies": reading.cookies, "cache": reading.cache}
        steps = [("INSERT INTO profiles(key, about, read_at) VALUES(?,?,?) ON CONFLICT(key) DO UPDATE SET about=excluded.about, read_at=excluded.read_at",
                  [(key, json.dumps(about), now)]),
                 ("DELETE FROM kept WHERE profile=?", [(key,)]), ("INSERT INTO kept VALUES(?,?,?)", kept)]
        if reading.cookies in ("read", "none"):
            steps += [("DELETE FROM cookies WHERE profile=?", [(key,)]), ("INSERT INTO cookies VALUES(?,?,?)", cookies),
                      ("UPDATE profiles SET cookies_at=? WHERE key=?", [(now, key)])]
        self._change(*steps)

    def keep_profiles(self, keys: list[str]) -> None:
        """Forgets browsers and users that aren't on this computer any more."""
        gone = [(row["key"],) for row in self._all("SELECT key FROM profiles") if row["key"] not in keys]
        if gone:
            self._change(("DELETE FROM kept WHERE profile=?", gone), ("DELETE FROM cookies WHERE profile=?", gone), ("DELETE FROM profiles WHERE key=?", gone))

    def profiles(self) -> list[dict]:
        return [{**json.loads(row["about"]), "key": row["key"], "read_at": row["read_at"], "cookies_at": row["cookies_at"]} for row in self._all("SELECT * FROM profiles")]

    def kept(self, site: str = "") -> dict[str, dict[str, dict]]:
        """website -> profile -> what is kept there: of all websites, or of one."""
        only, values, found = (" WHERE site=?", (site,), {}) if site else ("", (), {})
        for row in self._all("SELECT * FROM kept" + only, values):
            found.setdefault(row["site"], {})[row["profile"]] = {**json.loads(row["data"]), "cookies": []}
        for row in self._all("SELECT * FROM cookies" + only, values):
            place = found.setdefault(row["site"], {}).setdefault(row["profile"], {"site": row["site"], "last": 0, "visited": False, "storage": {}, "access": [],
                                                                                 "cache": {"files": 0, "bytes": 0}, "others": []})
            place["cookies"] = json.loads(row["data"])
        return found

    # ------------------------------------------------------------ what was seen

    def save_check(self, site: str, how: str, data: dict) -> None:
        """how: check, for a visit that touched nothing, or watch, for one where the user looked around."""
        self._change(("INSERT INTO checks(site, how, started, data) VALUES(?,?,?,?)", [(site, how, data.get("started", time.time()), json.dumps(data))]),
                     ("DELETE FROM checks WHERE site=? AND how=? AND id NOT IN (SELECT id FROM checks WHERE site=? AND how=? ORDER BY started DESC LIMIT ?)",
                      [(site, how, site, how, EACH)]))

    def checks(self, site: str) -> list[dict]:
        return [{"id": row["id"], "how": row["how"], **json.loads(row["data"])} for row in self._all("SELECT * FROM checks WHERE site=? ORDER BY started DESC", (site,))]

    def latest(self) -> dict[str, list[dict]]:
        """website -> its last check and its last watched visit, the newest first."""
        found: dict[str, list[dict]] = {}
        for row in self._all("SELECT c.* FROM checks c JOIN (SELECT MAX(id) AS id FROM checks GROUP BY site, how) l ON c.id=l.id ORDER BY c.started DESC"):
            found.setdefault(row["site"], []).append({"how": row["how"], **json.loads(row["data"])})
        return found

    def forget_site(self, site: str) -> None:
        self._change(("DELETE FROM checks WHERE site=?", [(site,)]))

    # ------------------------------------------------------------ settings and housekeeping

    def setting(self, name: str, default=None):
        rows = self._all("SELECT value FROM settings WHERE name=?", (name,))
        return json.loads(rows[0]["value"]) if rows else default

    def set_setting(self, name: str, value) -> None:
        self._change(("INSERT OR REPLACE INTO settings VALUES(?,?)", [(name, json.dumps(value))]))

    def forget(self, older_than_days: float = 0) -> None:
        """Deletes old checks. 0 deletes all of them, and what was read from the browsers."""
        limit = time.time() - older_than_days * 86400 if older_than_days else float("inf")
        everything = [] if older_than_days else [(f"DELETE FROM {table}", [()]) for table in ("kept", "cookies", "profiles")]
        self._change(("DELETE FROM checks WHERE started < ?", [(limit,)]), *everything)
        with self._lock:
            if self._open:
                self._db.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchall()      # recent changes are also kept in a second file
