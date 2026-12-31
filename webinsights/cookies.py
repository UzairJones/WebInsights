"""What a cookie is for, going by its name and by who set it. Values are never needed for that."""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from functools import cache, lru_cache
from pathlib import Path

from webinsights.companies import company_of

LIST = Path(__file__).with_name("data") / "cookies.json"

KINDS = {
    "ads": ("Advertising", "Recognises you, to choose adverts or to see whether they work."),
    "stats": ("Statistics", "Counts visitors and what they do."),
    "login": ("Signed in", "Keeps you signed in. Whoever has this cookie can get into your account."),
    "works": ("Needed", "Makes the website work, for example by remembering your visit from one page to the next."),
    "guard": ("Security", "Tells people from robots, or protects forms against misuse."),
    "choice": ("Your cookie choice", "Remembers which cookies you accepted."),
    "settings": ("Settings", "Remembers something you chose, such as a language."),
    "": ("Unknown", "Nobody has described this cookie. Websites are free to choose the names."),
}
FOLLOWS = ("ads", "stats")

# The ones people meet most, in our own words. A * at the end stands for anything.
_OWN = """
Google Analytics | stats | Gives you a number, so your visits can be counted together. | _ga _ga_* __utma FPID FPLC
Google Analytics | stats | Counts what you do during one day. | _gid _gat _gat_* __utmb __utmc __utmt __utmz
Google | ads | Recognises you on the many websites that show Google's adverts. | IDE DSID __gads __gpi __gpi_optout __eoi _gcl_au _gcl_aw _gcl_dc _gcl_gb _gcl_gs FPGCLAW FPAU ar_debug
Google | works | Only tests whether your browser accepts cookies. | test_cookie receive-cookie-deprecation
Google | login | Keeps you signed in to Google. | SID HSID SSID APISID SAPISID LSID __Secure-1PSID __Secure-3PSID __Secure-1PSIDTS __Secure-3PSIDTS __Secure-1PSIDCC __Secure-3PSIDCC __Secure-1PAPISID __Secure-3PAPISID SIDCC __Host-1PLSID __Host-3PLSID __Host-GAPS LOGIN_INFO
Google | ads | Remembers your settings for Google, and is used to choose adverts. | NID
Google | settings | Remembers small settings for Google. | AEC SOCS CONSENT OTZ DV 1P_JAR SEARCH_SAMESITE
YouTube | ads | Recognises you on websites that show YouTube videos. | VISITOR_INFO1_LIVE VISITOR_PRIVACY_METADATA YSC __Secure-ROLLOUT_TOKEN __Secure-YNID __Secure-YEC
Google | settings | Remembers whether you closed the window that offers to sign in with Google. | g_state
Google | choice | Remembers your cookie choice, for adverts from Google. | FCCDCF FCNEC FCOEC
Meta | ads | Tells Facebook and Instagram which of their users visited this website. | _fbp _fbc fr
Meta | login | Keeps you signed in to Facebook or Instagram. | c_user xs sessionid ds_user_id
Meta | guard | Recognises your browser, also when you aren't signed in to Facebook. | datr sb ig_did mid
Microsoft | ads | Recognises you on websites that show Microsoft's adverts. | MUID MUIDB MR SRM_B _uetsid _uetvid ANONCHK SM MSPTC uuid2 anj XANDR_PANID usersync
Microsoft Clarity | stats | Recognises your visits, so they can be recorded and played back. | _clck _clsk CLID
Microsoft | login | Keeps you signed in to Microsoft. | ESTSAUTH ESTSAUTHPERSISTENT MSPAuth MSPProf WLSSC RPSSecAuth
Hotjar | stats | Recognises your visits, so they can be recorded and played back. | _hjSession_* _hjSessionUser_* _hjid _hjFirstSeen _hjAbsoluteSessionInProgress _hjTLDTest
TikTok | ads | Tells TikTok which of its users visited this website. | _ttp _tt_enable_cookie ttcsid ttcsid_*
LinkedIn | ads | Recognises LinkedIn's users on other websites. | li_sugr UserMatchHistory AnalyticsSyncHistory li_fat_id ln_or bcookie lidc
LinkedIn | login | Keeps you signed in to LinkedIn. | li_at liap
X | ads | Recognises you on websites with buttons or adverts from X. | guest_id guest_id_ads guest_id_marketing personalization_id muc_ads
X | login | Keeps you signed in to X. | auth_token twid
Pinterest | ads | Recognises Pinterest's users on other websites. | _pin_unauth _pinterest_ct_ua _pinterest_sess
Snapchat | ads | Recognises Snapchat's users on other websites. | _scid _scid_r sc_at _ScCbts _sctr
Reddit | ads | Recognises Reddit's users on other websites. | _rdt_uuid rdt_uuid
Criteo | ads | Recognises you, to show you products you looked at before. | cto_bundle cto_bidid cto_tld_test uid_criteo
Adobe | stats | Gives you a number, so your visits can be counted together. | AMCV_* AMCVS_* s_vi s_fid s_cc s_sq s_ppv s_ppvl s_nr s_nr365 s_lv s_lv_s s_ips s_tp demdex dextp mbox s_invisit s_ens* s_gpv* s_cm s_cmrun s_cvp*
Cloudflare | guard | Tells people from robots. It is gone after half an hour. | __cf_bm
Cloudflare | guard | Tells people from robots, or keeps visitors on the same server. | _cfuvid cf_clearance __cfruid __cflb cf_chl_* cf_ob_info
Akamai | guard | Tells people from robots. | _abck bm_sz bm_sv bm_mi ak_bmsc bm_ss bm_s bm_so bm_lso bm_ls
DataDome | guard | Tells people from robots. | datadome
HUMAN | guard | Tells people from robots. | _px _px2 _px3 _pxvid _pxhd _pxde pxcts
Radware | guard | Tells people from robots. | __uzma* __uzmb* __uzmc* __uzmd* __uzme* __uzmf* __uzml* __ssds __ssuz*
Imperva | guard | Tells people from robots. | incap_ses_* visid_incap_* nlbi_* reese84
Amazon | works | Keeps you on the same server. | AWSALB AWSALBCORS AWSALBTG AWSALBTGCORS AWSELB AWSELBCORS
Amazon | guard | Tells people from robots. | aws-waf-token
Amazon | ads | Recognises you on websites that show Amazon's adverts. | ad-id ad-privacy
Amazon | works | Remembers your visit and your basket. | session-id session-id-time ubid-main ubid-acb* session-token i18n-prefs lc-acb* csm-hit
Amazon | login | Keeps you signed in to Amazon. | at-main at-acb* sess-at-main sess-at-acb* x-main x-acb*
OneTrust | choice | Remembers which cookies you accepted. | OptanonConsent OptanonAlertBoxClosed eupubconsent-v2 OTAdditionalConsentString
 | choice | Remembers which cookies you accepted. | CookieConsent cookieconsent_status cookie_consent euconsent-v2 euconsent addtl_consent usprivacy didomi_token cookieyes-consent CONSENTMGR notice_preferences notice_gdpr_prefs cmapi_cookie_privacy moove_gdpr_popup borlabs-cookie complianz_* cmplz_* viewed_cookie_policy cookielawinfo-* tarteaucitron _iub_cs-* gdpr cookie-agreed cookies_policy _sp_su consentUUID consentDate __cmpcc __cmpconsent* __cmpconsentx* cookie_notice_accepted
 | works | Keeps your visit together, from one page to the next. It is gone when you close the browser. | PHPSESSID JSESSIONID ASP.NET_SessionId ASPSESSIONID* connect.sid laravel_session _session_id session sid SESSION sessid CFID CFTOKEN .AspNetCore.Session
 | guard | Protects forms against misuse by other websites. | csrftoken XSRF-TOKEN _csrf csrf_token csrf __RequestVerificationToken* .AspNetCore.Antiforgery.* ct0 _csrf_token __Host-csrf*
WordPress | login | Keeps you signed in to this website. | wordpress_logged_in_* wordpress_sec_*
WordPress | settings | Remembers how you like the website's own pages. | wp-settings-* wp-settings-time-* wordpress_test_cookie wp_lang
WooCommerce | works | Remembers your basket. | woocommerce_cart_hash woocommerce_items_in_cart wp_woocommerce_session_*
Shopify | stats | Counts your visits to this shop. | _shopify_y _shopify_s _shopify_sa_p _shopify_sa_t _shopify_essential _y _s _orig_referrer _landing_page
Shopify | works | Remembers your basket. | cart_sig cart_ts cart_currency localization secure_customer_sig keep_alive
HubSpot | stats | Recognises you, and links your visits to the emails you get from this website. | __hstc __hssc __hssrc hubspotutk __hs_opt_out __hs_initial_opt_in
Datadog | works | Reports to the website's makers what goes wrong or is slow. | _dd_s dd_cookie_test_*
New Relic | works | Reports to the website's makers what goes wrong or is slow. | NRBA_SESSION NREUM
Chartbeat | stats | Counts how long you read a page. | _cb _cb_ls _cb_svref _chartbeat2 _chartbeat4 _v__chartbeat3 _cbt
Comscore | stats | Counts the visitors of many websites together. | _scor_uid UID XID
Quantcast | stats | Counts the visitors of many websites together. | __qca mc
Parse.ly | stats | Counts what you read. | _parsely_visitor _parsely_session _parsely_slot_click
Tealium | stats | Gives you a number, so your visits can be counted together. | utag_main utag_main_* utag_main__* TEAL
Segment | stats | Gives you a number, so your visits can be counted together. | ajs_anonymous_id ajs_user_id ajs_group_id
Amplitude | stats | Gives you a number, so your visits can be counted together. | AMP_* AMP_MKTG_* amplitude_id_*
Mixpanel | stats | Gives you a number, so your visits can be counted together. | mp_*
Optimizely | stats | Shows different visitors different versions, and remembers which one you got. | optimizelyEndUserId optimizelySession optimizely* 
VWO | stats | Shows different visitors different versions, and remembers which one you got. | _vwo_uuid _vwo_uuid_v2 _vis_opt_* _vwo_ds* _vwo_sn _vwo_ssm
Prebid | ads | Recognises you, so advertisers can bid on you. | _pubcid _pubcid_cst _sharedID _sharedID_cst pbjs-* pbjs_* sharedid
Lotame | ads | Recognises you on different websites. | panoramaId panoramaId_expiry panoramaIdType _cc_id _cc_cc _cc_aud
LiveRamp | ads | Recognises you on different websites. | _lr_env _lr_env_src_ats _lr_retry_request _lr_geo_location rlas3 pxrc
ID5 | ads | Recognises you on different websites. | id5id id5id_* id5 3pi
Piano | stats | Counts what you read, to decide when to ask for a subscription. | _pcid _pctx _pcus __tbc __pat __pvi xbc _pcat pa_privacy pa_vid cX_G cX_P cX_S
Taboola | ads | Recognises you, to choose the articles and adverts under a page. | t_gid t_pt_gid trc_cookie_storage taboola_usg taboola_global:*
Stripe | guard | Helps to recognise fraud with payments. | __stripe_mid __stripe_sid m
Marketo | ads | Links your visits to the emails you get from this website. | _mkto_trk
Klaviyo | ads | Links your visits to the emails you get from this website. | __kla_id __kla_off
Branch | ads | Recognises you in the app and on the website. | _branch_match_id _s
Outbrain | ads | Recognises you, to choose the articles and adverts under a page. | outbrain_cid_fetch obuid
RTB House | ads | Recognises you, to show you products you looked at before. | __rtbh.lid __rtbh.uid __rtbh.aid
Yandex Metrica | stats | Recognises your visits, and can record them. | _ym_uid _ym_d _ym_isad _ym_visorc yandexuid ymex yuidss
Crazy Egg | stats | Recognises your visits, so they can be recorded and played back. | _ce.s _ce.clock_data cebs _ce.irv cebsp_
Contentsquare | stats | Recognises your visits, so they can be recorded and played back. | _cs_id _cs_s _cs_c _cs_mk _cs_mk_* _cs_same_site _cs_cvars
Microsoft | stats | Gives your browser a number, to count your visits to Microsoft's websites. | MSFPC MS0 MC1 AIDC
StackAdapt | ads | Recognises you on different websites. | sa-user-id sa-user-id-v2 sa-user-id-v3 sa-user-id-v4
Yahoo | ads | Recognises you on different websites. | connectId _yjsu_yjad _ly_su A1 A3 A1S GUC
Viafoura | ads | Recognises people who read or write comments. | _vfa _vfb _vfz
Ipsos | stats | Counts the visitors of many websites together. | DotMetrics.*
Insurads | stats | Counts how long adverts are looked at. | ___iat_*
SpeedCurve | works | Tells the website's makers how fast its pages are. | lux_uid
 | settings | Remembers whether you asked not to be tracked. | SecGpc sec_gpc
"""
# When nobody knows the name, it often says enough by itself
_GUESSES = [(re.compile(pattern, re.IGNORECASE), kind) for pattern, kind in (
    (r"consent|cookie[-_ ]?(?:law|policy|banner|choice|pref|accept|notice|bar)|gdpr|popia|privacy", "choice"),
    (r"csrf|xsrf|antiforgery|captcha", "guard"),
    (r"(?:^|[-_.])(?:lang|language|locale|currency|country|region|theme|dark|timezone|tz|store|edition|units?)(?:$|[-_.])|preferred|persisted_lang", "settings"),
    (r"cart|basket|checkout|wishlist", "works"),
    (r"(?:^|[-_.])(?:auth|sso|jwt|login|logged)(?:$|[-_.])|signin|access.?token|refresh.?token|remember", "login"),
    (r"sess|(?:^|[-_.])sid(?:$|[-_.])|nonce|route|affinity|balanc", "works"),
    (r"utm|campaign|gclid|fbclid|(?:^|[-_.])ads?(?:$|[-_.])|retarget", "ads"),
    (r"(?:^|[-_.])(?:visit|visitor|uuid|guid|anon|analytics|track|stat|ab|abtest|experiment|variant|mvt)", "stats"))]
