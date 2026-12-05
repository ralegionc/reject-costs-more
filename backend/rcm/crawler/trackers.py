"""Known third-party trackers and consent-management platforms (CMPs), matched by request host.

The tracker list is deliberately small and hand-picked: the big analytics, ad and session-replay
companies. A site counts as "tracking before consent" only on these, so a miss means the list is
incomplete, never that a harmless request got flagged.
"""

from urllib.parse import urlsplit

TRACKERS: dict[str, str] = {
    # Google
    "google-analytics.com": "Google", "analytics.google.com": "Google", "googletagmanager.com": "Google",
    "doubleclick.net": "Google", "googleadservices.com": "Google", "googlesyndication.com": "Google",
    "adservice.google.com": "Google",
    # Meta
    "connect.facebook.net": "Meta",
    # Microsoft
    "bat.bing.com": "Microsoft", "clarity.ms": "Microsoft",
    # Social ad pixels
    "analytics.tiktok.com": "TikTok", "px.ads.linkedin.com": "LinkedIn", "snap.licdn.com": "LinkedIn",
    "ads-twitter.com": "X", "analytics.twitter.com": "X", "ct.pinterest.com": "Pinterest",
    "sc-static.net": "Snap", "tr.snapchat.com": "Snap", "alb.reddit.com": "Reddit",
    # Ad tech
    "criteo.com": "Criteo", "criteo.net": "Criteo", "taboola.com": "Taboola", "outbrain.com": "Outbrain",
    "adnxs.com": "Xandr", "rubiconproject.com": "Magnite", "pubmatic.com": "PubMatic",
    "casalemedia.com": "Index Exchange", "amazon-adsystem.com": "Amazon", "adsrvr.org": "The Trade Desk",
    "smartadserver.com": "Equativ", "teads.tv": "Teads", "openx.net": "OpenX", "mathtag.com": "MediaMath",
    "bidswitch.net": "BidSwitch", "media.net": "Media.net", "krxd.net": "Salesforce",
    "bluekai.com": "Oracle", "agkn.com": "Neustar",
    # Audience measurement and analytics
    "scorecardresearch.com": "Comscore", "quantserve.com": "Quantcast", "quantcount.com": "Quantcast",
    "chartbeat.com": "Chartbeat", "chartbeat.net": "Chartbeat", "mixpanel.com": "Mixpanel",
    "amplitude.com": "Amplitude", "heapanalytics.com": "Heap", "segment.io": "Segment",
    "cdn.segment.com": "Segment", "mc.yandex.ru": "Yandex", "cloudflareinsights.com": "Cloudflare",
    # Adobe
    "demdex.net": "Adobe", "omtrdc.net": "Adobe", "everesttech.net": "Adobe", "assets.adobedtm.com": "Adobe",
    # Session replay and heatmaps
    "hotjar.com": "Hotjar", "hotjar.io": "Hotjar", "fullstory.com": "FullStory", "mouseflow.com": "Mouseflow",
    "crazyegg.com": "Crazy Egg",
    # Marketing automation
    "hs-analytics.net": "HubSpot", "track.hubspot.com": "HubSpot", "tags.tiqcdn.com": "Tealium",
}

# Meta's pixel also reports to facebook.com/tr; only that path counts, not every facebook.com request.
PATH_TRACKERS: list[tuple[str, str, str]] = [("facebook.com", "/tr", "Meta")]

CMP_HOSTS: dict[str, str] = {
    "cookielaw.org": "OneTrust", "onetrust.com": "OneTrust", "cookiebot.com": "Cookiebot",
    "privacy-center.org": "Didomi", "cdn-cookieyes.com": "CookieYes", "usercentrics.eu": "Usercentrics",
    "consensu.org": "Quantcast/InMobi", "cmp.inmobi.com": "Quantcast/InMobi", "trustarc.com": "TrustArc",
    "osano.com": "Osano", "axept.io": "Axeptio", "iubenda.com": "iubenda", "termly.io": "Termly",
    "sourcepoint.com": "Sourcepoint", "sp-prod.net": "Sourcepoint", "ketchcdn.com": "Ketch",
    "securiti.ai": "Securiti", "cookie-script.com": "CookieScript", "consentmanager.net": "consentmanager",
    "cookiefirst.com": "CookieFirst", "cookiehub.eu": "CookieHub", "civiccomputing.com": "Civic",
}

CMP_SELECTORS: dict[str, str] = {
    "#onetrust-banner-sdk, #onetrust-consent-sdk": "OneTrust",
    "#CybotCookiebotDialog": "Cookiebot",
    "#didomi-host": "Didomi",
    ".cky-consent-container": "CookieYes",
    "#usercentrics-root, #usercentrics-cmp-ui": "Usercentrics",
    ".qc-cmp2-container": "Quantcast/InMobi",
    "#truste-consent-track, #consent_blackbar": "TrustArc",
    ".osano-cm-window": "Osano",
    "#cmplz-cookiebanner-container, .cmplz-cookiebanner": "Complianz",
    "#axeptio_overlay": "Axeptio",
    "#iubenda-cs-banner": "iubenda",
    "#BorlabsCookieBox": "Borlabs",
    "#cookiescript_injected": "CookieScript",
    "#ccc": "Civic",
}

# Two-label public suffixes common for the sites we audit; enough for registrable-domain grouping.
_MULTI_SUFFIXES = {"qc.ca", "on.ca", "bc.ca", "ab.ca", "gc.ca", "gouv.qc.ca", "co.uk", "com.au"}


def host_of(url: str) -> str:
    return (urlsplit(url).hostname or "").lower()


def _suffix_match(host: str, table: dict[str, str]) -> tuple[str, str] | None:
    parts = host.split(".")
    for i in range(len(parts)):
        candidate = ".".join(parts[i:])
        if candidate in table:
            return candidate, table[candidate]
    return None


def match_tracker(url: str) -> tuple[str, str] | None:
    """Return (domain, company) if the URL goes to a known tracker."""
    host = host_of(url)
    hit = _suffix_match(host, TRACKERS)
    if hit:
        return hit
    path = urlsplit(url).path
    for domain, prefix, company in PATH_TRACKERS:
        if (host == domain or host.endswith("." + domain)) and path.startswith(prefix):
            return domain + prefix, company
    return None


def match_cmp_host(url: str) -> str | None:
    hit = _suffix_match(host_of(url), CMP_HOSTS)
    return hit[1] if hit else None


def is_consent_mode_denied_ping(url: str) -> bool:
    """Google Consent Mode sends cookieless pings marked gcs=G100 when both ad and analytics storage are denied."""
    return "gcs=G100" in url


def registrable_domain(host: str) -> str:
    host = host.lower().lstrip(".")
    parts = host.split(".")
    for n in (3, 2):
        if len(parts) > n and ".".join(parts[-n:]) in _MULTI_SUFFIXES:
            return ".".join(parts[-(n + 1):])
    return ".".join(parts[-2:])
