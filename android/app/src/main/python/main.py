"""Between the app and the engine: starts it, and answers what the pages ask."""
from __future__ import annotations

import json
import logging
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import words

words.use()

from webinsights import __version__, api, core, devtools, watch  # noqa: E402
from webinsights.store import Store  # noqa: E402

log = logging.getLogger("webinsights.phone")

core.AT_ONCE = 1        # there is one web view for checks
core.IDLE = 0           # and it closes when it's done
LOST = "Android closed WebInsights during this check. That can happen when a website uses up the memory."


class Phone(api.Api):
    """Every public method can be called from the pages, so each one checks its input."""

    def __init__(self, engine: core.Core, phone):
        super().__init__(engine)
        self._phone = phone

    def start(self) -> dict:
        about = json.loads(self._phone.about())
        return {"shared": self._phone.shared(), "version": about["version"], "engine": __version__, "view": devtools.agent_of(about["agent"], about)["userAgentMetadata"]["fullVersion"],
                "android": about["android"], "model": about["model"], "known": len(self._core.store.latest())}

    def shared(self) -> str:
        """The address another app sent here, once."""
        return self._phone.shared()

    def computer(self) -> dict:
        """What websites can find out about this phone."""
        found = super().computer()
        return {**found, "facts": [fact for fact in found["facts"] if fact["id"] not in ("keyboard", "extensions")]}     # a phone has neither

    def settings(self) -> dict:
        return {"keep_days": self._core.store.setting("keep_days", 90)}

    def export(self) -> bool:
        """Every website, as a spreadsheet file, in a place the user chooses."""
        file = self._core.visits.parent / "export.csv"
        api.write_websites(self._core, file)
        return self._phone.save(str(file), f"webinsights-{time.strftime('%Y-%m-%d')}.csv", "text/csv")

    def source(self) -> bool:
        return self._phone.openLink("https://github.com/UzairJones/WebInsights")

    def notice(self) -> str:
        """Whose work is in this app, and under which licences."""
        return Path(__file__).with_name("notice.txt").read_text(encoding="utf-8")

    # A phone has no other browsers to read, and only one to check with
    icons = browsers = read_again = close_and_read = set_checks_with = None


pages: Phone | None = None


def start(phone, folder: str) -> None:
    """Called once, before anything else."""
    global pages
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(name)s: %(message)s")
    devtools.phone = phone
    watch.SCREEN = tuple(json.loads(phone.about())["screen"])
    api.webbrowser = SimpleNamespace(open=phone.openLink)
    home = Path(folder)
    home.mkdir(parents=True, exist_ok=True)
    engine = core.Core(Store(home / "history.db"), home)
    if lost := engine.store.setting("checking", ""):
        engine.jobs.append(core.Job(0, lost, "", "failed", LOST, ended=time.time()))
        engine.store.set_setting("checking", "")
    engine.start()
    pages = Phone(engine, phone)
    threading.Thread(target=_tell, args=(engine, phone), name="telling", daemon=True).start()


def call(name: str, given: str) -> str:
    """One question from the pages, answered as JSON. Raises if there is no such question."""
    method = None if name.startswith("_") else getattr(pages, name, None)
    if method is None or name not in ASKED:
        raise ValueError(f"no such question: {name[:40]!r}")
    return json.dumps(method(*json.loads(given)))


ASKED = frozenset("""start shared status websites website checks check stop_checks watch stop_watching companies computer look_up settings set_keep_days forget_website clear_history
export source notice""".split())


def stop_browsing() -> None:
    """The user pressed Stop or Done above the website."""
    session = pages._core.session
    if session and session.open:
        session._stop.set()
    pages._core.stop_checks()


def _tell(engine: core.Core, phone) -> None:
    """Shows above the website what was found so far, and remembers what is being checked, in case it never ends."""
    said, kept = (), ""
    while True:
        time.sleep(0.4)
        try:
            checking = next((job.site for job in list(engine.jobs) if job.state == "running"), "")
            if checking != kept:
                engine.store.set_setting("checking", checking)
                kept = checking
            now = progress(engine)
            if now and now != said:
                phone.tell("\n".join(now))
            said = now
        except Exception:
            log.exception("could not show the progress")
            time.sleep(5)


def progress(engine: core.Core) -> tuple[str, str] | None:
    job = next((job.line() for job in list(engine.jobs) if job.state == "running"), None)
    if job:
        others, lookups = job.get("others", 0), job.get("lookups", 0)
        return f"Checking {job['name']}", f"So far {_many(others, 'other website')} and {_many(lookups, 'kind')} of lookups" if others or lookups else "Opening it…"
    session = engine.session
    if session and session.open:
        lines = session.lines()
        return (lines[0]["name"], f"{_many(lines[0]['companies'], 'company', 'companies')} can follow you here") if lines else ("Watching along", "")
    return None


def _many(number: int, one: str, more: str = "") -> str:
    return f"{number} {one if number == 1 else more or one + 's'}"
