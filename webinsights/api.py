"""What the window may ask for. Every public method of Api can be called from its page, so each one checks its input."""
from __future__ import annotations

import base64
import csv
import logging
import os
import time
import webbrowser
from functools import lru_cache
from logging.handlers import RotatingFileHandler
from pathlib import Path

from webinsights import __version__, winapi
from webinsights.core import Core
from webinsights.kept import MOST
from webinsights.machine import FACTS
from webinsights.risk import PARTS
from webinsights.sites import is_local, is_number, readable
from webinsights.watch import CannotOpen

log = logging.getLogger("webinsights.api")

DAYS = (7, 30, 90, 365)


class Api:
    def __init__(self, core: Core):
        self._core = core
        self._window = None

    # ------------------------------------------------------------ overview

    def status(self) -> dict:
        """Asked for all the time, so it is small. The version says whether the rest has to be asked for again."""
        core = self._core
        active = [job.site for job in list(core.jobs) if job.state in ("waiting", "running")]
        return {"version": core.store.version, "ready": core.ready.is_set(), "reading": core.reading, "checking": len(active), "busy": active, "finished": sum(job.ended > 0 for job in list(core.jobs)),
                "watching": bool(core.session and core.session.open)}

    def websites(self) -> dict:
        core = self._core
        core.ready.wait(20)
        locked = sorted({row["browser_name"] for row in core.store.profiles() if row["cookies"] == "locked" and not row["cookies_at"]})
        return {"sites": list(core.known().values())[:MOST], "locked": locked, "cleared": core.cleared, "due": len(core.most_used(50)), "can_check": core.checker() is not None}

    def website(self, name: str) -> dict | None:
        found = self._core.site(str(name)[:300])
        return {**found, "parts": {part: list(about) for part, about in PARTS.items()}} if found else None

    def icons(self) -> dict[str, str]:
        """The browsers' own pictures."""
        return {browser.id: _picture(browser.program) for browser in self._core.browsers() if browser.program}

    # ------------------------------------------------------------ checking

    def checks(self) -> dict:
        core, known = self._core, self._core.known()
        jobs = [{**job.line(), **({name: known[job.site][name] for name in ("score", "level", "checked")} if job.state == "done" and job.site in known else {})}
                for job in reversed(list(core.jobs))]
        recent = sorted((site for site in known.values() if site["checked_at"]), key=lambda site: -site["checked_at"])[:30]
        checker, session = core.checker(), core.session
        return {"jobs": jobs[:60], "recent": recent, "with": checker.name if checker else "", "due": len(core.most_used(50)),
                "session": {"open": session.open, "problem": session.problem, "sites": session.lines()} if session else None}

    def check(self, address: str) -> dict:
        try:
            job = self._core.check(str(address))
        except CannotOpen as exc:
            return {"problem": str(exc)}
        return {"problem": "", "id": job.id, "site": job.site}

    def check_most_used(self, number: int) -> int:
        sites = self._core.most_used(max(1, min(50, number)) if isinstance(number, int) else 10)
        try:
            for site in sites:
                self._core.check(site)
        except CannotOpen:
            return 0
        return len(sites)

    def stop_checks(self) -> None:
        self._core.stop_checks()

    def watch(self, address: str) -> str:
        """Opens a window of its own at an address. Returns what went wrong, if anything."""
        try:
            self._core.watch(str(address))
        except CannotOpen as exc:
            return str(exc)
        return ""

    def stop_watching(self) -> None:
        if self._core.session:
            self._core.session.stop()

    # ------------------------------------------------------------ companies, this computer, browsers

    def companies(self) -> list[dict]:
        self._core.ready.wait(20)
        return [{**company, "names": [readable(site) for site in company["sites"]]} for company in self._core.companies()]

    def computer(self) -> dict:
        looked = self._core.looked()
        return {"facts": [{"id": what, "label": fact.label, "text": fact.text, "group": fact.group, "telling": fact.telling, "sites": looked.get(what, [])} for what, fact in FACTS.items() if fact.group in ("computer", "access")],
                "checked": len(self._core.store.latest())}

    def browsers(self) -> dict:
        core = self._core
        core.ready.wait(20)
        kept, rows = core.store.kept(), {row["key"]: row for row in core.store.profiles()}
        counts: dict[str, dict] = {key: {"websites": 0, "others": 0, "cookies_count": 0, "files": 0, "bytes": 0, "storage": 0, "access": 0} for key in rows}
        for places in kept.values():
            for key, place in places.items():
                count = counts.get(key)
                if count:
                    count["websites" if place["visited"] else "others"] += 1
                    count["cookies_count"] += len(place["cookies"])
                    count["files"] += place["cache"]["files"]
                    count["bytes"] += place["cache"]["bytes"]
                    count["storage"] += sum(place["storage"].get(name, 0) for name in ("local", "database", "files"))
                    count["access"] += sum(entry["allowed"] for entry in place["access"])
        return {"reading": core.reading, "browsers": [
            {"id": browser.id, "name": browser.name, "version": browser.version, "open": browser.open, "can_close": bool(browser.program) and browser.id != "firefox",
             "profiles": [{"key": profile.key, "name": profile.name, **counts[profile.key], **{name: rows[profile.key].get(name) for name in ("cookies", "cache", "settings", "read_at", "cookies_at")}}
                          for profile in browser.profiles if profile.key in rows]} for browser in core.browsers()]}

    def read_again(self) -> None:
        self._core.read_browsers()

    def close_and_read(self, browser: str) -> str:
        """Closes a browser for a moment. The page asks the user twice before it calls this."""
        return self._core.close_and_read(str(browser))

    def look_up(self, site: str) -> bool:
        """Opens VirusTotal in the browser, with the name of the website. Only when asked."""
        name = str(site)
        if name not in self._core.known() or is_local(name) or not all(c.isascii() and (c.isalnum() or c in ".-:") for c in name):
            return False
        return webbrowser.open(f"https://www.virustotal.com/gui/{'ip-address' if is_number(name) else 'domain'}/{name}")

    # ------------------------------------------------------------ settings

    def settings(self) -> dict:
        core, checker = self._core, self._core.checker()
        return {"checkers": [{"id": browser.id, "name": browser.name} for browser in core.browsers() if browser.checks], "checks_with": checker.id if checker else "",
                "keep_days": core.store.setting("keep_days", 90), "folder": str(core.visits.parent), "version": __version__}

    def set_checks_with(self, browser: str) -> None:
        if any(browser == known.id and known.checks for known in self._core.browsers()):
            self._core.store.set_setting("checks_with", browser)

    def set_keep_days(self, days: int) -> None:
        if days in DAYS:
            self._core.store.set_setting("keep_days", days)
            self._core.store.forget(days)

    def forget_website(self, site: str) -> None:
        self._core.store.forget_site(str(site)[:300])

    def clear_history(self) -> None:
        self._core.clear()
        _empty_log()

    def export(self) -> str | None:
        """Every website, as a spreadsheet file. Returns where it was saved."""
        import webview

        # Without a folder, Windows opens the last one used: often a program's own, where nothing may be saved
        chosen = self._window.create_file_dialog(webview.FileDialog.SAVE, directory=winapi.documents_folder(), file_types=("Spreadsheet (*.csv)",),
                                                 save_filename=f"webinsights-{time.strftime('%Y-%m-%d')}.csv")
        if not chosen:
            return None
        path = chosen if isinstance(chosen, str) else chosen[0]
        write_websites(self._core, path)
        return path


