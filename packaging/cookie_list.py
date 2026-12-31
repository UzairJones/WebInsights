"""Makes webinsights/data/cookies.json, which says what common cookies are for, from the Open Cookie Database:
https://github.com/jkwakman/Open-Cookie-Database (Apache License 2.0)

    python packaging\\cookie_list.py open-cookie-database.csv
"""
import csv
import json
import re
import sys
from pathlib import Path

HOME = Path(__file__).resolve().parents[1]
OUT = HOME / "webinsights" / "data" / "cookies.json"
sys.path.insert(0, str(HOME))

from webinsights.companies import _table  # noqa: E402

KINDS = {"Marketing": "ads", "Analytics": "stats", "Functional": "works", "Security": "works", "Necessary": "works", "Personalization": "settings"}

# The same companies under the names WebInsights uses
KNOWN = {company.name.lower(): company.name for company in _table().values()}
ALSO = {"facebook": "Meta", "instagram": "Meta", "atlas": "Meta", "bing / microsoft": "Microsoft", "xandr": "Microsoft", "twitter": "X", "youtube": "YouTube", "adobe advertising": "Adobe",
        "adobe audience manager": "Adobe", "adobe analytics": "Adobe", "marketo": "Adobe Marketo", "smartadserver": "Equativ", "yandex.metrica": "Yandex Metrica", "dotomi": "Epsilon",
        "fastclick": "Epsilon", "mediaplex": "Epsilon", "blueconic.com": "BlueConic", "smaato": "Verve", "teads": "Outbrain", "casale media": "Index Exchange", "openx.net": "OpenX",
        "bazaar voice": "Bazaarvoice", "dotmetrics": "Ipsos", "visual website optimizer": "VWO", "bluekai": "Oracle", "abtasty": "AB Tasty", "the tradedesk": "The Trade Desk",
        "exponea": "Bloomreach", "heap analytics": "Heap", "active campaign": "ActiveCampaign", "at internet": "Piano", "acuity": "illumin", "bouncex": "Wunderkind", "rapleaf": "LiveRamp",
        "springserve": "Magnite", "spotx": "Magnite", "creativecdn": "RTB House", "adscale.de": "Stroeer", "richaudience": "Rich Audience", "semasio.net": "Semasio", "adition": "Virtual Minds",
        "neustar": "TransUnion", "1rx.io": "Nexxen", "unrulymedia.com": "Nexxen", "betweendigital.com": "Between", "betweendigital": "Between", "the ozone project": "Ozone", "wix.com": "Wix",
        "tawk.to chat": "Tawk.to", "bidswitch.net": "BidSwitch", "csync.loopme.me": "LoopMe", "fathom analytics": "Fathom", "plausible analytics": "Plausible", "amazon web services": "Amazon",
        "piwik": "Matomo"}


def named(platform: str) -> str:
    name = " ".join(platform.split())
    small = name.lower()
    return KNOWN.get(small) or ALSO.get(small) or ("Google" if small.startswith(("google ", "doubleclick")) else name)


names: dict[str, list] = {}
starts: dict[str, list] = {}
with open(sys.argv[1], encoding="utf-8-sig", newline="") as file:
    for row in csv.DictReader(file):
        name, company = row["Cookie / Data Key name"].strip(), named(row["Platform"])
        places = sorted(set(re.findall(r"[a-z0-9-]+(?:\.[a-z0-9-]+)+", row["Domain"].lower())))
        if name and row["Category"] in KINDS:
            entry = [company, KINDS[row["Category"]], *places]
            known = (starts if row["Wildcard match"] == "1" else names).setdefault(name, [])
            if entry not in known:
                known.append(entry)
about = "From the Open Cookie Database, https://github.com/jkwakman/Open-Cookie-Database, Apache License 2.0. Shortened and changed for WebInsights by packaging/cookie_list.py."
OUT.write_text(json.dumps({"about": about, "names": names, "starts": starts}, ensure_ascii=False, separators=(",", ":"), sort_keys=True), encoding="utf-8")
print(f"{OUT.name}: {len(names)} names, {len(starts)} beginnings, {OUT.stat().st_size // 1024} KB")
