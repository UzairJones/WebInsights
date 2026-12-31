"""Reading what Firefox keeps: from a profile that is put together here, and from a real one if Playwright's Firefox is there."""
import os
import sqlite3
import struct
import time

import pytest
from web import HOSTS

from webinsights import browsers, firefox

COOKIES = """CREATE TABLE moz_cookies (id INTEGER PRIMARY KEY, originAttributes TEXT NOT NULL DEFAULT '', name TEXT, value TEXT, host TEXT, path TEXT, expiry INTEGER, lastAccessed INTEGER, creationTime INTEGER,
isSecure INTEGER, isHttpOnly INTEGER, inBrowserElement INTEGER DEFAULT 0, sameSite INTEGER DEFAULT 0, schemeMap INTEGER DEFAULT 0, isPartitionedAttributeSet INTEGER DEFAULT 0, updateTime INTEGER)"""
ACCESS = "CREATE TABLE moz_perms (id INTEGER PRIMARY KEY, origin TEXT, type TEXT, permission INTEGER, expireType INTEGER, expireTime INTEGER, modificationTime INTEGER)"
SECRET = "hunter2-SECRET-99887766"
IN_SHOP = "^partitionKey=%28https%2Cshop.example%29"


def cookie(base, name, host, attributes="", days=30):
    now = time.time()
    base.execute("INSERT INTO moz_cookies(originAttributes, name, value, host, path, expiry, lastAccessed, creationTime, isSecure, isHttpOnly, sameSite) VALUES(?,?,?,?,'/',?,?,?,1,0,1)",
                 (attributes, name, SECRET, host, int((now + days * 86400) * 1000), int(now * 1e6), int(now * 1e6)))


def cached(folder, address, top, content=b"x" * 5000):
    key = f"O^partitionKey=%28https%2C{top}%29,:{address}".encode()
    about = b"hash" + b"\0" * 2 + struct.pack(">8I", 4, 1, int(time.time()), 0, 0, 0, len(key), 0) + key + b"\0request-method\0GET\0"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{abs(hash(address)):040X}").write_bytes(content + about + struct.pack(">I", len(content)))


@pytest.fixture
def profile(tmp_path):
    """Firefox is still open: its last cookies are only in the second file."""
    folder = tmp_path / "abcd.default"
    folder.mkdir()
    base = sqlite3.connect(folder / "cookies.sqlite", isolation_level=None)
    base.execute("PRAGMA journal_mode=WAL")
    base.execute(COOKIES)
    cookie(base, "sid", "shop.example")
    base.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    base.execute("PRAGMA wal_autocheckpoint=0")
    for number in range(400):
        cookie(base, f"n{number}", "shop.example")
    base.execute("DELETE FROM moz_cookies WHERE name LIKE 'n%' AND name NOT IN ('n1', 'n2')")
    cookie(base, "uid", ".tracker.example", IN_SHOP, days=390)
    base.execute("BEGIN")
    cookie(base, "not-yet", "shop.example")
    access = sqlite3.connect(folder / "permissions.sqlite")
    access.execute(ACCESS)
    access.executemany("INSERT INTO moz_perms(origin, type, permission, modificationTime) VALUES(?,?,?,?)", [("https://shop.example", "geo", 1, 1.7e12), ("https://news.example", "desktop-notification", 2, 1.7e12), ("https://x.example", "cookie", 1, 1)])
    access.commit()
    access.close()
    for name in ("https+++shop.example", "https+++frame.tracker.example" + IN_SHOP):
        (folder / "storage" / "default" / name / "ls").mkdir(parents=True)
        (folder / "storage" / "default" / name / "ls" / "data.sqlite").write_bytes(b"x" * 7000)
    for n in range(3):
        cached(folder / "cache2" / "entries", f"https://news.example/{n}.js", "news.example")
    cached(folder / "cache2" / "entries", "https://cdn.tracker.example/t.js", "news.example")
    yield folder
    base.execute("ROLLBACK")
    base.close()


