"""The parts that need no browser."""
import struct

import pytest

from webinsights import cache, devtools, leveldb
from webinsights.companies import PURPOSES, _table, company_of, owner_of, place_of, purpose_of, same_owner
from webinsights.cookies import KINDS, meaning_of
from webinsights.machine import FACTS
from webinsights.risk import PARTS, assess, fingerprinters, followers
from webinsights.sites import host_of, is_local, readable, site_of
from webinsights.watch import LOOKUPS


@pytest.mark.parametrize("host, site", [("www.shop.co.za", "shop.co.za"), ("a.b.example.com", "example.com"), ("news.example.co.uk", "example.co.uk"), ("me.github.io", "me.github.io"), ("co.za", "co.za"),
                                        ("192.168.1.1", "192.168.1.1"), ("localhost", "localhost"), ("WWW.Example.COM.", "example.com"), ("city.kawasaki.jp", "city.kawasaki.jp"), ("", ""), ("[::1]", "[::1]"),
                                        ("a.b.c.kobe.jp", "b.c.kobe.jp"), ("bücher.example", "xn--bcher-kva.example")])
def test_websites(host, site):
    assert site_of(host) == site


def test_addresses():
    assert host_of("https://User@Shop.example:8443/x") == "shop.example" and host_of("blob:https://a.example/1") == "a.example"
    assert [host_of(a) for a in ("file:///c:/x", "about:blank", "data:text/html,x", "http://[bad", "")] == [""] * 5
    assert all(map(is_local, ("localhost", "printer.local", "192.168.0.1", "10.1.2.3", "127.0.0.1", "[::1]"))) and not is_local("example.com") and not is_local("8.8.8.8")


def test_names_that_could_fool_the_eye():
    assert readable("xn--bcher-kva.example") == "bücher.example"
    assert readable("xn--80ak6aa92e.com") == "xn--80ak6aa92e.com"        # аррӏе.com in Cyrillic letters
    assert readable("xn--.example") == "xn--.example"


@pytest.mark.parametrize("address, place, name, purpose", [
    ("https://www.google.com/recaptcha/api.js", "www.google.com/recaptcha", "Google reCAPTCHA", "guard"), ("https://fonts.googleapis.com/css2", "fonts.googleapis.com", "Google", "fonts"),
    ("https://securepubads.g.doubleclick.net/x", "doubleclick.net", "Google", "ads"), ("https://stats.g.doubleclick.net/x", "stats.g.doubleclick.net", "Google Analytics", "stats"),
    ("https://connect.facebook.net/en_US/fbevents.js", "connect.facebook.net", "Meta", "ads"), ("https://www.google.com/maps/embed", "www.google.com/maps", "Google", "maps")])
def test_who_is_behind_an_address(address, place, name, purpose):
    assert place_of(address) == place
    company = company_of(place)
    assert (company.name, company.purpose) == (name, purpose)


def test_the_list_of_companies():
    table = _table()
    assert len(table) > 750 and all(company.purpose in PURPOSES or not company.purpose for company in table.values())
    assert all(place == place.lower() and "." in place and " " not in place for place in table)
    assert place_of("https://someone.github.io/x.js") == "someone.github.io" and company_of("nobody-knows.example") is None
    assert purpose_of(["fonts.gstatic.com", "doubleclick.net"]).purpose == "ads" and purpose_of(["nobody.example"]) is None


def test_the_same_owner():
    assert same_owner("youtube.com", "doubleclick.net") and same_owner("bbc.com", "bbci.co.uk") and same_owner("takealot.com", "takealot.net") and same_owner("ebay.com", "ebaystatic.com")
    assert not same_owner("shop.example", "doubleclick.net") and not same_owner("a.example", "ads.example") and not same_owner("shop.example", "www.google.com/recaptcha")


@pytest.mark.parametrize("name, domain, company, kind", [
    ("_ga", "shop.example", "Google Analytics", "stats"), ("_ga_AB12", "shop.example", "Google Analytics", "stats"), ("IDE", "doubleclick.net", "Google", "ads"), ("SID", "google.com", "Google", "login"),
    ("SID", "other.example", "", "works"), ("uid", "criteo.com", "Criteo", "ads"), ("uid", "shop.example", "", ""), ("PHPSESSID", "shop.example", "", "works"), ("csrftoken", "shop.example", "", "guard"),
    ("OptanonConsent", "shop.example", "OneTrust", "choice"), ("anything", "mgid.com", "MGID", "ads"), ("language", "shop.example", "", "settings"), ("wordpress_logged_in_ab", "blog.example", "WordPress", "login"),
    ("g_state", "shop.example", "Google", "settings"), ("zzz", "shop.example", "", ""), ("ASPSESSIONIDQQ", "shop.example", "", "works")])
def test_what_cookies_are_for(name, domain, company, kind):
    meaning = meaning_of(name, domain)
    assert (meaning.company, meaning.kind) == (company, kind) and meaning.text and meaning.kind in KINDS


def test_a_guess_is_called_a_guess():
    assert not meaning_of("my_auth", "shop.example").sure and meaning_of("my_auth", "shop.example").text.startswith("Going by its name")


