"""The pages themselves, in a real browser, with websites and cookies that have dangerous names."""
import time

import pytest
from conftest import HOSTILE, PROGRAMS, filled
from playwright.sync_api import sync_playwright

from webinsights import app
from webinsights.api import Api
from webinsights.core import Job
from webinsights.pages import Pages

VIEWS = {"Websites": "You use 3 websites", "Check a website": "Check a website", "Companies": "can follow you", "Your computer": "What websites can find out", "Browsers": "Your browsers", "Settings": "Settings"}
BRIDGE = """window.pywebview = { api: new Proxy({}, { get: (_, name) => (...args) => window.callApi(name, args) }) };
addEventListener('load', () => dispatchEvent(new Event('pywebviewready')));"""
TOO_WIDE = """() => [document.documentElement, document.querySelector('#main'), ...document.querySelectorAll('main .page, main .card, main table, main .head')]
.filter((node) => node.scrollWidth > node.clientWidth + 1).map((node) => `${node.tagName}.${node.className} ${node.scrollWidth} > ${node.clientWidth}`)"""
LINES = """(counts) => {        // on which line the filters, the search box and the sort menu are
  document.querySelectorAll('.tabs span').forEach((count, n) => { if (counts) count.textContent = counts[n]; });
  return ['.tabs button:last-child', '.bar input', '.bar select'].map((name) => { const box = document.querySelector(name).getBoundingClientRect(); return Math.round(box.top + box.height / 2); });
}"""
UNNAMED = """() => [...document.querySelectorAll('button, input, select, summary, progress')].filter((node) => !(node.textContent.trim() || node.getAttribute('aria-label'))).map((node) => node.outerHTML.slice(0, 80))"""


@pytest.fixture(scope="module")
def chromium():
    with sync_playwright() as play:
        # With scrollbars, because the app's window has them too and they take up room
        browser = play.chromium.launch(executable_path=PROGRAMS.get("chrome") or PROGRAMS["edge"], ignore_default_args=["--hide-scrollbars"])
        yield browser
        browser.close()


@pytest.fixture(params=[(900, "dark"), (1240, "light"), (1900, "light")], ids=["narrow", "usual", "wide"])
def page(request, chromium, tmp_path):
    core, pages = filled(tmp_path, checks=True), Pages(app.WEB)
    api, trouble = Api(core), []
    context = chromium.new_context(viewport={"width": request.param[0], "height": 700}, color_scheme=request.param[1])
    page = context.new_page()
    page.set_default_timeout(8000)
    page.on("console", lambda message: trouble.append(message.text) if message.type in ("error", "warning") else None)
    page.on("pageerror", lambda error: trouble.append(str(error)))
    page.on("dialog", lambda dialog: (trouble.append("a name ran as a script"), dialog.dismiss()))
    page.expose_function("callApi", lambda name, args: getattr(api, name)(*args))
    page.add_init_script(BRIDGE)
    page.goto(pages.address + "index.html")
    page.wait_for_selector("tbody")
    page.core = core
    yield page
    context.close()
    pages.stop()
    core.stop()
    core.store.close()
    assert not trouble


def look(page):
    assert page.evaluate(TOO_WIDE) == [] and page.evaluate(UNNAMED) == []
    assert page.locator("main img").count() == 0


def view(page, name):
    page.click(f"#nav button:has-text('{name}')")
    page.wait_for_selector(f"h1:has-text(\"{VIEWS[name]}\")")


def test_every_page_shows_names_as_they_are(page):
    for name in VIEWS:
        view(page, name)
        look(page)
        assert HOSTILE in page.inner_text("main") or name in ("Your computer", "Browsers", "Settings")
    view(page, "Websites")
    for site in ("shop.example", f"{HOSTILE}.example", "=cmd.example"):
        page.locator("button.cover", has_text=site).first.click()
        page.wait_for_selector(".risk")
        for more in page.locator("details").all():
            more.evaluate("(node) => { node.open = true; }")
        look(page)
        assert site in page.inner_text("h1") and HOSTILE in page.inner_text("main")
        page.keyboard.press("Escape")
        page.wait_for_selector("tbody")


