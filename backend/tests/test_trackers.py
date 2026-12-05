from rcm.crawler.trackers import is_consent_mode_denied_ping, match_cmp_host, match_tracker, registrable_domain


def test_tracker_suffix_match():
    assert match_tracker("https://www.google-analytics.com/g/collect?v=2") == ("google-analytics.com", "Google")
    assert match_tracker("https://region1.analytics.google.com/g/collect") == ("analytics.google.com", "Google")
    assert match_tracker("https://static.hotjar.com/c/hotjar-1.js") == ("hotjar.com", "Hotjar")


def test_tracker_does_not_overmatch():
    assert match_tracker("https://www.google.com/search?q=x") is None
    assert match_tracker("https://www.facebook.com/somepage") is None
    assert match_tracker("https://notgoogle-analytics.com/x") is None
    assert match_tracker("https://www.facebook.com/tr?id=1&ev=PageView") == ("facebook.com/tr", "Meta")


def test_consent_mode_ping():
    assert is_consent_mode_denied_ping("https://www.google-analytics.com/g/collect?v=2&gcs=G100&tid=G-1")
    assert not is_consent_mode_denied_ping("https://www.google-analytics.com/g/collect?v=2&gcs=G111")


def test_cmp_host():
    assert match_cmp_host("https://cdn.cookielaw.org/scripttemplates/otSDKStub.js") == "OneTrust"
    assert match_cmp_host("https://example.com/app.js") is None


def test_registrable_domain():
    assert registrable_domain("www.lapresse.ca") == "lapresse.ca"
    assert registrable_domain(".lapresse.ca") == "lapresse.ca"
    assert registrable_domain("ville.quebec.qc.ca") == "quebec.qc.ca"
    assert registrable_domain("www.quebec.ca") == "quebec.ca"