def test_every_lookup_has_words():
    assert FACTS.keys() == LOOKUPS and all(fact.label and fact.text.endswith(".") for fact in FACTS.values())


# ---------------------------------------------------------------- the risk

def visit(**more) -> dict:
    return {"encrypted": True, "certificate": {"protocol": "TLS 1.3"}, "lookups": [], "others": [], "cookies": [], "storage": {}, "hops": [], **more}


def looked(who: str, *what: str) -> list[dict]:
    return [{"what": name, "who": who, "names": []} for name in what]


def other(site: str, **more) -> dict:
    return {"site": site, "requests": 1, "bytes": 1, "kinds": [], "places": [site], "plain": False, "cookies": 0, "told": [], **more}


def cookie(name: str, domain: str, **more) -> dict:
    return {"name": name, "domain": domain, "days": 365, "size": 20, "secure": True, "http_only": False, "same_site": "", "partitioned": False, "id": True, **more}


def test_a_quiet_website_has_no_risk():
    nothing = assess("shop.example", visit(), None)
    assert (nothing.score, nothing.level, nothing.reasons, nothing.checked) == (0, "low", [], True)
    assert not assess("shop.example", None, None).checked


def test_risk_grows_with_companies():
    names = ["criteo.com", "taboola.com", "outbrain.com", "pubmatic.com", "openx.net", "adform.net", "gumgum.com", "kargo.com", "sovrn.com", "smaato.net", "mgid.com", "seedtag.com"]
    scores = [assess("news.example", visit(others=[other(name) for name in names[:number]]), None).score for number in (0, 1, 3, 6, 12)]
    assert scores == sorted(scores) and scores[0] == 0 and scores[1] == 8 and scores[-1] == 26


def test_harmless_helpers_do_not_count():
    helpers = visit(others=[other("gstatic.com", places=["fonts.gstatic.com"]), other("jsdelivr.net"), other("stripe.com"), other("cookielaw.org"), other("nobody-knows.example")])
    assert assess("shop.example", helpers, None).score == 0


def test_an_unknown_company_counts_once_it_recognises_you():
    found = followers("shop.example", visit(others=[other("nobody-knows.example")], cookies=[cookie("x", "nobody-knows.example")]), None)
    assert found[0].name == "nobody-knows.example" and found[0].tracks
    assert not followers("shop.example", visit(others=[other("nobody-knows.example")], cookies=[cookie("__cf_bm", "nobody-knows.example")]), None)[0].tracks


def test_fingerprints():
    seen = visit(lookups=looked("shop.example", "drawing", "sound", "fonts"))
    assert fingerprinters("shop.example", seen) == {"shop.example": ["drawing", "fonts", "sound"]} and assess("shop.example", seen, None).parts["machine"] == 20
    assert not fingerprinters("shop.example", visit(lookups=looked("shop.example", "browser", "language", "screen", "timezone", "touch", "origin", "wish")))
    guard = assess("shop.example", visit(lookups=looked("hcaptcha.com", "drawing", "sound", "fonts")), None)
    assert guard.parts["machine"] == 8 and "robots" in guard.reasons[0].title


def test_no_encryption_is_at_least_medium():
    assert assess("shop.example", visit(encrypted=False), None).level == "medium"
    refused = assess("shop.example", {"site": "shop.example", "refused": "Its certificate has expired."}, None)
    assert refused.level == "medium" and refused.reasons[0].text == "Its certificate has expired."


def test_a_website_under_a_shared_name_is_its_own():
    """Everyone can have one under github.io, so it isn't GitHub's, and Microsoft is as much a stranger there as anywhere else."""
    for site in ("me.github.io", "me.blogspot.com", "me.appspot.com", "abc123.cloudfront.net", "me.azureedge.net", "me.s3.amazonaws.com", "me.z13.web.core.windows.net", "me.vercel.app"):
        assert owner_of(site) is None and assess(site, visit(), None).score == 0
    assert [owner_of(site).owner for site in ("github.com", "github.io", "bing.com", "grow.withgoogle.com", "google.co.za")] == ["Microsoft", "Microsoft", "Microsoft", "Google", "Google"]
    assert assess("github.com", visit(), None).reasons[0].title == "It belongs to Microsoft"
    page = visit(others=[other("clarity.ms"), other("githubassets.com")], cookies=[cookie("_clck", "me.github.io"), cookie("mine", "me.github.io")])
    assert [(f.name, f.tracks) for f in followers("me.github.io", page, None)] == [("Microsoft Clarity", True), ("GitHub", False)]
    assert same_owner("me.github.io", "me.github.io") and not same_owner("me.github.io", "you.github.io") and same_owner("github.com", "me.github.io")


