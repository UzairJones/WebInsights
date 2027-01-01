"""Which company is behind an address, and what it usually does on other people's websites.

Written by hand in December 2026, from what these companies say about themselves. Only the better-known ones: a name that is
missing here is shown as it is, and judged by what it does.
"""
from __future__ import annotations

from dataclasses import dataclass
from functools import cache, lru_cache
from urllib.parse import urlsplit

from webinsights.sites import host_of, site_of


@dataclass(frozen=True)
class Purpose:
    label: str
    text: str
    tracks: bool = False        # follows people from one website to the next, or keeps count of what they do


PURPOSES = {
    "ads": Purpose("Advertising", "Shows adverts, or measures whether they work. Follows people across websites to do that.", True),
    "data": Purpose("Profiles", "Links what you do on different websites, and passes profiles on to advertisers.", True),
    "social": Purpose("Social media", "Lets a social network see that you were here, also when you don't click anything.", True),
    "replay": Purpose("Records visits", "Can record how you move, scroll, click and type on a page.", True),
    "stats": Purpose("Visitor statistics", "Counts visitors and what they do. Often with an ID that recognises you next time.", True),
    "test": Purpose("Tests and offers", "Shows different visitors different versions, and remembers what you did.", True),
    "mail": Purpose("Marketing messages", "Links your visit to the emails and messages you get from this website.", True),
    "tags": Purpose("Loads other services", "A box of tools the website can fill with others, such as adverts and statistics."),
    "consent": Purpose("Cookie question", "Asks which cookies you accept, and remembers the answer."),
    "guard": Purpose("Checks for robots and fraud", "Looks closely at your computer to tell people from robots and thieves."),
    "errors": Purpose("Error reports", "Tells the website's makers when something breaks or is slow."),
    "files": Purpose("Files", "Delivers parts of the page, such as pictures and scripts."),
    "fonts": Purpose("Fonts", "Delivers the letters the page is written in."),
    "video": Purpose("Video", "Plays video or sound."),
    "maps": Purpose("Maps", "Shows maps."),
    "pay": Purpose("Payments", "Handles payments."),
    "chat": Purpose("Chat and help", "Lets you talk to the website's helpdesk."),
    "login": Purpose("Sign-in", "Lets you sign in with another account."),
    "reviews": Purpose("Reviews", "Collects and shows reviews."),
}