def test_everything_is_found(profile):
    found = firefox.read(profile)
    shop, news = found.sites["shop.example"], found.sites["news.example"]
    assert (found.cookies, found.cache, found.settings["others"]) == ("read", "read", "apart")
    assert {(c["name"], c["domain"], c["partitioned"]) for c in shop.cookies} == {("sid", "shop.example", False), ("n1", "shop.example", False), ("n2", "shop.example", False), ("uid", "tracker.example", True)}
    assert shop.visited and news.visited and not found.sites["tracker.example"].visited
    assert shop.storage == {"local": 14000} and "tracker.example" in shop.others and news.cached == [4, 20000] and news.others["tracker.example"]["files"] == 1
    assert [(a["what"], a["allowed"]) for a in shop.access + news.access] == [("location", True), ("notifications", False)]
    assert "x.example" not in found.sites and SECRET not in repr(found)
    assert 389 < next(c["days"] for c in shop.cookies if c["name"] == "uid") <= 390


def test_cookies_of_others_do_not_count_as_a_visit(profile):
    (profile / "prefs.js").write_text('user_pref("network.cookie.cookieBehavior", 0);\nuser_pref("privacy.globalprivacycontrol.enabled", true);\n')
    found = firefox.read(profile)
    assert found.settings == {"name": "", "others": "allowed", "wish": True}
    assert found.sites["news.example"].visited and found.sites["shop.example"].visited       # one by its files, one because a cookie was kept there


def test_reading_changes_nothing(profile):
    before = {path: (path.stat().st_size, path.stat().st_mtime_ns) for path in profile.rglob("*") if path.is_file()}
    firefox.read(profile)
    assert before == {path: (path.stat().st_size, path.stat().st_mtime_ns) for path in profile.rglob("*") if path.is_file()}


@pytest.mark.parametrize("damage", [b"", b"x" * 40, b"\x37\x7f\x06\x82" + b"\xff" * 5000, b"\0" * 9000, struct.pack(">IIII", 0x377F0682, 3007000, 4096, 0) + b"saltsalt" + b"\0" * 8 + struct.pack(">II", 1, 2**31) + b"saltsalt" + b"\0" * 5000])
def test_a_damaged_second_file(profile, tmp_path, damage):
    copy = tmp_path / "copy"
    copy.mkdir()
    (copy / "cookies.sqlite").write_bytes((profile / "cookies.sqlite").read_bytes())
    (copy / "cookies.sqlite-wal").write_bytes(damage)
    found = firefox.read(copy)
    assert found.cookies == "read" and [c["name"] for c in found.sites["shop.example"].cookies] == ["sid"]


def test_a_damaged_database_is_not_taken_for_an_empty_one(tmp_path):
    (tmp_path / "cookies.sqlite").write_bytes(b"nothing of use" * 500)
    assert firefox.read(tmp_path).cookies == "damaged"
    assert firefox.read(tmp_path / "nowhere").cookies == "none"


def test_profiles(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))
    for name in ("Profiles/abcd.default", "Profiles/empty"):
        (tmp_path / name).mkdir(parents=True)
    (tmp_path / "Profiles/abcd.default/prefs.js").write_text("")
    (tmp_path / "profiles.ini").write_text("[Install1]\nDefault=Profiles/abcd.default\n[Profile0]\nName=Thandi 100%\nIsRelative=1\nPath=Profiles/abcd.default\n[Profile1]\nName=empty\nIsRelative=1\nPath=Profiles/empty\n")
    [profile] = browsers._profiles("firefox", tmp_path)
    assert (profile.key, profile.name) == ("firefox/abcd.default", "Thandi 100%") and profile.cache == tmp_path / "local/Mozilla/Firefox/Profiles/abcd.default/cache2"


def test_a_real_firefox(web, tmp_path):
    from playwright.sync_api import sync_playwright

    with sync_playwright() as play:
        if not os.path.exists(play.firefox.executable_path):
            pytest.skip("Playwright's Firefox isn't installed")
        context = play.firefox.launch_persistent_context(str(tmp_path), headless=True, firefox_user_prefs={
            "network.dns.localDomains": ",".join(HOSTS), "dom.securecontext.allowlist": ",".join(HOSTS), "network.cookie.cookieBehavior": 5, "browser.cache.disk.enable": True})
        page = context.new_page()
        page.goto(web.address("shop.test"))
        page.wait_for_timeout(2500)
        opened = firefox.read(tmp_path)
        context.close()
    closed = firefox.read(tmp_path)
    for found in (opened, closed):
        shop = found.sites["shop.test"]
        assert {"basket", "_fbp"} <= {c["name"] for c in shop.cookies} and shop.visited and shop.cached[0] >= 3
        assert {"other.test", "parts.test"} <= shop.others.keys() and not [site for site in found.sites if not site.endswith("test")]
    assert closed.sites["shop.test"].storage.keys() >= {"local", "database"}        # written with a delay while it is open
