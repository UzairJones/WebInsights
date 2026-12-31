"""Reading what real browsers keep, from profiles made for these tests."""
import subprocess
import time
from dataclasses import replace
from pathlib import Path

import pytest

from webinsights import browsers, chromium, kept, winapi
from webinsights.sites import site_of


@pytest.fixture(scope="module")
def reading(profile):
    return chromium.read(profile / "Default")


def test_cookies_are_read_without_their_values(reading, profile):
    shop = reading.sites["shop.test"]
    cookies = {cookie["name"]: cookie for cookie in shop.cookies}
    assert reading.cookies == "read" and {"basket", "session", "_fbp"} <= cookies.keys()
    assert cookies["basket"]["script"] and 9.9 < cookies["basket"]["days"] <= 10 and cookies["basket"]["size"] == 1
    assert cookies["session"]["http_only"] and cookies["session"]["days"] is None and not cookies["session"]["script"]
    assert cookies["_fbp"]["id"] and not cookies["basket"]["id"]
    assert "99887766aabbccdd" not in repr(reading) and "123456789012345678" not in repr(reading)


def test_a_cookie_tied_to_one_website_belongs_there(reading):
    tied = [cookie for cookie in reading.sites["shop.test"].cookies if cookie["partitioned"]]
    assert [(cookie["name"], cookie["domain"]) for cookie in tied] == [("puid", "px.tracker.test")]
    tracker = reading.sites["tracker.test"]
    assert [cookie["name"] for cookie in tracker.cookies] == ["uid"] and not tracker.visited


def test_storage_and_cache(reading):
    shop, news = reading.sites["shop.test"], reading.sites["news.test"]
    assert shop.visited and news.visited
    assert shop.storage["local"] > 5 and shop.storage["database"] > 5000 and shop.storage["files"] > 5000 and shop.storage["background"] == 1
    assert shop.cached[0] >= 3 and shop.cached[1] > 60000
    assert abs(shop.last - time.time()) < 300


def test_who_came_along(reading):
    shop = {other["site"]: other for other in reading.sites["shop.test"].as_dict()["others"]}
    assert {"tracker.test", "parts.test", "other.test"} <= shop.keys() and shop["tracker.test"]["files"] == 1
    assert [other["site"] for other in reading.sites["news.test"].as_dict()["others"]] == ["tracker.test"]


def test_access_that_was_given(reading):
    given = reading.sites["shop.test"].access + reading.sites["news.test"].access
    assert [(entry["what"], entry["allowed"]) for entry in given] == [("location", True), ("notifications", False)]


def test_reading_changes_nothing(profile):
    before = {path: (path.stat().st_size, path.stat().st_mtime_ns) for path in profile.rglob("*") if path.is_file()}
    chromium.read(profile / "Default")
    assert before == {path: (path.stat().st_size, path.stat().st_mtime_ns) for path in profile.rglob("*") if path.is_file()}


def test_damaged_files_hide_nothing_else(profile, tmp_path):
    import shutil
    copy = tmp_path / "Default"
    shutil.copytree(profile / "Default", copy)
    (copy / "Preferences").write_text("{", encoding="utf-8")
    for path in [copy / "Network" / "Cookies", copy / "Cache" / "Cache_Data" / "index", *(copy / "Local Storage" / "leveldb").glob("*.log")]:
        path.write_bytes(b"\x07" * 5000)
    found = chromium.read(copy)
    assert found.cookies == "damaged" and found.cache == "unknown"
    assert found.sites["shop.test"].storage["database"] > 5000


def test_nothing_there(tmp_path):
    found = chromium.read(tmp_path)
    assert (found.sites, found.cookies, found.cache) == ({}, "none", "none")


def _browser(program: str, folder, web) -> browsers.Browser:
    return browsers.Browser("chrome", "Test", program, folder, extra=(f"--user-data-dir={folder}", "--no-first-run", "--no-default-browser-check", browsers_quiet(), "--window-position=-3000,-3000", *web.flags))


def browsers_quiet() -> str:
    from webinsights.devtools import QUIET
    return QUIET


def test_an_open_browser_is_closed_and_comes_back(program, web, tmp_path):
    """The whole round, with a browser of its own outside the screen: locked, closed, read, and back with both tabs."""
    folder = tmp_path / "User Data"
    browser = _browser(program, folder, web)
    assert not browser.open
    subprocess.Popen([program, *browser.extra, web.address("shop.test"), web.address("news.test")])
    try:
        assert winapi.wait_until(lambda: browser.open and browsers.has_windows(browser), 20)
        time.sleep(4)
        first = chromium.read(folder / "Default")
        assert first.cookies == "locked" and first.sites["shop.test"].cached[0] >= 1       # the rest can be read meanwhile
        assert browsers.close(browser) is True
        assert {"basket", "session"} <= {cookie["name"] for cookie in chromium.read(folder / "Default").sites["shop.test"].cookies}
        browsers.reopen(browser, windows=True)
        assert winapi.wait_until(lambda: browser.open and browsers.has_windows(browser), 20)
        time.sleep(3)
    finally:
        winapi.close_users_of(browser.lock)
        winapi.wait_until(lambda: not browser.open, 15)
    pages = b"".join(path.read_bytes() for path in (folder / "Default" / "Sessions").glob("*"))
    assert b"shop.test" in pages and b"news.test" in pages


def test_the_windows_of_every_user_come_back(program, web, tmp_path):
    """With several users, Chrome asks who is using it when it starts, instead of opening the windows it had."""
    folder, users = tmp_path / "User Data", {"Default": "shop.test", "Profile 1": "news.test"}
    browser = replace(_browser(program, folder, web), id=Path(program).stem.replace("msedge", "edge"))

    def windows() -> int:
        owners = set(winapi.users_of(browser.lock))
        return sum(owner in owners and kind.startswith("Chrome_WidgetWin") and bool(title) for _, owner, kind, title in winapi.windows())

    def saved(user: str) -> dict[str, bytes]:
        """What a user had open, one file for every time the browser ran."""
        return {path.name: path.read_bytes() for path in (folder / user / "Sessions").glob("Session_*")}

    try:
        for number, (user, host) in enumerate(users.items(), 1):
            subprocess.Popen([program, *browser.extra, f"--profile-directory={user}", web.address(host)])
            assert winapi.wait_until(lambda: browser.open and windows() == number, 20)
        time.sleep(9)       # in its first seconds with a new profile, Edge doesn't remember yet what is open
        assert browsers.close(browser) is True
        before = {user: saved(user) for user in users}
        browser.profiles = browsers._profiles(browser.id, folder)
        assert len(browser.profiles) == 2 and all(any(host.encode() in file for file in before[user].values()) for user, host in users.items())
        browsers.reopen(browser, windows=True)
        assert winapi.wait_until(lambda: windows() == 2, 20)
        time.sleep(3)
    finally:
        winapi.close_users_of(browser.lock)
        winapi.wait_until(lambda: not browser.open, 15)
    for user, host in users.items():
        assert any(host.encode() in file for name, file in saved(user).items() if name not in before[user]), user


def test_finding_browsers():
    """On this computer, so nothing about its users may be part of what a failure prints."""
    facts = {browser.id: (browser.version.count("."), browser.checks, all(profile.key.startswith(browser.id + "/") for profile in browser.profiles)) for browser in browsers.installed()}
    assert facts["edge"] == (3, True, True) and all(fact[2] for fact in facts.values())


def test_a_site_can_not_grow_without_end():
    site = kept.Site("a.example")
    for number in range(5000):
        site.other(f"https://x{number}.example/")
    assert len(site.others) == 2000 and site_of("x1.example") in site.others