_LIST = """
ads
 Google: doubleclick.net googlesyndication.com googleadservices.com googletagservices.com 2mdn.net imasdk.googleapis.com admob.com invitemedia.com adservice.google.com www.google.com/pagead www.google.com/ads www.google.com/ccm www.google.com/rmkt www.google.co.za/pagead www.google.co.za/ads
 Microsoft: bat.bing.com bat.bing.net adnxs.com adnxs-simple.com msads.net ads.microsoft.com c.bing.com xandr.com
 Meta: atdmt.com connect.facebook.net www.facebook.com/tr
 LinkedIn: px.ads.linkedin.com snap.licdn.com ads.linkedin.com
 TikTok: analytics.tiktok.com analytics-sg.tiktok.com
 Pinterest: ct.pinterest.com s.pinimg.com/ct
 Snapchat: tr.snapchat.com sc-static.net
 Reddit: alb.reddit.com www.redditstatic.com/ads pixel-config.reddit.com
 Amazon: amazon-adsystem.com serving-sys.com
 X: ads-twitter.com analytics.twitter.com
 Yahoo: ads.yahoo.com analytics.yahoo.com adtechus.com advertising.com yieldmanager.com yimg.jp
 Criteo: criteo.com criteo.net hlserve.com
 BidSwitch: bidswitch.net
 The Trade Desk: adsrvr.org
 RTB House: creativecdn.com rtbhouse.com
 Index Exchange: casalemedia.com indexww.com
 PubMatic: pubmatic.com
 Magnite: rubiconproject.com tremorhub.com springserve.com spotxchange.com spotx.tv telaria.com
 OpenX: openx.net openxcdn.net servedbyopenx.com
 Outbrain: outbrain.com outbrainimg.com zemanta.com teads.tv ligatus.com
 Taboola: taboola.com taboolasyndication.com connexity.net
 TripleLift: 3lift.com
 Improve Digital: 360yield.com
 Adform: adform.net adformdsp.net seadform.net
 Ozone: the-ozone-project.com
 GumGum: gumgum.com
 Kargo: kargo.com
 LoopMe: loopme.me loopme.com
 Basis: sitescout.com
 Equativ: smartadserver.com sascdn.com
 Sharethrough: sharethrough.com
 StackAdapt: stackadapt.com
 Nexxen: 1rx.io unrulymedia.com turn.com amobee.com
 AdTheorent: adentifi.com
 Samsung Ads: adgrx.com
 Virtual Minds: adition.com yieldlab.net
 AdKernel: adkernel.com
 Adman Media: admanmedia.com
 Beeswax: bidr.io
 BidTheatre: bidtheatre.com
 Blis: blismedia.com
 PulsePoint: contextweb.com
 Crimtan: ctnsnet.com
 Delta Projects: de17a.com
 DeepIntent: deepintent.com
 Epsilon: dotomi.com fastclick.net mediaplex.com emjcd.com dpbolvw.net mczbf.com anrdoezrs.net
 Eskimi: eskimi.com
 Gamma: gammaplatform.com
 Viant: ipredictive.com
 iPROM: iprom.net
 Sovrn: lijit.com viglink.com
 MediaMath: mathtag.com
 Media.net: media.net
 MediaGo: mediago.io
 MGID: mgid.com
 WPP: mookie1.com
 N.Rich: nrich.ai
 Zeta: rfihub.com rfihub.net
 Rich Audience: richaudience.com
 Seedtag: seedtag.com
 Simpli.fi: simpli.fi
 Verve: smaato.net verve.com
 VDX.tv: tribalfusion.com exponential.com
 Yieldmo: yieldmo.com
 AdaptMX: a-mo.net a-mx.com amxrtb.com
 Admixer: admixer.net
 Adnami: adnami.io
 NextRoll: adroll.com
 Integral Ad Science: adsafeprotected.com
 DoubleVerify: doubleverify.com dv.tech
 Oracle: moatads.com moatpixel.com
 The Media Trust: webcontentassessor.com
 Stroeer: adscale.de
 Aniview: aniview.com
 Between: betweendigital.com
 Bidtellect: bttrack.com
 Cadent: cadent.com emxdgt.com
 Connatix: connatix.com
 Platform161: creative-serving.com
 IQM: iqm.com
 MobileFuse: mobilefuse.com
 Adyoulike: omnitagjs.com
 OneTag: onetag-sys.com
 Nativo: postrelease.com ntv.io
 Ogury: presage.io
 Rise: yellowblue.io
 illumin: acuityplatform.com
 Adagio: 4dex.io
 Beachfront: bfmio.com
 Blockthrough: btloader.com
 Vidazoo: cootlogix.com
 e-planning: e-planning.net
 FreeWheel: fwmrm.net stickyadstv.com
 InMobi: inmobi.com
 Kueez: kueezrtb.com
 Primis: primis.tech sekindo.com
 Nobid: servenobid.com
 smartclip: smartclip.net
 Sonobi: sonobi.com
 Amadeus: travelaudience.com
 Undertone: undertone.com
 VDO.AI: vdo.ai
 Weborama: weborama.fr weborama.com
 Minute Media: minutemedia-prebid.com
 Opera: adx.opera.com s-odx.oleads.com
 Awin: awin1.com dwin1.com zenaps.com
 ShareASale: shareasale.com
 Impact: impactradius-event.com ojrq.net impactcdn.com sjv.io pxf.io
 Rakuten: linksynergy.com mfadsrvr.com rmtag.com
 Skimlinks: skimresources.com
 Tradedoubler: tradedoubler.com
 Partnerize: prf.hn
 Stay22: stay22.com
 AppsFlyer: appsflyer.com appsflyersdk.com onelink.me
 Adjust: adjust.com
 Branch: branch.io app.link
 Popads: popads.net popcash.net
 PropellerAds: propellerads.com onclickalgo.com
 Adsterra: adsterra.com highperformanceformat.com
 ExoClick: exoclick.com exosrv.com exdynsrv.com
 Yandex: an.yandex.ru yandexadexchange.net
 Wirtualna Polska: wp.pl
data
 LiveRamp: rlcdn.com pippio.com
 Adobe: demdex.net everesttech.net
 Lotame: crwdcntrl.net
 ID5: id5-sync.com eu-1-id5-sync.com id5-tech.io
 Tapad: tapad.com
 Oracle: bluekai.com bkrtx.com addthis.com
 Nielsen: exelator.com
 Eyeota: eyeota.net
 TransUnion: agkn.com
 LiveIntent: liadm.com liveintent.com
 33Across: 33across.com
 Bombora: ml314.com
 Zeotap: zeotap.com
 Semasio: semasio.net
 OnAudience: onaudience.com
 Permutive: permutive.com permutive.app prmutv.co
 Demandbase: company-target.com demandbase.com
 6sense: 6sc.co 6sense.com
 ZoomInfo: zoominfo.com ws.zoominfo.com
 Mediarithmics: mediarithmics.com
 Optable: optable.co
 Salesforce: krxd.net
 mParticle: mparticle.com
 Twilio Segment: segment.com segment.io
 Hightouch: hightouch-events.com
 BlueConic: blueconic.net
 Acxiom: acxiom.com acxiomapac.com
 Narrative: narrative.io
social
 Meta: facebook.com facebook.net fbcdn.net fbsbx.com instagram.com cdninstagram.com threads.net whatsapp.com whatsapp.net
 X: twitter.com x.com t.co twimg.com
 LinkedIn: linkedin.com licdn.com adsymptotic.com
 TikTok: tiktok.com tiktokcdn.com tiktokv.com tiktokw.us ttwstatic.com byteoversea.com
 Pinterest: pinterest.com pinimg.com
 Snapchat: snapchat.com
 Reddit: reddit.com redditstatic.com redditmedia.com redd.it
 VK: vk.com userapi.com
 Disqus: disqus.com disquscdn.com
 ShareThis: sharethis.com
 AddToAny: addtoany.com
 Viafoura: viafoura.co viafoura.net viafoura.io
replay
 Microsoft Clarity: clarity.ms
 Hotjar: hotjar.com hotjar.io
 Contentsquare: contentsquare.net contentsquare.com clicktale.net
 FullStory: fullstory.com
 LogRocket: logrocket.com logrocket.io lr-in.com lr-ingest.io lr-ingest.com
 Mouseflow: mouseflow.com
 Smartlook: smartlook.com smartlook.cloud
 Crazy Egg: crazyegg.com
 Lucky Orange: luckyorange.com luckyorange.net
 Inspectlet: inspectlet.com
 Quantum Metric: quantummetric.com
 Glassbox: glassboxdigital.io
 Yandex Metrica: mc.yandex.ru mc.yandex.com
stats
 Google Analytics: google-analytics.com analytics.google.com app-measurement.com stats.g.doubleclick.net www.google.com/measurement
 Quantcast: quantserve.com quantcount.com
 Comscore: scorecardresearch.com zqtk.net
 Nielsen: imrworldwide.com
 Chartbeat: chartbeat.com chartbeat.net
 Parse.ly: parsely.com parse.ly
 Piano: piano.io tinypass.com cxense.com npttech.com xiti.com ati-host.net aticdn.net
 Adobe: omtrdc.net 2o7.net sc.omtrdc.net
 Amplitude: amplitude.com
 Mixpanel: mixpanel.com mxpnl.com
 Heap: heap.io heapanalytics.com
 Matomo: matomo.cloud innocraft.cloud
 Plausible: plausible.io
 StatCounter: statcounter.com
 Histats: histats.com
 Baidu: hm.baidu.com
 Gemius: gemius.pl
 Effective Measure: effectivemeasure.net
 Ipsos: dotmetrics.net
 AudienceProject: userreport.com
 Snowplow: snowplowanalytics.com
 Cloudflare: cloudflareinsights.com
 WordPress: stats.wp.com pixel.wp.com
 Pendo: pendo.io
 PostHog: posthog.com i.posthog.com
 Sophi: sophi.io
 Fathom: usefathom.com
 Clicky: getclicky.com
 Webtrekk: webtrekk.net wt-eu02.net
 Insurads: insurads.com
test
 Optimizely: optimizely.com
 VWO: visualwebsiteoptimizer.com vwo.com
 AB Tasty: abtasty.com
 Dynamic Yield: dynamicyield.com
 Kameleoon: kameleoon.com kameleoon.eu kameleoon.io
 LaunchDarkly: launchdarkly.com
 Monetate: monetate.net
 Adobe: tt.omtrdc.net
 Wunderkind: bounceexchange.com bouncex.net wknd.ai cdnwidget.com
 Qubit: qubit.com
 Klevu: klevu.com ksearchnet.com
mail
 HubSpot: hubspot.com hs-scripts.com hs-analytics.net hsforms.com hsforms.net hs-banner.com hubapi.com hscollectedforms.net hsadspixel.net usemessages.com
 Klaviyo: klaviyo.com
 Mailchimp: chimpstatic.com list-manage.com mailchimp.com
 Braze: braze.com braze.eu appboycdn.com
 OneSignal: onesignal.com
 Insider: useinsider.com
 SAP Emarsys: scarabresearch.com emarsys.net
 Bloomreach: exponea.com bloomreach.com brcdn.com
 Sailthru: sail-horizon.com sail-personalize.com sail-track.com sailthru.com sailthru.cloud
 Adobe Marketo: marketo.net marketo.com mktoresp.com
 Salesforce: pardot.com exacttarget.com evgnet.com igodigital.com
 Attentive: attn.tv attentivemobile.com
 MoEngage: moengage.com
 CleverTap: clevertap.com wzrkt.com
 Airship: urbanairship.com aswpsdkus.com
 Everlytic: everlytic.net everlytic.com
 ActiveCampaign: activehosted.com trackcmp.net
tags
 Google Tag Manager: googletagmanager.com
 Tealium: tiqcdn.com tealiumiq.com
 Adobe: adobedtm.com
 Ensighten: ensighten.com
consent
 OneTrust: onetrust.com cookielaw.org onetrust.io cookiepro.com
 Cookiebot: cookiebot.com cookiebot.eu
 TrustArc: trustarc.com truste.com
 Sourcepoint: privacy-mgmt.com sp-prod.net
 Usercentrics: usercentrics.eu usercentrics.com
 Didomi: didomi.io privacy-center.org
 consentmanager: consentmanager.net
 iubenda: iubenda.com
 Osano: osano.com
 CookieYes: cookieyes.com cdn-cookieyes.com
 Termly: termly.io
 Google: fundingchoicesmessages.google.com
 Ketch: ketchcdn.com ketchjs.com
 InMobi: cmp.inmobi.com
guard
 Google: adtrafficquality.google
 Google reCAPTCHA: www.google.com/recaptcha www.recaptcha.net recaptcha.net www.gstatic.com/recaptcha
 Cloudflare: challenges.cloudflare.com
 hCaptcha: hcaptcha.com
 Arkose Labs: arkoselabs.com funcaptcha.com
 DataDome: datadome.co captcha-delivery.com
 HUMAN: perimeterx.net px-cdn.net px-cloud.net px-client.net clean.gg human-security.com
 Amazon: awswaf.com
 Radware: perfdrive.com
 LexisNexis ThreatMetrix: online-metrix.net
 Sift: sift.com siftscience.com
 Forter: forter.com
 Riskified: riskified.com
 Signifyd: signifyd.com
 Fingerprint: fpjs.io fingerprint.com fptls.com fpcdn.io
 TransUnion: iesnare.com iovation.com
 SEON: seon.io deviceinf.com
 Kasada: kasada.io
 Imperva: incapsula.com imperva.com
 Confiant: confiant-integrations.net
 GeeTest: geetest.com
errors
 Sentry: sentry.io sentry-cdn.com
 New Relic: newrelic.com nr-data.net
 Datadog: datadoghq.com datadoghq-browser-agent.com datadoghq.eu browser-intake-datadoghq.com browser-intake-datadoghq.eu
 Bugsnag: bugsnag.com
 Rollbar: rollbar.com
 Dynatrace: dynatrace.com ruxit.com
 Akamai: go-mpulse.net akstat.io
 SpeedCurve: speedcurve.com
 IBM Instana: instana.io
 TrackJS: trackjs.com
 Raygun: raygun.io
 Microsoft: applicationinsights.azure.com visualstudio.com
files
 Google: gstatic.com googleusercontent.com ggpht.com ajax.googleapis.com storage.googleapis.com www.googleapis.com apis.google.com appspot.com gvt1.com gvt2.com
 Cloudflare: cloudflare.com cdnjs.cloudflare.com cloudflarestorage.com
 jsDelivr: jsdelivr.net
 unpkg: unpkg.com
 Amazon: cloudfront.net amazonaws.com media-amazon.com ssl-images-amazon.com awsstatic.com
 Microsoft: azureedge.net azurefd.net windows.net aspnetcdn.com msecnd.net akamaized.net.microsoft.com azure.com
 Akamai: akamaized.net akamaihd.net akamai.net edgesuite.net edgekey.net
 Fastly: fastly.net fastlylb.net
 Bunny: b-cdn.net bunnycdn.com
 Bootstrap: bootstrapcdn.com getbootstrap.com
 jQuery: jquery.com
 imgix: imgix.net
 Cloudinary: cloudinary.com
 Contentful: ctfassets.net
 Shopify: shopify.com cdn.shopify.com shopifycdn.com shopifysvc.com shopifycloud.com
 WordPress: wp.com w.org wordpress.com gravatar.com
 GitHub: githubusercontent.com github.io githubassets.com
 Google: blogspot.com
 Wikimedia: wikimedia.org wikipedia.org
 Squarespace: squarespace.com squarespace-cdn.com sqspcdn.com
 Wix: wix.com wixstatic.com parastorage.com
 Vercel: vercel.app vercel-insights.com vercel-scripts.com
 Netlify: netlify.app
 KeyCDN: kxcdn.com
 AMP: ampproject.org
 Apple: cdn-apple.com
 Gumlet: gumlet.io
fonts
 Google: fonts.googleapis.com fonts.gstatic.com
 Adobe: typekit.net typekit.com
 Font Awesome: fontawesome.com
 Monotype: fonts.net fast.fonts.net
video
 YouTube: youtube.com youtube-nocookie.com ytimg.com googlevideo.com youtu.be
 Vimeo: vimeo.com vimeocdn.com
 JW Player: jwpcdn.com jwplayer.com jwpltx.com jwpsrv.com
 Brightcove: brightcove.net brightcove.com brightcovecdn.com boltdns.net zencdn.net
 Dailymotion: dailymotion.com dmcdn.net dmxleo.com
 Wistia: wistia.com wistia.net
 Spotify: spotify.com scdn.co spotifycdn.com
 SoundCloud: soundcloud.com sndcdn.com
 Twitch: twitch.tv ttvnw.net
 Viously: viously.com
maps
 Google: maps.googleapis.com maps.gstatic.com maps.google.com www.google.com/maps
 Mapbox: mapbox.com
 OpenStreetMap: openstreetmap.org
 HERE: here.com hereapi.com
 Leaflet: leafletjs.com
pay
 Stripe: stripe.com stripe.network
 PayPal: paypal.com paypalobjects.com braintreegateway.com braintree-api.com
 PayFast: payfast.co.za payfast.io
 Yoco: yoco.com yocoapp.com
 Peach Payments: peachpayments.com
 Paystack: paystack.co paystack.com
 Payflex: payflex.co.za
 PayJustNow: payjustnow.com
 Ozow: ozow.com
 Klarna: klarna.com klarnacdn.net klarnaservices.com
 Adyen: adyen.com
 Google Pay: pay.google.com
 Apple Pay: applepay.cdn-apple.com
 Checkout.com: checkout.com
 Affirm: affirm.com
chat
 Intercom: intercom.io intercomcdn.com
 Zendesk: zendesk.com zdassets.com zopim.com
 Tawk.to: tawk.to
 LiveChat: livechatinc.com livechat.com
 Crisp: crisp.chat
 Tidio: tidio.co tidiochat.com
 Drift: drift.com driftt.com
 Freshworks: freshchat.com freshdesk.com freshworks.com
 LivePerson: liveperson.net lpsnmedia.net
 Olark: olark.com
 Genesys: genesys.cloud mypurecloud.com pure.cloud mypurecloud.de
login
 Google: accounts.google.com
 Microsoft: login.microsoftonline.com login.live.com msauth.net
 Apple: appleid.cdn-apple.com appleid.apple.com
 Auth0: auth0.com
 Okta: okta.com oktacdn.com
reviews
 Trustpilot: trustpilot.com
 Bazaarvoice: bazaarvoice.com
 Yotpo: yotpo.com
 Feefo: feefo.com
 Hellopeter: hellopeter.com
"""

