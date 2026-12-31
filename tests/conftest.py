import json
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from web import Web  # noqa: E402

from webinsights import browsers, devtools  # noqa: E402
from webinsights.machine import FACTS  # noqa: E402

HOSTILE = "<img src=x onerror=alert(1)>"
PROGRAMS = {id_: program for id_ in ("chrome", "edge") if (program := browsers._program(browsers.KINDS[id_]))}


@pytest.fixture(scope="session")
def web():
    made_up = Web()
    yield made_up
    made_up.close()


@pytest.fixture(scope="session", params=sorted(PROGRAMS))
def program(request) -> str:
    """Each installed browser that websites can be checked with. Always with a folder of its own, never the user's."""
    return PROGRAMS[request.param]


def browse(program: str, folder: Path, web, hosts: list[str], seconds: float = 2.5) -> None:
    """Visits made-up websites as an ordinary user would, and leaves the profile behind."""
    browser = devtools.Browser(program, folder, lambda *_: None, True, web.flags)
    for host in hosts:
        browser.call("Target.createTarget", {"url": web.address(host)})
        time.sleep(seconds)
    # A cookie that is tied to one website. Browsers only accept those over a real encrypted connection, so it is put in by hand.
    browser.call("Storage.setCookies", {"cookies": [{"name": "puid", "value": "a1b2c3d4e5f6a7b8", "domain": "px.tracker.test", "path": "/", "secure": True, "sameSite": "None",
                                                     "expires": time.time() + 8_000_000, "partitionKey": {"topLevelSite": "https://shop.test", "hasCrossSiteAncestor": True}}]})
    browser.post("Browser.close")
    browser.process.wait(20)


@pytest.fixture(scope="session")
def profile(program, web, tmp_path_factory) -> Path:
    """The folder of someone who visited the shop and the newspaper, and let the shop use their location."""
    folder = tmp_path_factory.mktemp("user") / "User Data"
    browse(program, folder, web, ["shop.test", "news.test"])
    path = folder / "Default" / "Preferences"
    known = json.loads(path.read_text(encoding="utf-8"))
    kinds = known["profile"].setdefault("content_settings", {}).setdefault("exceptions", {})
    kinds["geolocation"] = {f"{web.address('shop.test')[:-1]},*": {"last_modified": "13443202395125129", "setting": 1}}
    kinds["notifications"] = {f"{web.address('news.test')[:-1]},*": {"last_modified": "13443202395125129", "setting": 2}}
    path.write_text(json.dumps(known), encoding="utf-8")
    return folder


def filled(folder: Path, checks: bool = False):
    """The engine with made-up websites, some of them with names that mean harm. It never looks at the browsers of this computer."""
    from webinsights.core import Core, Job
    from webinsights.kept import Reading
    from webinsights.store import Store

    core = Core(Store(folder / "history.db"), folder)
    now, reading = time.time(), Reading(cookies="read", cache="read", settings={"name": HOSTILE, "others": "allowed", "wish": False})
    cookie = {"domain": "shop.example", "days": 390.0, "size": 20, "secure": True, "http_only": False, "same_site": "Lax", "partitioned": False, "id": True, "script": True, "made": now, "used": now}
    for name in ("shop.example", f"{HOSTILE}.example", "=cmd.example"):
        site = reading.site(name)
        site.visited, site.last, site.cached, site.storage = True, now - 7200, [12, 34567], {"local": 200, "database": 50_000}
        site.cookies = [{**cookie, "domain": name, "name": label} for label in ("_ga", "_fbp", HOSTILE, '=HYPERLINK("http://evil.example")', "@x", "n" * 300)]
        site.access = [{"what": "location", "allowed": True, "when": now - 1e6, "host": name}]
        site.other("https://www.google-analytics.com/", 1, 20_000)
        site.other(f"https://{HOSTILE}.example/", 1, 100)
    tracker = reading.site("doubleclick.net")
    tracker.cookies = [{**cookie, "domain": "doubleclick.net", "name": "IDE"}]
    core.store.save_reading("chrome/Default", {"browser": "chrome", "browser_name": "Google Chrome", "name": HOSTILE}, reading)
    seen = {"host": "shop.example", "started": now - 3600, "seconds": 12.0, "pages": 1, "encrypted": True, "certificate": {"protocol": "TLS 1.3", "issuer": HOSTILE, "until": now + 9e6}, "status": 200, "problem": "",
            "lookups": [{"what": what, "who": who, "names": []} for what in FACTS for who in ("shop.example", f"{HOSTILE}.example")],
            "others": [{"site": place, "requests": 3, "bytes": 5, "kinds": [], "places": [place], "plain": True, "cookies": 1, "told": ["screen"]} for place in ("doubleclick.net", f"{HOSTILE}.example")],
            "cookies": [{**cookie, "name": HOSTILE, "domain": f"{HOSTILE}.example"}], "storage": {"local": 3, "database": 5000, "saved": 3, "saved_bytes": 90_000}, "hops": [f"{HOSTILE}.example"]}
    for name in ("shop.example", f"{HOSTILE}.example"):
        core.store.save_check(name, "check", {**seen, "site": name})
    core._found = [browsers.Browser("chrome", "Google Chrome", "", folder, "1.2.3.4", checks, [browsers.Profile("chrome/Default", HOSTILE, folder, folder)])]
    if checks:
        core.jobs.extend(Job(number, f"{HOSTILE}.example", "", state, HOSTILE if state == "failed" else "", now, now) for number, state in enumerate(("done", "failed", "stopped", "running", "waiting")))
    core.ready.set()
    return core


@pytest.fixture
def core(tmp_path):
    engine = filled(tmp_path)
    yield engine
    engine.stop()
    engine.store.close()
