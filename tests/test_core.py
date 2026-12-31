"""The engine with real browsers and made-up websites. The user's own browsers are never touched."""
import time

import pytest

from webinsights import browsers, winapi
from webinsights.core import Core, joined, merged
from webinsights.store import Store
from webinsights.watch import CannotOpen


@pytest.fixture(scope="module")
def core(program, web, profile, tmp_path_factory):
    folder = tmp_path_factory.mktemp("data")
    browser = browsers.Browser("chrome", "Test browser", program, profile, "1.2.3.4", True, browsers._profiles("chrome", profile), extra=(*web.flags, "--window-position=-3000,-3000"))
    patch = pytest.MonkeyPatch()
    patch.setattr(browsers, "installed", lambda: [browser])
    engine = Core(Store(folder / "history.db"), folder)
    engine.start()
    assert engine.ready.wait(20)
    yield engine
    engine.stop()
    engine.store.close()
    patch.undo()
    assert winapi.wait_until(lambda: not list(engine.visits.glob("*")), 5)      # nothing of the visits stays behind


def finished(job, seconds=60):
    assert winapi.wait_until(lambda: job.state not in ("waiting", "running"), seconds), job
    return job


def test_what_the_browsers_say(core):
    known = core.known()
    assert known["shop.test"]["visited"] and not known["shop.test"]["checked"] and known["shop.test"]["access"] == ["location"]
    assert not known["tracker.test"]["visited"] and known["tracker.test"]["cookies"] == 1
    shop = core.site("shop.test")
    assert shop["kept"][0]["place"] == "Test browser" and shop["kept"][0]["cookies_state"] == "read" and shop["visit"] is None
    meta = next(cookie for cookie in shop["cookies"] if cookie["name"] == "_fbp")
    assert (meta["company"], meta["kind"], meta["own"], meta["where"]) == ("Meta", "ads", True, ["Test browser"])
    assert core.site("nowhere.test") is None


def test_the_most_used_come_first(core):
    both = core.most_used(10)
    assert set(both) == {"news.test", "shop.test"} and core.most_used(1) == both[:1]
    assert core.known()[both[0]]["last"] >= core.known()[both[1]]["last"]


def test_checking(core, web):
    jobs = [core.check(web.address(host)) for host in ("shop.test", "site.test", "clean.test")]
    assert core.check(web.address("shop.test")) is jobs[0]          # it is already being done
    assert [finished(job).state for job in jobs] == ["done"] * 3
    known = core.known()
    assert known["shop.test"]["checked"] and known["clean.test"]["level"] == "medium" and known["site.test"]["print"]      # clean.test isn't encrypted
    site = core.site("site.test")
    assert {look["what"] for look in site["looks"] if look["group"] == "access"} == {"location", "notifications", "camera", "microphone"}
    assert next(look for look in site["looks"] if look["what"] == "drawing")["who"] == ["other.test", "tracker.test"]
    assert [entry["how"] for entry in site["history"]] == ["check"]
    assert "news.test" in core.most_used(10) and "shop.test" not in core.most_used(10)


def test_companies(core):
    found = {company["name"]: company for company in core.companies()}
    assert found["tracker.test"]["tracks"] and {"shop.test", "news.test", "site.test"} <= set(found["tracker.test"]["sites"]) and "site.test" in found["tracker.test"]["prints"]
    assert found["Meta"]["sites"] == ["shop.test"] and found["Meta"]["purpose"] == "Advertising"
    assert core.looked()["drawing"] == ["shop.test", "site.test"]        # in the shop, a frame of someone else does it


def test_a_check_that_fails(core):
    job = finished(core.check("https://nothing.invalid/"))
    assert job.state == "failed" and "no website with that address" in job.problem
    with pytest.raises(CannotOpen):
        core.check("file:///c:/windows/win.ini")


def test_stopping_the_checks(core, web):
    jobs = [core.check(web.address(host)) for host in ("shop.test", "site.test", "clean.test", "news.test")]
    time.sleep(0.3)
    core.stop_checks()
    assert {finished(job, 10).state for job in jobs} == {"stopped"}


def test_watching_along(core, web):
    """A window of its own outside the screen: the user goes from the shop to the newspaper, and closes the window."""
    core.watch(web.address("shop.test"))
    session = core.session
    with pytest.raises(CannotOpen, match="already"):
        core.watch(web.address("clean.test"))
    assert winapi.wait_until(lambda: any(line["cookies"] >= 3 for line in session.lines()), 25)
    tab = next(iter(session.visit.tabs.values()))
    session.recorder.go(tab, web.address("news.test"))
    assert winapi.wait_until(lambda: {line["site"] for line in session.lines()} == {"shop.test", "news.test"}, 10)
    person = session.recorder.browser.call("Runtime.evaluate", {"expression": "navigator.webdriver", "returnByValue": True}, tab.session)["result"]["value"]
    assert person is False
    time.sleep(2)
    session.recorder.browser.post("Target.closeTarget", {"targetId": tab.target})
    assert winapi.wait_until(lambda: not session.open, 20) and not session.problem
    assert [entry["how"] for entry in core.site("news.test")["history"]] == ["watch"] and "watch" in core.site("shop.test")["visit"]["how"]


def test_putting_visits_together():
    one = {"site": "a.example", "encrypted": True, "lookups": [{"what": "screen", "who": "a.example", "names": []}], "others": [], "cookies": [], "storage": {"local": 1}, "hops": []}
    two = {**one, "encrypted": False, "lookups": [{"what": "screen", "who": "b.example", "names": []}], "storage": {"local": 5},
           "others": [{"site": "b.example", "requests": 1, "bytes": 1, "kinds": [], "places": ["b.example"], "plain": False, "cookies": 0, "told": []}]}
    both = merged([one, two])
    assert len(both["lookups"]) == 2 and len(both["others"]) == 1 and both["storage"]["local"] == 5 and both["encrypted"] is False
    assert merged([]) is None and merged([one]) is one and joined([]) is None
    assert merged([{**one, "status": 403}, {**two, "status": 200}])["status"] == 200        # refused by itself, but the user could look around


def test_the_store_forgets(tmp_path):
    store = Store(tmp_path / "history.db")
    for days in (0, 40):
        store.save_check(f"secret-{days}.example", "check", {"started": time.time() - days * 86400, "lookups": []})
    store.forget(30)
    assert store.latest().keys() == {"secret-0.example"}
    for number in range(15):
        store.save_check("many.example", "check", {"started": number, "lookups": []})
    assert len(store.checks("many.example")) == 10
    store.forget()
    assert not store.latest() and not store.kept()
    store.close()
    assert not any(b"secret-" in path.read_bytes() for path in tmp_path.iterdir())