# What people visit themselves, so a company isn't counted as a stranger on its own websites
_OWN = {
    "Google": "google.com google.co.za google.co.uk gmail.com blogger.com withgoogle.com google.dev android.com",
    "Microsoft": "microsoft.com live.com office.com bing.com msn.com outlook.com sharepoint.com office365.com skype.com windows.com github.com",
    "Amazon": "amazon.com amazon.co.za amazon.co.uk amazon.de aws.amazon.com imdb.com primevideo.com audible.com a2z.com",
    "Yahoo": "yahoo.com yahoo.co.jp aol.com yimg.com", "Apple": "apple.com icloud.com", "Wikimedia": "wikidata.org wiktionary.org mediawiki.org",
    "BBC": "bbc.com bbc.co.uk bbci.co.uk", "Warner Bros. Discovery": "cnn.com cnn.io turner.com wmcdp.io warnermediacdn.com ugdturner.com ngtv.io hbo.com",
    "Disney": "espn.com espncdn.com espn.net go.com disney.com bamgrid.com disneyplus.com", "Media24": "news24.com 24.com netwerk24.com media24.com",
    "Naspers": "takealot.com takealot.io superbalist.com superbalistcdn.co.za mrd.com", "OLX": "property24.com prop24.com olx.com olx-st.com olxcdn.com autotrader.co.za",
    "Daily Mail": "dailymail.co.uk dailymail.com mailonline.co.uk anm.co.uk dmgmediaprivacy.co.uk mailplus.co.uk", "The Guardian": "theguardian.com guim.co.uk guardianapis.com",
    "Booking.com": "booking.com bstatic.com", "eBay": "ebay.com ebaystatic.com ebayimg.com ebayadservices.com", "Stack Overflow": "stackoverflow.com stackexchange.com sstatic.net",
    "Reddit": "reddit.com", "The Weather Company": "weather.com w-x.co wunderground.com", "Netflix": "netflix.com nflxext.com nflximg.net nflxvideo.net nflxso.net",
    "OpenAI": "openai.com chatgpt.com oaistatic.com oaiusercontent.com", "Anthropic": "anthropic.com claude.ai claude.com",
}
# Different names on the list that are one company
_PARENT = {"Google Analytics": "Google", "Google Tag Manager": "Google", "Google reCAPTCHA": "Google", "Google Pay": "Google", "YouTube": "Google", "Microsoft Clarity": "Microsoft",
           "LinkedIn": "Microsoft", "GitHub": "Microsoft", "Apple Pay": "Apple", "Yandex Metrica": "Yandex", "Adobe Marketo": "Adobe", "Twitch": "Amazon"}


