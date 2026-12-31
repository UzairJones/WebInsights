"""The recorder, in real browsers, on made-up websites."""
import ctypes
import socket
import threading
import time
import uuid
from pathlib import Path

import pytest

from webinsights.machine import FACTS
from webinsights.watch import LOOKUPS, CannotOpen, Watch, _attempts, _explain, _says_little, clean_address, is_id


@pytest.fixture(scope="module")
def watch(program, web, tmp_path_factory):
    recorder = Watch(program, tmp_path_factory.mktemp("watch") / "visit", True, web.flags)
    yield recorder
    recorder.close()
    assert not list(recorder.browser.folder.parent.iterdir())


@pytest.fixture(scope="module")
def seen(watch, web):
    """All pages at once, as the app does it."""
    found, threads = {}, []
    for host in ("site.test", "clean.test", "sneaky.test", "shop.test", "evil.test"):
        threads.append(threading.Thread(target=lambda host=host: found.__setitem__(host, watch.check(web.address(host)).summary())))
        threads[-1].start()
    for thread in threads:
        thread.join(60)
    return found


def asked(summary: dict, who: str = "") -> set[str]:
    return {look["what"] for look in summary["lookups"] if not who or look["who"] == who}


def test_everything_is_noticed(seen):
    print_, site = asked(seen["site.test"], "tracker.test"), asked(seen["site.test"], "site.test")
    assert {what for what, fact in FACTS.items() if fact.telling == 2 and what not in ("keyboard", "local", "extensions")} <= print_
    assert {"browser", "language", "processor", "memory", "touch", "plugins", "wish", "version", "screen", "timezone", "disk", "origin", "typing", "mouse", "fields", "cookies_set"} <= print_
    assert {"location", "notifications", "camera", "microphone", "local", "extensions", "database", "files", "background", "storage_set", "storage_read", "cookies_read", "cookies_set"} <= site
    assert {"processor", "drawing", "storage_set"} <= asked(seen["site.test"], "other.test")


def test_who_gets_what(seen):
    others = {other["site"]: other for other in seen["site.test"]["others"]}
    assert others.keys() == {"tracker.test", "other.test"}
    assert {"screen", "timezone"} <= set(others["tracker.test"]["told"]) and others["tracker.test"]["plain"]
    cookies = {(cookie["domain"], cookie["name"]): cookie for cookie in seen["site.test"]["cookies"]}
    track, uid = cookies["site.test", "_track"], cookies["px.tracker.test", "uid"]
    assert track["by"] == ["tracker.test"] and track["id"] and 350 < track["days"] < 360
    assert uid["by"] == ["tracker.test"] and uid["id"] and uid["same_site"] == "None"
    assert cookies["site.test", "session"]["http_only"] and cookies["site.test", "session"]["days"] is None and not cookies["site.test", "mine"]["id"]


def test_a_clean_page_is_clean(seen):
    clean = seen["clean.test"]
    assert not asked(clean) and not clean["others"] and [cookie["name"] for cookie in clean["cookies"]] == ["session"]
    assert clean["encrypted"] is False and clean["pages"] == 1 and clean["status"] == 200


def test_a_page_that_hides(seen):
    assert {"browser", "processor", "memory", "touch"} <= asked(seen["sneaky.test"])


def test_amounts(seen):
    storage = seen["shop.test"]["storage"]
    assert storage["local"] == 1 and storage["database"] > 5000 and storage["files"] > 5000 and storage["saved"] >= 2 and storage["saved_bytes"] > 60000


def test_no_value_is_ever_passed_on(seen):
    assert not any(value in repr(seen) for value in ("99887766aabbccdd", "abc123abc123abc", "[1,2,3]", "123456789012345678"))


def test_names_from_a_website_stay_short_and_few(seen):
    evil = seen["evil.test"]
    assert all(len(cookie["name"]) <= 200 for cookie in evil["cookies"]) and asked(evil) <= LOOKUPS


def test_the_page_sees_a_normal_browser(program, web, tmp_path):
    """No trace of WebInsights, and built-in functions still look built in."""
    recorder = Watch(program, tmp_path / "visit", True, web.flags)
    try:
        visit = recorder.visit()
        tab = recorder.open(visit, web.address("sneaky.test"))
        title = recorder.browser.call("Runtime.evaluate", {"expression": "document.title", "returnByValue": True}, tab.session)["result"]["value"]
        assert all(f"{name}() {{ [native code] }}" in title for name in ("function toDataURL", "function toString", "get userAgent")), title
        assert '"toDataURL",[],true,"undefined"' in title
        agent = recorder.browser.call("Runtime.evaluate", {"expression": "navigator.userAgent", "returnByValue": True}, tab.session)["result"]["value"]
        assert "Headless" not in agent
    finally:
        recorder.close()


