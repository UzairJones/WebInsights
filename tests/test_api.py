"""What the window can ask for, and attacks on it: by a website with an odd name, or by another program on this computer."""
import csv
import http.client
import logging
import socket
import subprocess
import threading
import webbrowser
from logging.handlers import RotatingFileHandler

import pytest
from conftest import HOSTILE

from webinsights import app, browsers
from webinsights.api import Api, write_websites
from webinsights.pages import Pages

ODD = [None, 5, -1, 1.5, float("nan"), True, [], {}, [["x"]], "", "x" * 100_000, "\0", "../../x", HOSTILE, "file:///c:/windows/win.ini", r"\\server\share", "chrome/Default", "' OR 1=1 --"]


@pytest.fixture
def api(core, monkeypatch):
    for module, name in ((subprocess, "Popen"), (webbrowser, "open")):
        monkeypatch.setattr(module, name, lambda *_, **__: pytest.fail("it started something"))
    monkeypatch.setattr(browsers, "installed", lambda: pytest.fail("it read the browsers of this computer"))
    return Api(core)


def test_the_page_can_only_call_what_it_should():
    assert {name for name in dir(Api) if not name.startswith("_")} == {
        "status", "websites", "website", "icons", "checks", "check", "check_most_used", "stop_checks", "watch", "stop_watching", "companies", "computer", "browsers", "read_again",
        "close_and_read", "look_up", "settings", "set_checks_with", "set_keep_days", "forget_website", "clear_history", "export"}


@pytest.mark.parametrize("value", ODD, ids=lambda value: repr(value)[:20])
def test_odd_questions_change_nothing(api, value):
    before, version = api.settings(), api._core.store.version
    assert api.website(value) is None and api.look_up(value) is False
    assert api.check(value)["problem"] and api.watch(value) and api.close_and_read(value)
    api.set_checks_with(value)
    api.set_keep_days(value)
    assert api.check_most_used(value) == 0          # there is no browser to check with
    assert api.settings() == before and api._core.store.version == version


def test_what_is_known_fits_together(api):
    listed = {site["site"]: site for site in api.websites()["sites"]}
    shop, page = listed["shop.example"], api.website("shop.example")
    assert (shop["score"], shop["level"]) == (page["risk"]["score"], page["risk"]["level"]) and shop["cookies"] == len(page["cookies"])
    assert shop["companies"] == sum(other["tracks"] for other in page["others"])
    assert listed["doubleclick.net"]["owner"] == "Google" and not listed["doubleclick.net"]["visited"]
    assert {company["name"] for company in api.companies() if company["tracks"]} >= {"Google", "Google Analytics", "Meta"}
    [chrome] = api.browsers()["browsers"]
    assert chrome["profiles"][0]["cookies_count"] == 19 and chrome["profiles"][0]["websites"] == 3 and not chrome["can_close"]
    assert sum(points for points in page["risk"]["parts"].values()) >= page["risk"]["score"]


def test_points_are_explained(api):
    for site in api.websites()["sites"]:
        risk = api.website(site["site"])["risk"]
        for part, points in risk["parts"].items():
            told = sum(reason["points"] for reason in risk["reasons"] if reason["part"] == part)
            assert points == min(told, api.website(site["site"])["parts"][part][1])


def test_virustotal_only_gets_a_name(api, monkeypatch):
    opened = []
    monkeypatch.setattr(webbrowser, "open", lambda address: opened.append(address) or True)
    assert api.look_up("shop.example") and opened == ["https://www.virustotal.com/gui/domain/shop.example"]
    assert not api.look_up(f"{HOSTILE}.example") and not api.look_up("unknown.example") and len(opened) == 1


def test_the_spreadsheet_is_safe_to_open(core, tmp_path):
    write_websites(core, tmp_path / "out.csv")
    with open(tmp_path / "out.csv", encoding="utf-8-sig", newline="") as file:
        rows = list(csv.DictReader(file))
    assert len(rows) == 4 and not [cell for row in rows for cell in row.values() if cell[:1] in ("=", "+", "-", "@")]
    assert next(row for row in rows if row["Website"] == "shop.example")["Based on"] == "a check"


