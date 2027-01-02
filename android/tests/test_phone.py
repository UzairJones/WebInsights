"""The phone's side of the engine: its words, what the pages may ask, and steering a web view instead of a browser."""
import ast
import json
import queue
import re
import struct
import time
from types import SimpleNamespace

import pytest
from conftest import AGENT, ENGINE, FakePhone, FakeView

OF_A_COMPUTER = re.compile(r"\b(computers?|Windows(?!\.com)|mouse|programs?|keyboard|click(ed)?|disk)\b", re.I)


def wait(true, seconds=10):
    until = time.time() + seconds
    while not true() and time.time() < until:
        time.sleep(0.05)
    return true()


def texts(module):
    """Every text in a file of the engine, without the explanations for programmers."""
    tree = ast.parse((ENGINE / "webinsights" / module).read_text(encoding="utf-8"))
    notes = {id(node.body[0].value) for node in ast.walk(tree) if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef)) and node.body and isinstance(node.body[0], ast.Expr)}
    return [node.value for node in ast.walk(tree) if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in notes and " " in node.value and "\n" not in node.value]


@pytest.mark.parametrize("module", ["machine.py", "risk.py", "companies.py"])
def test_nothing_speaks_of_a_computer(main, module):
    from words import say
    found = texts(module)
    assert len(found) > 20
    assert [text for text in map(say, found) if OF_A_COMPUTER.search(text) and "keyboard" not in text.lower()] == []        # no phone has that one: see below


def test_the_engine_uses_those_words(main):
    from webinsights import companies, machine, risk
    assert not [f for id_, f in machine.FACTS.items() if id_ != "keyboard" and OF_A_COMPUTER.search(f"{f.label} {f.text}")]
    assert not [p for p in companies.PURPOSES.values() if OF_A_COMPUTER.search(f"{p.label} {p.text}")]
    assert risk.Reason("machine", 5, "It looks at your computer", "With a program", "Click the icon").title == "It looks at your phone"


# ---------------------------------------------------------------- what the pages may ask

@pytest.mark.parametrize("name", ["_tell", "__init__", "_phone", "_core", "icons", "browsers", "close_and_read", "set_checks_with", "read_again", "check_most_used", "nothing", ""])
def test_the_pages_cant_ask_for_anything_else(main, phone, name):
    with pytest.raises(ValueError):
        main.call(name, "[]")


def test_what_they_may_ask_is_there(main, phone):
    assert all(callable(getattr(main.pages, name)) for name in main.ASKED)
    about = json.loads(main.call("start", "[]"))
    assert about["view"].startswith("91.") and about["model"] == "Karoo One"
    assert "WebInsights for Android" in json.loads(main.call("notice", "[]"))
    facts = {fact["id"] for fact in json.loads(main.call("computer", "[]"))["facts"]}
    assert "graphics" in facts and not facts & {"keyboard", "extensions"}, "a phone has neither"


@pytest.mark.parametrize("address", ["", " ", "file:///data/data/io.github.uzairjones.webinsights/files/history.db", "content://settings", "javascript:alert(1)", "intent://x#Intent;end", "about:blank", "chrome://inspect", "x" * 5000, "http://", "http://a b"])
def test_only_websites_are_opened(main, phone, address):
    assert json.loads(main.call("check", json.dumps([address])))["problem"]
    assert json.loads(main.call("watch", json.dumps([address])))
    assert not [what for what in phone.done if what[0] == "open"]


@pytest.mark.parametrize("name, given", [("check", [5]), ("check", [None]), ("watch", [["a"]]), ("website", [{"a": 1}]), ("look_up", ["evil.example/../?x"]), ("look_up", [None]), ("forget_website", [7]), ("set_keep_days", ["x"]), ("set_keep_days", [-5]), ("set_keep_days", [10 ** 9])])
def test_odd_questions_do_no_harm(main, phone, name, given):
    try:
        main.call(name, json.dumps(given))
    except (TypeError, ValueError, AttributeError):
        pass        # the app tells the page that it couldn't answer
    assert json.loads(main.call("settings", "[]")) == {"keep_days": 90}
    assert not [what for what in phone.done if what[0] in ("open", "link")]


def test_saving_the_list(main, phone):
    assert json.loads(main.call("export", "[]"))
    (_, text, name, kind), = phone.done
    assert text.startswith("Website,") and re.fullmatch(r"webinsights-\d{4}-\d\d-\d\d\.csv", name) and kind == "text/csv"