_FROM_COMPANY = {"ads": "ads", "data": "ads", "social": "ads", "replay": "stats", "stats": "stats", "test": "stats", "mail": "ads", "consent": "choice", "guard": "guard",
                 "errors": "works", "pay": "works", "chat": "works", "login": "login", "files": "works", "video": "works", "maps": "works", "reviews": "works", "tags": "stats"}


@dataclass(frozen=True)
class Meaning:
    kind: str
    company: str
    text: str
    sure: bool = True       # False when it was only guessed from the name

    @property
    def follows(self) -> bool:
        return self.kind in FOLLOWS


@cache
def _tables() -> tuple[dict, list, dict, list]:
    own, own_starts = {}, []
    for line in _OWN.strip().splitlines():
        company, kind, text, names = (part.strip() for part in line.split("|"))
        for name in names.split():
            meaning = Meaning(kind, company, text)
            if name.endswith("*"):
                own_starts.append((name[:-1], meaning))
            else:
                own[name] = meaning
    data = json.loads(LIST.read_text(encoding="utf-8"))
    longest = lambda entry: -len(entry[0])
    return own, sorted(own_starts, key=longest), data["names"], sorted(data["starts"].items(), key=longest)


def _within(domain: str, place: str) -> bool:
    return domain == place or domain.endswith("." + place)