@dataclass(frozen=True)
class Company:
    name: str
    purpose: str        # a key of PURPOSES, or "" for one that people mostly visit themselves

    @property
    def owner(self) -> str:
        return _PARENT.get(self.name, self.name)

    @property
    def tracks(self) -> bool:
        return self.purpose in PURPOSES and PURPOSES[self.purpose].tracks


@cache
def _table() -> dict[str, Company]:
    found, purpose = {}, ""
    for owner, places in _OWN.items():
        found.update({place: Company(owner, "") for place in places.split()})
    for line in _LIST.strip().splitlines():
        if line.startswith(" "):
            name, places = line.strip().split(": ", 1)
            found.update({place: Company(name, purpose) for place in places.split()})
        else:
            purpose = line.strip()
    return found


@lru_cache(maxsize=20_000)
def company_of(place: str) -> Company | None:
    """The best match for a host, or for a host with the first part of a path: www.google.com/recaptcha."""
    table = _table()
    if place in table:
        return table[place]
    host = place.split("/")[0]
    parts = host.split(".")
    for start in range(len(parts) - 1):
        found = table.get(".".join(parts[start:]))
        if found:
            return found
    return None


def place_of(address: str) -> str:
    """Where something comes from, as exact as the list above needs it: www.google.com/recaptcha, fonts.googleapis.com, or else the website."""
    host = host_of(address)
    if not host:
        return ""
    table, site, parts = _table(), site_of(host), host.split(".")
    exact = "/".join([host, *urlsplit(address.removeprefix("blob:")).path.split("/")[1:2]])
    if exact in table:
        return exact
    found = next((name for start in range(len(parts) - 1) if (name := ".".join(parts[start:])) in table), "")
    return found if len(found) > len(site) else site


def purpose_of(places: list[str]) -> Company | None:
    """One company can do several things. The one that matters most for the visitor counts."""
    order = list(PURPOSES)
    found = [company for company in map(company_of, places) if company]
    return min(found, key=lambda c: order.index(c.purpose) if c.purpose else len(order), default=None)


def owner_of(site: str) -> Company | None:
    """The company that a website belongs to. Everyone can have a website under github.io, so those don't belong to GitHub."""
    company = company_of(site)
    return None if company and company.purpose and company_of(site_of(site).partition(".")[2]) else company


def same_owner(site: str, other: str) -> bool:
    """bbci.co.uk belongs to bbc.com, and ebaystatic.com to ebay.com. A longer version of the same name counts too."""
    one, two, other = owner_of(site), company_of(other), other.split("/")[0]
    if site_of(site) == site_of(other) or (one and two and one.owner == two.owner):
        return True
    if two and two.purpose:
        return False
    mine, theirs = site_of(site).split(".")[0], site_of(other).split(".")[0]
    return theirs == mine or (len(mine) >= 4 and theirs.startswith(mine)) or (len(theirs) >= 4 and mine.startswith(theirs))
