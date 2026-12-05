"""Load the real extension in Chromium and check the popup renders an API answer."""

import json
from pathlib import Path

import pytest
from playwright.async_api import async_playwright

EXTENSION = Path(__file__).resolve().parents[2] / "extension"

pytestmark = pytest.mark.asyncio

FOUND = {
    "found": True,
    "page_url": "http://localhost:5173/sites/7",
    "site": {"id": 7, "url": "https://www.stm.info/", "name": "STM", "category": None, "tracked": True,
             "pending": None,
             "latest": {"banner_found": True, "clicks_accept": 1, "clicks_reject": 3, "reject_less_prominent": True,
                        "finished_at": "2026-12-06T08:00:00Z",
                        "trackers_before": [{"domain": "doubleclick.net", "company": "Google", "requests": 3,
                                             "denied_pings": 0}]}},
}


async def popup_text(tmp_path, host, payload):
    async with async_playwright() as p:
        ctx = await p.chromium.launch_persistent_context(
            str(tmp_path / "profile"), channel="chromium", headless=True,
            args=[f"--disable-extensions-except={EXTENSION}", f"--load-extension={EXTENSION}"])
        try:
            worker = ctx.service_workers[0] if ctx.service_workers else await ctx.wait_for_event("serviceworker")
            ext_id = worker.url.split("/")[2]
            await ctx.route("**/api/lookup*", lambda route: route.fulfill(
                status=200, content_type="application/json", body=json.dumps(payload)))
            page = await ctx.new_page()
            await page.goto(f"chrome-extension://{ext_id}/popup.html?host={host}")
            # A locator wait, not wait_for_function: the extension's CSP forbids evaluating strings
            await page.get_by_text("Looking this site up").wait_for(state="hidden")
            return await page.inner_text("body")
        finally:
            await ctx.close()


async def test_popup_shows_clicks(tmp_path):
    text = await popup_text(tmp_path, "stm.info", FOUND)
    assert "clicks to reject" in text and "3" in text
    assert "weaker than the accept button" in text
    assert "1 tracker domain before any click" in text


async def test_popup_offers_a_check_when_unknown(tmp_path):
    text = await popup_text(tmp_path, "unknown.example", {"found": False})
    assert "Not audited yet" in text and "Check this site" in text