@lru_cache(maxsize=20)
def _picture(program: str) -> str:
    try:
        drawn = winapi.icon_png(program)
    except OSError:
        drawn = None
    return "data:image/png;base64," + base64.b64encode(drawn).decode() if drawn else ""


def _empty_log() -> None:
    for handler in logging.getLogger().handlers:
        if isinstance(handler, RotatingFileHandler) and handler.stream:
            with handler.lock:
                handler.stream.seek(0)
                handler.stream.truncate()
                Path(handler.baseFilename + ".1").unlink(missing_ok=True)


def write_websites(core: Core, path: str | os.PathLike) -> None:
    when = lambda moment: time.strftime("%Y-%m-%d %H:%M", time.localtime(moment)) if moment else ""
    with open(path, "w", newline="", encoding="utf-8-sig") as file:
        out = csv.writer(file)
        out.writerow(["Website", "Risk", "Level", "Based on", "Visited", "Last used", "Checked", "Companies that can follow you", "Cookies", "Looks up", "May use", "Kept by", "Reasons"])
        for site in sorted(core.known().values(), key=lambda s: (-s["score"], s["site"])):
            detail = core.site(site["site"])
            if detail:
                out.writerow([_cell(value) for value in (
                    site["name"], site["score"], site["level"], "a check" if site["checked"] else "a failed check" if site["checked_at"] else "what the browsers keep", "yes" if site["visited"] else "no", when(site["last"]), when(site["checked_at"]),
                    "; ".join(other["name"] for other in detail["others"] if other["tracks"]), site["cookies"], "; ".join(look["label"] for look in detail["looks"] if look["telling"] or look["group"] == "access"),
                    "; ".join(FACTS[what].label for what in site["access"]), "; ".join(place["place"] for place in detail["kept"]), "; ".join(reason["title"] for reason in detail["risk"]["reasons"]))])


def _cell(value: object) -> object:
    """Names come from websites; a spreadsheet must not run one that starts like a formula."""
    return "'" + value if isinstance(value, str) and value[:1] in ("=", "+", "-", "@", "\t", "\r") else value