# ---------------------------------------------------------------- steering the web view

@pytest.fixture
def browser(main, phone, monkeypatch):
    """Opens a made-up web view. What happens in it ends up in .events."""
    from webinsights import devtools
    made = []

    def make(answers=None):
        phone.view = view = FakeView({"Page.getFrameTree": {"frameTree": {"frame": {"id": "F1"}}}, **(answers or {})})
        monkeypatch.setattr(devtools, "_connect", view.connect)
        events = queue.Queue()
        one = devtools.Browser("webview", None, lambda *event: events.put(event), True)
        one.events, one.view = events, view
        made.append(one)
        return one

    yield make
    for one in made:
        one.close()


def until(test, seconds=5):
    end = time.monotonic() + seconds
    while not test():
        assert time.monotonic() < end, "it never happened"
        time.sleep(0.01)


def test_opening_one_tab(browser):
    one = browser()
    assert one.call("Browser.getVersion")["product"] == "Chrome/91.0.4472.114"
    assert one.call("Target.createTarget", {"url": "about:blank"}) == {"targetId": "F1"}
    session, method, params = one.events.get(timeout=5)
    assert method == "Target.attachedToTarget" and params["sessionId"] == "page" and params["targetInfo"]["type"] == "page"
    assert one.call("Target.setDiscoverTargets", {"discover": True}) == {}, "nothing to do for a web view"
    assert [message["method"] for message in one.view.asked] == ["Page.getFrameTree"]


def test_it_says_what_chrome_would_say(browser):
    one = browser()
    one.call("Browser.getVersion")
    one.call("Emulation.setUserAgentOverride", {"userAgent": "something else"}, "page")
    sent = one.view.asked[-1]["params"]
    assert "wv" not in sent["userAgent"] and "Version/4.0" not in sent["userAgent"] and "Chrome/91.0.4472.114 Mobile" in sent["userAgent"]
    assert sent["userAgentMetadata"]["mobile"] and sent["userAgentMetadata"]["model"] == "Karoo One"
    one.call("Page.addScriptToEvaluateOnNewDocument", {"source": "HOOK"}, "page")
    assert one.view.asked[-1]["params"]["source"].endswith("HOOK") and "Notification" in one.view.asked[-1]["params"]["source"]


def test_cookies_and_storage_of_an_old_web_view(browser):
    one = browser({"Network.getAllCookies": {"cookies": [{"name": "id"}]}, "Storage.getStorageKeyForFrame": {"error": {"message": "'Storage.getStorageKeyForFrame' wasn't found"}}, "DOMStorage.getDOMStorageItems": {"entries": [["a", "1"]]}})
    assert one.call("Storage.getCookies", {"browserContextId": "page"}) == {"cookies": [{"name": "id"}]}
    one.view.say({"method": "Page.frameNavigated", "params": {"frame": {"id": "F1", "url": "https://shop.test:8443/a?b"}}})
    one.events.get(timeout=5)
    key = one.call("Storage.getStorageKeyForFrame", {"frameId": "F1"}, "page")["storageKey"]
    assert one.call("DOMStorage.getDOMStorageItems", {"storageId": {"storageKey": key, "isLocalStorage": True}}, "page")["entries"] == [["a", "1"]]
    assert one.view.asked[-1]["params"] == {"storageId": {"securityOrigin": "https://shop.test:8443", "isLocalStorage": True}}


def test_cookies_that_an_old_web_view_tells_with_the_answer(browser):
    one = browser()
    one.view.say({"method": "Network.responseReceived", "params": {"requestId": "7", "response": {"headers": {"Set-Cookie": "a=1; Path=/\nb=2"}, "requestHeaders": {"Cookie": "c=3; d=4"}}}})
    told = [one.events.get(timeout=5) for _ in range(3)]
    assert told[0][1:] == ("Network.responseReceivedExtraInfo", {"requestId": "7", "headers": {"Set-Cookie": "a=1; Path=/\nb=2"}})
    assert told[1][1] == "Network.requestWillBeSentExtraInfo" and [c["cookie"]["name"] for c in told[1][2]["associatedCookies"]] == ["c", "d"]
    assert told[2][1] == "Network.responseReceived"