def test_finding_a_website(page):
    def names():
        return page.locator("button.cover").all_inner_texts()

    assert len(names()) == 3
    page.click("text=Never opened")
    assert names() == ["doubleclick.net"] and "Google" in page.inner_text("tbody")
    page.click("button:has-text('All')")
    page.fill("input[type=search]", "shop")
    assert names() == ["shop.example"] and page.evaluate("document.activeElement.type") == "search"
    page.fill("input[type=search]", "nothing like it")
    assert names() == [] and "nothing like it" in page.inner_text(".empty")
    page.fill("input[type=search]", "")
    page.select_option("select", "name")
    assert names() == sorted(names())


def test_the_search_box_and_the_sort_menu_share_a_line(page):
    """Real browsers know many more websites than these, which makes the filters wider."""
    usual = page.viewport_size["width"] == 1240
    if usual:
        page.set_viewport_size({"width": 1224, "height": 760})         # what is left inside the window the app opens with
    for counts in (None, [148, 37, 52, 59, 96, 213], [1284, 312, 455, 517, 1043, 2961]):
        filters, search, sort = page.evaluate(LINES, counts)
        assert abs(search - sort) <= 1 and (abs(filters - sort) <= 1 or not usual or (counts and counts[0] > 999))
        look(page)


def test_an_open_page_follows_along(page):
    """What the user is in the middle of stays as it is when something changes."""
    page.locator("button.cover", has_text="shop.example").click()
    page.wait_for_selector("details")
    page.locator("details summary").first.click()
    before = page.inner_text(".risk b")
    page.core.store.forget_site("shop.example")
    page.wait_for_selector("text=so far")
    assert page.inner_text(".risk b") != before
    page.click("button:has-text('Check now')")          # others being checked don't stand in the way
    page.wait_for_selector("button:disabled:has-text('Checking')")
    page.core.jobs[-1].state = "done"
    page.wait_for_selector("button:has-text('Check now')")


def test_a_website_that_refused_its_check(page):
    """It showed an error instead of its page, so a low number says nothing."""
    page.core.store.save_check("shop.example", "check", {"site": "shop.example", "host": "shop.example", "started": time.time(), "seconds": 3.0, "pages": 1, "encrypted": True, "certificate": {},
                                                         "status": 403, "problem": "", "lookups": [], "others": [], "cookies": [], "storage": {}, "hops": []})
    page.core.jobs.append(Job(9, "shop.example", "", "done", "", time.time(), time.time()))
    page.wait_for_selector("tr:has-text('shop.example') >> text=Couldn’t be checked")
    page.wait_for_selector("tr:has-text('shop.example') >> text=so far")
    page.click("button:has-text('Not checked')")
    assert "shop.example" in page.locator("button.cover").all_inner_texts()
    page.locator("button.cover", has_text="shop.example").click()
    page.wait_for_selector(".risk >> text=didn’t show the check its real page")
    look(page)
    view(page, "Check a website")
    page.wait_for_selector("text=It didn’t show the check its real page")
    look(page)


def test_a_website_that_the_browser_refused(page):
    """Nothing was seen of it, which isn't the same as seeing that nothing is there."""
    page.core.store.save_check("new.example", "check", {"site": "new.example", "started": time.time(), "refused": "The browser refused to open it: its certificate has expired."})
    page.wait_for_selector("tr:has-text('new.example') >> text=Medium so far")
    assert "Nobody seen" not in page.inner_text("tr:has-text('new.example')") and "Nothing special" not in page.inner_text("tr:has-text('new.example')")
    page.locator("button.cover", has_text="new.example").click()
    page.wait_for_selector(".risk >> text=wouldn’t open it")
    text = page.inner_text("main")
    assert "its certificate has expired" in text and "didn’t get to see the website" in text and "does everything itself" not in text
    look(page)


def test_a_mistyped_address_stays_in_the_box(page):
    view(page, "Check a website")
    page.fill("#address", "sh op.example")
    page.click("button:text-is('Check')")
    page.wait_for_selector("#toast.on")
    assert page.input_value("#address") == "sh op.example"
    page.fill("#address", "shop.example")
    page.click("button:text-is('Check')")
    page.wait_for_selector("li:has-text('shop.example') >> text=Waiting for its turn")
    assert page.input_value("#address") == ""


def test_clearing_takes_a_second_click(page):
    view(page, "Settings")
    page.click("button:has-text('Clear everything')")
    assert page.core.store.latest()
    page.click("button:has-text('Yes, clear it')")
    page.wait_for_selector("text=Everything was cleared.")
    assert not page.core.store.latest()
    page.click("#nav button:has-text('Websites')")
    page.wait_for_selector("button:has-text('Read my browsers')")