def test_what_the_browser_keeps_counts_without_a_check():
    kept = {"cookies": [cookie("_ga", "shop.example"), cookie("_fbp", "shop.example")], "others": [{"site": "criteo.com", "files": 2, "bytes": 9, "places": ["criteo.com"]}],
            "access": [{"what": "location", "allowed": True, "when": 0, "host": "shop.example"}, {"what": "camera", "allowed": False, "when": 0, "host": "shop.example"}], "storage": {}}
    known = assess("shop.example", None, kept)
    assert not known.checked and known.parts["tracking"] == 14 and known.parts["access"] == 6 and {f.name for f in followers("shop.example", None, kept)} == {"Criteo", "Meta", "Google Analytics"}


@pytest.mark.parametrize("status, real", [(200, True), (None, True), (202, False), (403, False), (405, False), (503, False)])
def test_a_page_that_was_refused_is_no_reassurance(status, real):
    risk = assess("shop.example", {"status": status, "lookups": [], "others": [], "cookies": []}, None)
    assert risk.score == 0 and risk.checked is real
    warned = assess("shop.example", {"refused": "Its certificate has expired."}, None)
    assert warned.level == "medium" and not warned.checked


def test_the_score_stays_within_100():
    everything = visit(encrypted=False, lookups=looked("evil.example", *FACTS), others=[other(f"x{n}.example", plain=True) for n in range(90)] + [other(place) for place in list(_table())[:300] if "/" not in place],
                       cookies=[cookie("i", f"x{n}.example") for n in range(90)])
    worst = assess("evil.example", everything, {"cookies": [], "others": [], "access": [{"what": what, "allowed": True} for what in FACTS], "storage": {"background": 1, "bytes": 1e9}})
    assert worst.score <= 100 and worst.level == "high" and all(points <= PARTS[part][1] for part, points in worst.parts.items())
    assert all(reason.title and reason.text for reason in worst.reasons)


# ---------------------------------------------------------------- files that browsers write

def test_snappy():
    assert leveldb.unsnappy(b"\x05\x10hello") == b"hello"
    assert leveldb.unsnappy(b"\x0a\x04ab\x1e\x02\x00") == b"ab" * 5          # it repeats itself


@pytest.mark.parametrize("data", [b"", b"\xff" * 12, b"\x05\x1e\x09\x00", b"\xff\xff\xff\xff\x7f\x00", b"\x02\xf0\xff"])
def test_damaged_snappy_ends_quickly(data):
    try:
        assert len(leveldb.unsnappy(data)) <= 8
    except leveldb.Damaged:
        pass


def test_a_damaged_storage_file_is_skipped(tmp_path):
    (tmp_path / "1.ldb").write_bytes(b"\x01" * 400)
    (tmp_path / "2.log").write_bytes(b"\x01" * 400)
    (tmp_path / "3.ldb").write_bytes(b"\0" * 40 + struct.pack("<Q", leveldb.MAGIC))
    assert leveldb.read(tmp_path, b"META:") == {} and leveldb.read(tmp_path / "none", b"") == {}


def test_names_in_the_cache():
    assert cache.split_name("1/0/_dk_https://shop.example https://ads.example https://ads.example/x.js?a b") == ("https://shop.example", "https://ads.example/x.js?a b")
    assert cache.split_name("1/0/_dk_s_https://shop.example https://a.example https://a.example/")[0] == "https://shop.example"
    assert cache.split_name("https://old.example/x") == ("", "")


def test_a_cache_that_goes_in_circles(tmp_path):
    """Each entry names the next one. A damaged file can name an earlier one again."""
    key = b"1/0/_dk_https://a.example https://a.example https://a.example/"
    entry = cache.ENTRY.pack(0, 0xA0010000, 0, 0, 0, 0, 13_443_202_395_125_129, len(key), 0, 5, 7, 0, 0, 0, 0, 0, 0, 0)
    (tmp_path / "index").write_bytes(struct.pack("<7II", cache.MAGIC, 0, 1, 0, 0, 0, 0, 0x10000).ljust(368, b"\0") + struct.pack("<I", 0xA0010000).ljust(4 * 0x10000, b"\0"))
    (tmp_path / "data_1").write_bytes(b"\0" * 8192 + entry.ljust(96, b"\0") + key.ljust(160, b"\0"))
    found = list(cache.files(tmp_path))
    assert [(file.top, file.address, file.bytes) for file in found] == [("https://a.example", "https://a.example/", 12)]
    (tmp_path / "index").write_bytes(b"something else" * 60)
    with pytest.raises(cache.Unreadable):
        list(cache.files(tmp_path))


def test_temporary_files_of_the_browser_are_deleted_too(tmp_path):
    """Browsers leave unfinished downloads of their own among the temporary files, some of them many megabytes."""
    program, visits = tmp_path / "browser.cmd", tmp_path / "visits"
    program.write_text('@echo unfinished> "%TEMP%\\left.tmp"\n@echo %TEMP% %TMP%> "%~dp0said.txt"\n')
    browser = devtools.Browser(str(program), visits / "one", lambda *_: None, True)
    browser.process.wait(20)
    assert (visits / "one-temporary" / "left.tmp").exists()
    browser.close()
    assert (tmp_path / "said.txt").read_text().split(str(visits))[1:] == ["\\one-temporary ", "\\one-temporary\n"] and not list(visits.iterdir())