def test_long_messages_in_pieces_and_a_ping_between(browser):
    one = browser()
    one.view.say({"method": "Log.entryAdded", "params": {"text": "é" * 70_000}}, pieces=3)
    assert one.events.get(timeout=5)[2]["text"] == "é" * 70_000
    one.view.line.sendall(b"\x89\x02hi")
    one.view.say(b"this is not JSON")
    one.view.say({"method": "Log.entryAdded", "params": {"text": "still there"}})
    assert one.events.get(timeout=5)[2]["text"] == "still there"
    assert one.call("Page.enable", {"long": "x" * 100_000}, "page") == {}
    assert one.view.pongs == [b"hi"]


@pytest.mark.parametrize("bad", [b"\x81\xff" + b"\0" * 8, struct.pack(">BBQ", 0x81, 127, 1 << 40), b"\x88\x00"])
def test_a_connection_that_breaks_ends_everything_that_waits(browser, bad):
    from webinsights import devtools
    one = browser({"Page.navigate": None})
    answers = queue.Queue()
    one.post("Page.navigate", {"url": "https://shop.test"}, "page", answers.put)
    until(lambda: one.view.asked)
    one.view.line.sendall(bad)
    assert "error" in answers.get(timeout=5)
    assert one.closed.wait(5) and one.events.get(timeout=5)[1] == "closed"
    with pytest.raises(devtools.Closed):
        one.call("Page.enable", {}, "page")


def test_an_answer_that_never_comes(browser):
    from webinsights import devtools
    one = browser({"Runtime.evaluate": None})
    with pytest.raises(devtools.Refused, match="no answer"):
        one.call("Runtime.evaluate", {}, "page", timeout=0.3)
    assert one.call("Page.enable", {}, "page") == {}, "the next one still gets its own"


def test_a_web_view_that_doesnt_open(main, phone):
    from webinsights import devtools
    with pytest.raises(devtools.Refused):
        devtools.Browser("webview", None, lambda *_: None, True)


@pytest.mark.parametrize("process, user, right", [(4321, 10123, True), (4321, 10999, False), (99, 10123, False)])
def test_another_app_that_answers_under_that_name(main, monkeypatch, process, user, right):
    """Any app can open a socket with the name of the developer tools. The phone says who is really there."""
    from webinsights import devtools
    closed = []
    line = SimpleNamespace(settimeout=lambda _: None, connect=lambda name: None, getsockopt=lambda *_: struct.pack("3i", process, user, user), close=lambda: closed.append(1))
    monkeypatch.setattr(devtools, "socket", SimpleNamespace(socket=lambda *_: line, AF_UNIX=1, SOCK_STREAM=1, SOL_SOCKET=1))
    monkeypatch.setattr(devtools.os, "getuid", lambda: 10123, raising=False)
    if right:
        assert devtools._connect(4321) is line and not closed
    else:
        with pytest.raises(OSError, match="another app"):
            devtools._connect(4321)
        assert closed


def test_the_name_of_the_browser(main):
    from webinsights import devtools
    agent = devtools.agent_of(AGENT, {"android": "10", "model": "Karoo One"})
    assert agent["userAgentMetadata"]["fullVersion"] == "91.0.4472.114"
    assert devtools.agent_of("something odd", {"android": "10", "model": "x"})["userAgentMetadata"]["fullVersion"] == "0"


# ---------------------------------------------------------------- checks that never end

def test_a_check_that_android_ended(main, tmp_path, monkeypatch):
    from webinsights import api, devtools
    from webinsights.store import Store
    for place, name in ((main, "pages"), (devtools, "phone"), (api, "webbrowser")):
        monkeypatch.setattr(place, name, getattr(place, name))         # starting again replaces them
    store = Store(tmp_path / "history.db")
    store.set_setting("checking", "heavy.example")
    store.close()
    main.start(FakePhone(), str(tmp_path))
    again = main.pages._core
    try:
        job, = main.pages.checks()["jobs"]
        assert (job["name"], job["state"], job["problem"]) == ("heavy.example", "failed", main.LOST)
        assert again.store.setting("checking") == "", "it's said once"
    finally:
        again.stop()


def test_what_is_being_checked_is_remembered_until_the_end(main):
    from webinsights import core
    engine = main.pages._core
    job = core.Job(999, "slow.example", "https://slow.example/", "running")
    engine.jobs.append(job)
    try:
        assert wait(lambda: engine.store.setting("checking", "") == "slow.example")
    finally:
        job.state = "stopped"
    assert wait(lambda: engine.store.setting("checking", "") == "")
    engine.jobs.remove(job)
