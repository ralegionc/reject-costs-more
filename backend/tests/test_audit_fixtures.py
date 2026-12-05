"""Known-answer tests: fake banners whose click counts are known in advance."""

import pytest

from rcm.crawler.audit import audit_once

pytestmark = pytest.mark.asyncio


def domains(rows):
    return sorted(r["domain"] for r in rows or [])


async def run(server, page):
    return await audit_once(f"{server}/{page}", offline=True)


async def test_reject_on_first_layer(fixture_server):
    r = await run(fixture_server, "first_layer.html")
    assert r["banner_found"] is True
    assert (r["clicks_reject"], r["reject_first_layer"], r["clicks_accept"]) == (1, True, 1)
    assert domains(r["trackers_before"]) == ["googletagmanager.com"]
    assert domains(r["trackers_after_reject"]) == []


async def test_reject_behind_settings(fixture_server):
    r = await run(fixture_server, "settings_reject.html")
    assert (r["clicks_reject"], r["reject_first_layer"], r["clicks_accept"]) == (2, False, 1)
    assert r["reject_path"] == ["Manage preferences", "Reject all"]


async def test_pre_ticked_toggles_count_as_clicks(fixture_server):
    r = await run(fixture_server, "hidden_reject.html")
    # Paramètres + untick Statistiques + untick Marketing + Enregistrer. The disabled "Nécessaires" is left alone.
    assert r["clicks_reject"] == 4
    assert r["clicks_accept"] == 1


async def test_no_way_to_reject(fixture_server):
    r = await run(fixture_server, "no_reject.html")
    assert r["banner_found"] is True
    assert r["clicks_reject"] is None
    assert r["clicks_accept"] == 1


async def test_shadow_dom_banner(fixture_server):
    r = await run(fixture_server, "shadow.html")
    assert (r["clicks_reject"], r["clicks_accept"]) == (1, 1)


async def test_iframe_banner(fixture_server):
    r = await run(fixture_server, "iframe_banner.html")
    assert (r["clicks_reject"], r["clicks_accept"]) == (1, 1)


async def test_no_banner_but_tracking(fixture_server):
    r = await run(fixture_server, "no_banner.html")
    assert r["banner_found"] is False
    assert domains(r["trackers_before"]) == ["google-analytics.com"]


async def test_tracker_fires_after_reject(fixture_server):
    r = await run(fixture_server, "reject_still_tracks.html")
    assert r["clicks_reject"] == 1
    assert domains(r["trackers_after_reject"]) == ["hotjar.com"]


async def test_settings_link_that_leaves_the_page(fixture_server):
    r = await run(fixture_server, "policy_link.html")
    assert r["clicks_reject"] is None
    assert r["reject_path"] == ["Manage settings"]
    assert r["clicks_accept"] == 1


async def test_popup_in_front_of_banner_is_closed(fixture_server):
    r = await run(fixture_server, "interstitial.html")
    assert r["interstitial"] == "Confirmer"
    assert (r["banner_found"], r["clicks_reject"], r["clicks_accept"]) == (True, 1, 1)


async def test_equal_buttons_are_not_flagged(fixture_server):
    r = await run(fixture_server, "first_layer.html")
    assert r["reject_less_prominent"] is False
    assert r["prominence"]["accept"]["filled"] and r["prominence"]["reject"]["filled"]


async def test_faint_small_reject_link_is_flagged(fixture_server):
    r = await run(fixture_server, "prominence.html")
    assert r["clicks_reject"] == 1
    assert r["reject_less_prominent"] is True
    p = r["prominence"]
    assert p["accept"]["filled"] and not p["reject"]["filled"]
    assert p["reject"]["contrast"] < 3 <= p["accept"]["contrast"]


async def test_tracking_cookie_set_after_reject(fixture_server):
    r = await run(fixture_server, "cookie_after_reject.html")
    assert r["tracking_cookies_after_reject"] == ["_ga (127.0.0.1)"]


async def test_progress_steps_are_reported(fixture_server):
    steps = []
    await audit_once(f"{fixture_server}/first_layer.html", offline=True, on_step=steps.append)
    assert steps[0].startswith("Opening") and steps[-1] == "Done"
    assert any("Reject route: clicked 'Tout refuser'" in s for s in steps)