def _from_list(entries: list[list], name: str, domain: str) -> Meaning | None:
    """Short names such as uid or ts are used by everyone, so those only count on the website they were described for."""
    best = None
    for company, kind, *places in entries:
        if any(_within(domain, place) for place in places):
            return Meaning(kind, company, "")
        if len(name) >= 5 and (not places or len(name) >= 8) and best is None:
            best = Meaning(kind, company, "")
    return best


# Names that others use for something else: they only mean this on the company's own addresses
_ONLY_AT = {"SID": "google", "NID": "google", "DV": "google", "m": "stripe", "mid": "instagram", "sessionid": "instagram", "sb": "facebook", "xs": "facebook", "fr": "facebook",
            "mc": "quantserve", "UID": "scorecardresearch", "XID": "scorecardresearch", "id5": "id5", "3pi": "id5", "SM": "clarity", "MR": ".", "usersync": "adnxs", "anj": "adnxs",
            "A1": "yahoo", "A3": "yahoo", "A1S": "yahoo", "GUC": "yahoo"}


@lru_cache(maxsize=20_000)
def _beginnings(name: str) -> tuple[Meaning | None, list]:
    """What the lists say about names that begin like this one. Going through them takes long, and many websites use the same names."""
    _, own_starts, _, starts = _tables()
    return (next((meaning for start, meaning in own_starts if name.startswith(start) and len(name) > len(start)), None),
            [(start, entries) for start, entries in starts if len(start) > 2 and name.startswith(start)])


@lru_cache(maxsize=20_000)
def meaning_of(name: str, domain: str) -> Meaning:
    own, _, names, _ = _tables()
    company = company_of(domain)
    found = own.get(name)
    if found and _ONLY_AT.get(name, "") not in domain:
        found = None
    if not found:
        found = _beginnings(name)[0]
    if not found and name in names:
        found = _from_list(names[name], name, domain)
    if not found:
        found = next((hit for start, entries in _beginnings(name)[1] if (hit := _from_list(entries, start + "****", domain))), None)
    if not found and company and company.purpose:
        found = Meaning(_FROM_COMPANY.get(company.purpose, ""), company.name, "")
    if not found:
        found = next((Meaning(kind, "", "", sure=False) for pattern, kind in _GUESSES if pattern.search(name)), Meaning("", "", "", sure=False))
    if found.text:
        return found
    text = KINDS[found.kind][1]
    if found.kind and not found.sure:
        text = "Going by its name, it has to do with signing in." if found.kind == "login" else "Going by its name: " + text[0].lower() + text[1:]
    return Meaning(found.kind, found.company, text, found.sure)