def test_deleting_the_checks_of_one_website(api):
    api.forget_website("shop.example")
    assert api.website("shop.example")["visit"] is None and api.website(f"{HOSTILE}.example")["visit"]


def test_clearing_leaves_nothing_behind(api, core, tmp_path):
    handler = RotatingFileHandler(tmp_path / "webinsights.log", maxBytes=2000, backupCount=1, encoding="utf-8")
    logging.getLogger().addHandler(handler)
    try:
        for n in range(60):
            logging.getLogger("webinsights").error("could not read shop.example %d", n)
        api.clear_history()
        logging.getLogger("webinsights").error("still works")
        files = {path.name: path.read_bytes() for path in tmp_path.glob("*.*") if path.is_file()}
        assert "history.db" in files and not [name for name, content in files.items() if b"shop.example" in content or b"onerror" in content]
        assert files["webinsights.log"].strip() == b"still works"
        assert api.websites()["sites"] == [] and api.websites()["cleared"]
    finally:
        logging.getLogger().removeHandler(handler)
        handler.close()


def test_after_clearing_nothing_is_read_until_asked(core, monkeypatch):
    times = []
    monkeypatch.setattr(browsers, "installed", lambda: times.append(1) or [])
    core.clear()
    monkeypatch.setattr(core._stopped, "wait", lambda seconds: len(times) > 5 or times.append(1) or False)
    core._follow()
    assert len(times) == 6 and core.cleared             # it only waited
    core.read_browsers()
    assert len(times) == 7 and not core.cleared


# ---------------------------------------------------------------- the window's own pages

@pytest.fixture
def pages():
    pages = Pages(app.WEB)
    yield pages
    pages.stop()


def ask(pages, path, host=None, method="GET"):
    connection = http.client.HTTPConnection("127.0.0.1", pages.port, timeout=5)
    connection.request(method, path, headers={"Host": host or f"127.0.0.1:{pages.port}"})
    answer = connection.getresponse()
    return answer.status, answer.getheaders(), answer.read()


def test_pages_are_only_for_the_window(pages):
    assert ask(pages, "/index.html")[2] == (app.WEB / "index.html").read_bytes()
    assert ("Cross-Origin-Resource-Policy", "same-origin") in ask(pages, "/app.js")[1]
    assert ask(pages, "/index.html", host="evil.example")[0] == 404
    for path in ("/", "/../api.py", "/..%2fapi.py", "/..%5capi.py", "/C:/Windows/win.ini", "//127.0.0.1/c$/Windows/win.ini", "/js_api/1"):
        assert ask(pages, path)[0] == 404
    assert ask(pages, "/js_api/1", method="POST")[0] == 501


def test_no_other_program_can_take_the_place_of_the_pages(pages):
    for option in (socket.SO_REUSEADDR, socket.SO_EXCLUSIVEADDRUSE):
        with socket.socket() as other:
            other.setsockopt(socket.SOL_SOCKET, option, 1)
            with pytest.raises(OSError):
                other.bind(("127.0.0.1", pages.port))


def test_a_second_start_shows_the_window_or_waits_for_the_first_to_close(tmp_path, monkeypatch):
    monkeypatch.setattr(app.winapi, "find_window", lambda title: 0)
    first, second = app.OneInstance(tmp_path), app.OneInstance(tmp_path)
    assert first.first and not second.first
    assert second.show_other(patience=0.3)                      # still busy: gives up
    threading.Timer(0.5, first.release).start()
    assert not second.show_other(patience=10)                   # gone: the second one may open
    third = app.OneInstance(tmp_path)
    monkeypatch.setattr(app.winapi, "find_window", lambda title: 1)
    monkeypatch.setattr(app.winapi, "user32", type("Nothing", (), {"ShowWindow": lambda *_: 1, "SetForegroundWindow": lambda *_: 1}))
    assert not third.first and third.show_other(patience=0.3)   # a window to show
    second.release()