def test_a_website_that_is_not_there(watch, web):
    with socket.create_server(("127.0.0.1", 0)) as nobody:
        port = nobody.getsockname()[1]
    with pytest.raises(CannotOpen, match="doesn't answer"):
        watch.check(f"http://127.0.0.1:{port}/")
    with pytest.raises(CannotOpen) as problem:
        watch.check(f"https://clean.test:{web.port}/x")        # no encryption where it was asked for, and nothing else works either
    assert not problem.value.unsafe or "encryption" in str(problem.value)


def test_the_reason_that_says_most(watch):
    """A website is tried in several ways, and then only one reason can be shown."""
    assert _attempts("https://shop.example/x") == ["https://shop.example/x", "http://shop.example/x", "https://www.shop.example/x", "http://www.shop.example/x"]
    assert _attempts("https://my.shop.example/") == ["https://my.shop.example/", "http://my.shop.example/"] and _attempts("http://127.0.0.1:1/") == ["http://127.0.0.1:1/"]
    unknown, closed, expired = "net::ERR_NAME_NOT_RESOLVED", "net::ERR_CONNECTION_REFUSED", "net::ERR_CERT_DATE_INVALID"
    assert "expired" in _explain(min([closed, expired, unknown], key=_says_little)) and "doesn't answer" in _explain(min([unknown, closed], key=_says_little))
    assert "no website" in _explain(min([unknown, unknown], key=_says_little)) and "an error" in _explain("net::ERR_HTTP_RESPONSE_CODE_FAILURE")


def test_stopping_while_nobody_answers(watch):
    """A website that takes the call and then says nothing."""
    stop, begun = threading.Event(), time.monotonic()
    with socket.create_server(("127.0.0.1", 0)) as silent:
        threading.Timer(1.5, stop.set).start()
        with pytest.raises(CannotOpen):
            watch.check(f"http://127.0.0.1:{silent.getsockname()[1]}/", stop)
    assert time.monotonic() - begun < 4


def test_a_website_cannot_leave_files_on_the_computer(watch, web):
    """Edge saves a download without asking, also when nobody can see its window."""
    found = ctypes.c_wchar_p()
    assert ctypes.windll.shell32.SHGetKnownFolderPath(uuid.UUID("374de290-123f-4565-9164-39c4925e467b").bytes_le, 0, None, ctypes.byref(found)) == 0
    downloads, name = Path(found.value), "webinsights-test-*"
    assert not list(downloads.glob(name))
    seen = watch.check(web.address("drop.test"))
    time.sleep(0.5)
    left = list(downloads.glob(name))
    for path in left:
        path.unlink()
    assert not left and seen.pages == 1


def test_stopping(watch, web):
    stop, begun = threading.Event(), time.monotonic()
    threading.Timer(0.5, stop.set).start()
    try:
        watch.check(web.address("site.test"), stop)
    except CannotOpen:
        pass
    assert time.monotonic() - begun < 6


@pytest.mark.parametrize("typed, meant", [("takealot.com", "https://takealot.com/"), (" http://a.example/x?y=1#z ", "http://a.example/x?y=1"), ("localhost:8000", "https://localhost:8000/"),
                                          ("https://a.example", "https://a.example/")])
def test_addresses(typed, meant):
    assert clean_address(typed) == meant


@pytest.mark.parametrize("typed", ["", "two words", "file:///c:/x", "javascript:alert(1)", "takealot", "https://u:p@a.example/", "https://", "x" * 3000, "chrome://settings", "https://a.example:99999/"])
def test_addresses_that_are_refused(typed):
    with pytest.raises(CannotOpen):
        clean_address(typed)


@pytest.mark.parametrize("value, is_one", [("99887766aabbccdd", True), ("GA1.1.123456789.1700000000", True), ("en-ZA", False), ("accepted=1", False), ("1700000000", False), ("1700000000123", False),
                                           ("3f2504e0-4f89-41d3-9a0c-0305e82c3301", True), ("true", False), ("", False), ("light-theme-preferred", False)])
def test_what_counts_as_an_id(value, is_one):
    assert is_id(value) is is_one
