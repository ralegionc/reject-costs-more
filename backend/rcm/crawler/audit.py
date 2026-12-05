"""Audit one site's cookie banner with a real (headless) Chromium.

Two fresh browser contexts per site, so neither visit inherits the other's cookies:

1. Reject pass: load the page, record every tracker request and cookie set before any click,
   screenshot the banner, then take the shortest route to "no" and record what still fires after.
2. Accept pass: load the page again and take the shortest route to "yes".

"Clicks" counts every click needed, including unticking pre-ticked toggles in a settings panel.
"""

from __future__ import annotations

import asyncio
import itertools
import logging
import re
import sys
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from urllib.parse import urlsplit

from playwright.async_api import Browser, BrowserContext, Frame, Page

from .patterns import classify, normalise
from .trackers import (
    CMP_SELECTORS,
    host_of,
    is_consent_mode_denied_ping,
    match_cmp_host,
    match_tracker,
    registrable_domain,
)

log = logging.getLogger(__name__)

VIEWPORT = {"width": 1366, "height": 900}
LOCALE = "fr-CA"
TIMEZONE = "America/Toronto"
NAV_TIMEOUT_MS = 45_000
SETTLE_MS = 3_000
AFTER_CLICK_MS = 1_500
AFTER_REJECT_MS = 5_000
MAX_TOGGLE_CLICKS = 25

_scan_ids = itertools.count(1)

# Runs inside every frame. Finds visible clickable elements (open shadow roots included) whose
# nearby container talks about cookies, tags each with a data attribute so Playwright can click
# it, and returns the labels. Elements outside the viewport are skipped, so a "Cookie settings"
# link in the footer of a long page does not count as a banner.
_SCAN_JS = r"""
([scanId, wantToggles]) => {
  const KW = /cookie|t[eé]moin|traceur|tracker|consent/i;
  const CLICKABLE = 'button, [role="button"], a, input[type="button"], input[type="submit"], [onclick]';
  const TOGGLE = 'input[type="checkbox"], [role="switch"], [role="checkbox"]';
  const visible = (el) => {
    const r = el.getBoundingClientRect();
    if (r.width < 2 || r.height < 2) return false;
    if (r.bottom <= 0 || r.right <= 0 || r.top >= innerHeight || r.left >= innerWidth) return false;
    const s = getComputedStyle(el);
    return s.visibility !== 'hidden' && s.display !== 'none' && parseFloat(s.opacity || '1') > 0.05;
  };
  const parentOf = (n) => n.parentElement || (n.getRootNode && n.getRootNode() !== n && n.getRootNode().host) || null;
  const inCookieContext = (el) => {
    let n = el;
    for (let i = 0; i < 12 && n; i++) {
      n = parentOf(n);
      if (!n || !n.innerText) continue;
      if (n.innerText.length > 6000) return false;
      if (KW.test(n.innerText)) return true;
    }
    return false;
  };
  const labelOf = (el) => {
    let t = (el.innerText || el.value || el.getAttribute('aria-label') || el.getAttribute('title') || '').trim();
    if (!t && el.id) {
      const lab = el.getRootNode().querySelector && el.getRootNode().querySelector(`label[for="${CSS.escape(el.id)}"]`);
      if (lab) t = lab.innerText.trim();
    }
    return t.replace(/\s+/g, ' ').slice(0, 120);
  };
  const out = [];
  let i = 0;
  const walk = (root) => {
    root.querySelectorAll(wantToggles ? TOGGLE : CLICKABLE).forEach((el) => {
      // Skip a clickable nested inside another clickable; the outer one is the real control.
      if (!wantToggles && el.parentElement && el.parentElement.closest(CLICKABLE)) return;
      let target = el;
      // Many toggles hide the real checkbox and show a styled slider; judge visibility on the label.
      if (wantToggles && !visible(el) && el.closest('label')) target = el.closest('label');
      if (!visible(target) || !inCookieContext(el)) return;
      const id = `${scanId}-${i++}`;
      el.setAttribute('data-rcm-id', id);
      out.push({
        id,
        label: labelOf(wantToggles ? (el.closest('label') || el) : el),
        checked: wantToggles ? (el.checked === true || el.getAttribute('aria-checked') === 'true') : null,
        disabled: wantToggles ? (el.disabled === true || el.getAttribute('aria-disabled') === 'true') : null,
      });
    });
    root.querySelectorAll('*').forEach((el) => { if (el.shadowRoot) walk(el.shadowRoot); });
  };
  walk(document);
  return out;
}
"""


@dataclass
class Control:
    frame: Frame
    id: str
    label: str
    kind: str | None = None
    checked: bool | None = None
    disabled: bool | None = None


@dataclass
class RequestLog:
    urls: list[str] = field(default_factory=list)

    def on_request(self, request) -> None:
        self.urls.append(request.url)

    def mark(self) -> int:
        return len(self.urls)

    def trackers(self, start: int = 0, end: int | None = None) -> list[dict]:
        found: dict[str, dict] = {}
        for url in self.urls[start:end]:
            hit = match_tracker(url)
            if not hit:
                continue
            domain, company = hit
            row = found.setdefault(domain, {"domain": domain, "company": company, "requests": 0, "denied_pings": 0})
            row["requests"] += 1
            if is_consent_mode_denied_ping(url):
                row["denied_pings"] += 1
        return sorted(found.values(), key=lambda r: (-r["requests"], r["domain"]))

    def cmp(self) -> str | None:
        for url in self.urls:
            name = match_cmp_host(url)
            if name:
                return name
        return None


async def _frame_is_shown(frame: Frame) -> bool:
    if frame.parent_frame is None:
        return True
    try:
        element = await frame.frame_element()
        box = await element.bounding_box()
    except Exception:
        return False
    if not box or box["width"] < 2 or box["height"] < 2:
        return False
    return box["y"] < VIEWPORT["height"] and box["y"] + box["height"] > 0


async def scan(page: Page, toggles: bool = False) -> list[Control]:
    scan_id = next(_scan_ids)
    controls: list[Control] = []
    for frame in page.frames:
        if frame.is_detached() or not await _frame_is_shown(frame):
            continue
        try:
            rows = await frame.evaluate(_SCAN_JS, [f"s{scan_id}", toggles])
        except Exception as exc:  # frame navigated away mid-scan, cross-origin hiccup, etc.
            log.debug("scan failed in %s: %s", frame.url, exc)
            continue
        for row in rows:
            controls.append(
                Control(
                    frame=frame,
                    id=row["id"],
                    label=row["label"],
                    kind=None if toggles else classify(row["label"]),
                    checked=row["checked"],
                    disabled=row["disabled"],
                )
            )
    return controls


def pick(controls: list[Control], kind: str) -> Control | None:
    matches = [c for c in controls if c.kind == kind]
    # Shortest label wins: "Tout refuser" over "Refuser et fermer la fenêtre de préférences".
    return min(matches, key=lambda c: len(c.label)) if matches else None


async def click(page: Page, control: Control) -> None:
    locator = control.frame.locator(f'[data-rcm-id="{control.id}"]').first
    try:
        await locator.click(timeout=4_000)
    except Exception:
        try:
            await locator.click(timeout=2_000, force=True)
        except Exception:
            await locator.evaluate("el => el.click()")
    await page.wait_for_timeout(AFTER_CLICK_MS)


def _same_page(a: str, b: str) -> bool:
    pa, pb = urlsplit(a), urlsplit(b)
    return (pa.netloc, pa.path.rstrip("/"), pa.query) == (pb.netloc, pb.path.rstrip("/"), pb.query)


async def _open_settings(page: Page, controls: list[Control]) -> tuple[Control | None, list[Control]]:
    """Click the banner's settings button. Returns the new controls, or nothing if it left the page."""
    settings = pick(controls, "settings")
    if not settings:
        return None, []
    before = page.url
    await click(page, settings)
    if not _same_page(before, page.url):
        return settings, []  # it was a link to a policy page, not a settings panel
    return settings, await scan(page)


async def reject_flow(page: Page, first: list[Control]) -> tuple[int | None, list[str], bool]:
    """Shortest route to refusing. Returns (clicks or None if no route found, labels clicked, first layer?)."""
    reject = pick(first, "reject")
    if reject:
        await click(page, reject)
        return 1, [reject.label], True

    settings, second = await _open_settings(page, first)
    if not settings or not second:
        return None, [settings.label] if settings else [], False
    clicks, path = 1, [settings.label]

    reject = pick(second, "reject")
    if reject:
        await click(page, reject)
        return clicks + 1, path + [reject.label], False

    save = pick(second, "save")
    if not save:
        return None, path, False
    for toggle in (await scan(page, toggles=True))[:MAX_TOGGLE_CLICKS]:
        if toggle.checked and not toggle.disabled:
            await click(page, toggle)
            clicks += 1
            path.append(f"untick: {toggle.label or '(unlabelled)'}")
    await click(page, save)
    return clicks + 1, path + [save.label], False


async def accept_flow(page: Page, first: list[Control]) -> tuple[int | None, list[str]]:
    accept = pick(first, "accept")
    if accept:
        await click(page, accept)
        return 1, [accept.label]
    settings, second = await _open_settings(page, first)
    if not settings or not second:
        return None, [settings.label] if settings else []
    accept = pick(second, "accept")
    if accept:
        await click(page, accept)
        return 2, [settings.label, accept.label]
    return None, [settings.label]


async def _visible_cmp(page: Page) -> str | None:
    for selector, name in CMP_SELECTORS.items():
        try:
            if await page.locator(selector).first.is_visible(timeout=200):
                return name
        except Exception:
            continue
    return None


# Runs in the main frame. Finds a blocking popup that is not about cookies (language or region
# chooser, age gate) and returns its clickable controls, tagged like _SCAN_JS does.
_DIALOG_JS = r"""
(scanId) => {
  const KW = /cookie|t[eé]moin|traceur|tracker|consent/i;
  const CLICKABLE = 'button, [role="button"], a, input[type="button"], input[type="submit"]';
  const vw = innerWidth, vh = innerHeight;
  const visible = (el) => {
    const r = el.getBoundingClientRect();
    if (r.width < 2 || r.height < 2 || r.bottom <= 0 || r.top >= vh) return false;
    const s = getComputedStyle(el);
    return s.visibility !== 'hidden' && s.display !== 'none' && parseFloat(s.opacity || '1') > 0.05;
  };
  const candidates = [...document.querySelectorAll('[role="dialog"], [aria-modal="true"], dialog[open], body *')]
    .filter((el) => {
      if (!visible(el)) return false;
      const s = getComputedStyle(el);
      if (!(el.matches('[role="dialog"], [aria-modal="true"], dialog[open]') || s.position === 'fixed')) return false;
      const r = el.getBoundingClientRect();
      const covers = (r.width * r.height) / (vw * vh);
      const central = r.left < vw / 2 && r.right > vw / 2 && r.top < vh * 0.75 && r.bottom > vh * 0.25;
      return covers > 0.03 && covers < 0.95 && central && el.innerText && el.innerText.length < 1500 && !KW.test(el.innerText);
    });
  if (!candidates.length) return [];
  const dialog = candidates[candidates.length - 1];
  const out = [];
  let i = 0;
  dialog.querySelectorAll(CLICKABLE).forEach((el) => {
    if (!visible(el)) return;
    const id = `${scanId}-d${i++}`;
    el.setAttribute('data-rcm-id', id);
    out.push({ id, label: (el.innerText || el.value || el.getAttribute('aria-label') || '').trim().replace(/\s+/g, ' ').slice(0, 120) });
  });
  return out.length <= 6 ? out : [];
}
"""

# Measures one button: size, text contrast against its effective background, whether it is drawn
# as a filled button or as plain text, and font weight.
_PROMINENCE_JS = r"""
(el) => {
  const parse = (c) => { const m = c.match(/rgba?\(([^)]+)\)/); if (!m) return null;
    const p = m[1].split(',').map(Number); return { r: p[0], g: p[1], b: p[2], a: p.length > 3 ? p[3] : 1 }; };
  const lum = ({ r, g, b }) => { const f = (v) => { v /= 255; return v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4; };
    return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b); };
  const bgOf = (node) => { let n = node; while (n && n.nodeType === 1) { const c = parse(getComputedStyle(n).backgroundColor);
      if (c && c.a > 0.5) return c; n = n.parentElement || (n.getRootNode() && n.getRootNode().host); } return { r: 255, g: 255, b: 255, a: 1 }; };
  const s = getComputedStyle(el);
  const r = el.getBoundingClientRect();
  const own = parse(s.backgroundColor);
  const filled = !!(own && own.a > 0.5);
  const bg = bgOf(el);
  const parentBg = bgOf(el.parentElement || el);
  const fg = parse(s.color) || { r: 0, g: 0, b: 0 };
  const [l1, l2] = [lum(fg), lum(bg)].sort((a, b) => b - a);
  const border = parseFloat(s.borderTopWidth || '0') > 0 && (parse(s.borderTopColor) || {}).a > 0.3;
  return {
    area: Math.round(r.width * r.height),
    contrast: Math.round(((l1 + 0.05) / (l2 + 0.05)) * 100) / 100,
    filled: filled && (Math.abs(lum(bg) - lum(parentBg)) > 0.02 || border),
    outlined: !filled && border,
    font_weight: parseInt(s.fontWeight, 10) || 400,
    font_size: parseFloat(s.fontSize),
  };
}
"""

# Cookie names set by common analytics and ad tags.
_TRACKING_COOKIE = re.compile(
    r"^(_ga|_gid|_gat|_gcl_|_fbp|_fbc|_uet|_hj|_tt_|_ttp|_pin_unauth|_scid|_rdt_uuid|li_|IDE$|test_cookie$|_clck|"
    r"_clsk|MUID$|ajs_|mp_|amplitude|_cs_|s_ecid|AMCV_|_dc_gtm|__hssc|__hstc|hubspotutk|_mkto_trk)"
)

INTERSTITIAL = re.compile(
    r"^(confirmer|continuer|continue|ok|fermer|close|x|×|valider|entrer|enter|go|aller|"
    r"je confirme|j'ai \d+ ans|yes|oui|francais|english)\b",
    re.I,
)


async def close_interstitial(page: Page) -> str | None:
    """Close a non-cookie popup that sits in front of everything. Returns the label clicked."""
    try:
        rows = await page.main_frame.evaluate(_DIALOG_JS, f"d{next(_scan_ids)}")
    except Exception:
        return None
    for row in rows:
        label = row["label"] or "(unlabelled)"
        if INTERSTITIAL.search(normalise(row["label"] or "x")):
            await click(page, Control(frame=page.main_frame, id=row["id"], label=label))
            return label
    return None


async def measure(control: Control) -> dict | None:
    try:
        return await control.frame.locator(f'[data-rcm-id="{control.id}"]').first.evaluate(_PROMINENCE_JS)
    except Exception:
        return None


def less_prominent(accept: dict | None, reject: dict | None) -> bool | None:
    """Is the reject button visibly weaker than the accept button?

    Any one of: accept is a filled button and reject is not; reject has under half the area;
    reject text fails 3:1 contrast while accept passes. The raw measurements are stored too,
    so the rule can be changed later without re-crawling.
    """
    if not accept or not reject:
        return None
    if accept["filled"] and not reject["filled"]:
        return True
    if accept["area"] and reject["area"] / accept["area"] < 0.5:
        return True
    return reject["contrast"] < 3 <= accept["contrast"]


def _tracking_cookie_ids(cookies: list[dict]) -> set[tuple[str, str]]:
    return {(c["name"], c["domain"].lstrip(".")) for c in cookies if _TRACKING_COOKIE.match(c["name"])}


async def _default_user_agent(browser: Browser) -> str:
    """Chrome's user agent without the 'Headless' marker.

    Some consent tools (Didomi on saq.com, for one) hide the banner from browsers that say
    "HeadlessChrome". Visitors see the banner, so the audit must present itself as plain Chrome.
    """
    platform = {"win32": "Windows NT 10.0; Win64; x64", "darwin": "Macintosh; Intel Mac OS X 10_15_7"}.get(
        sys.platform, "X11; Linux x86_64")
    return (f"Mozilla/5.0 ({platform}) AppleWebKit/537.36 (KHTML, like Gecko) "
            f"Chrome/{browser.version} Safari/537.36")


async def _new_context(browser: Browser, offline: bool) -> tuple[BrowserContext, RequestLog]:
    context = await browser.new_context(locale=LOCALE, timezone_id=TIMEZONE, viewport=VIEWPORT,
                                        user_agent=await _default_user_agent(browser))
    requests = RequestLog()
    context.on("request", requests.on_request)
    if offline:
        # Tests: anything not on localhost gets an empty reply, but is still logged above.
        async def _route(route):
            if host_of(route.request.url) in ("127.0.0.1", "localhost"):
                await route.continue_()
            else:
                await route.fulfill(status=200, body="", content_type="text/javascript")

        await context.route("**/*", _route)
    return context, requests


async def _load(page: Page, url: str) -> None:
    await page.goto(url, wait_until="domcontentloaded", timeout=NAV_TIMEOUT_MS)
    try:
        await page.wait_for_load_state("networkidle", timeout=8_000)
    except Exception:
        pass  # pages with endless polling never go idle; the fixed wait below covers late banners
    await page.wait_for_timeout(SETTLE_MS)


async def _first_layer(page: Page) -> tuple[list[Control], str | None]:
    """Scan for the banner; if nothing cookie-related shows but a popup blocks the page, close it and look again."""
    controls = await scan(page)
    if any(c.kind for c in controls):
        return controls, None
    closed = await close_interstitial(page)
    if not closed:
        return controls, None
    await page.wait_for_timeout(SETTLE_MS)
    return await scan(page), closed


Step = Callable[[str], Awaitable[None] | None]


async def _noop(_msg: str) -> None:
    return None


async def audit(url: str, browser: Browser, screenshot_path: str | None = None, offline: bool = False,
                on_step: Step | None = None) -> dict:
    step = on_step or _noop

    async def say(msg: str) -> None:
        out = step(msg)
        if asyncio.iscoroutine(out):
            await out

    result: dict = {"url": url}
    await say(f"Opening {url} in a fresh browser")
    context, requests = await _new_context(browser, offline)
    try:
        page = await context.new_page()
        await _load(page, url)
        result["final_url"] = page.url
        site_domain = registrable_domain(host_of(page.url))

        first, closed = await _first_layer(page)
        result["interstitial"] = closed
        if closed:
            await say(f"Closed a popup that was not about cookies ({closed})")
        visible_cmp = await _visible_cmp(page)
        result["cmp"] = visible_cmp or requests.cmp()
        result["banner_found"] = bool(visible_cmp) or any(c.kind in ("accept", "reject", "settings") for c in first)
        if screenshot_path:
            jpeg = screenshot_path.lower().endswith((".jpg", ".jpeg"))
            await page.screenshot(path=screenshot_path, type="jpeg" if jpeg else "png", quality=70 if jpeg else None)

        # Everything up to this point happened before the visitor touched the banner.
        mark_click = requests.mark()
        cookies = await context.cookies()
        result["cookies_before"] = len(cookies)
        result["third_party_cookies_before"] = sum(
            1 for c in cookies if registrable_domain(c["domain"]) != site_domain
        )
        result["trackers_before"] = requests.trackers(0, mark_click)
        n_before = len([t for t in result["trackers_before"] if t["requests"] > t["denied_pings"]])
        await say(f"Before any click: {n_before} tracker domain(s), {len(cookies)} cookie(s)")

        if result["banner_found"]:
            await say("Cookie banner found" + (f" ({result['cmp']})" if result["cmp"] else ""))
            accept_btn, reject_btn = pick(first, "accept"), pick(first, "reject")
            prominence = {"accept": await measure(accept_btn) if accept_btn else None,
                          "reject": await measure(reject_btn) if reject_btn else None}
            result["prominence"] = prominence
            result["reject_less_prominent"] = less_prominent(prominence["accept"], prominence["reject"])

            cookies_before_click = _tracking_cookie_ids(cookies)
            clicks, path, first_layer = await reject_flow(page, first)
            for label in path:
                await say(f"Reject route: clicked '{label}'")
            await page.wait_for_timeout(AFTER_REJECT_MS)
            after = requests.trackers(mark_click) if clicks else None
            new_cookies = _tracking_cookie_ids(await context.cookies()) - cookies_before_click
            result.update(
                clicks_reject=clicks,
                reject_path=path,
                reject_first_layer=first_layer,
                trackers_after_reject=after,
                tracking_cookies_after_reject=sorted(f"{n} ({d})" for n, d in new_cookies) if clicks else None,
            )
            if clicks is None:
                await say("No way to reject was found")
            else:
                n_after = len([t for t in after if t["requests"] > t["denied_pings"]])
                await say(f"Rejected in {clicks} click(s); afterwards {n_after} tracker domain(s), "
                          f"{len(new_cookies)} new tracking cookie(s)")
        else:
            await say("No cookie banner found on the first screen")
            result.update(clicks_reject=None, reject_path=[], reject_first_layer=None, trackers_after_reject=None,
                          prominence=None, reject_less_prominent=None, tracking_cookies_after_reject=None)
    finally:
        await context.close()

    if result["banner_found"]:
        await say("Opening the site again with a clean slate to accept")
        context, _ = await _new_context(browser, offline)
        try:
            page = await context.new_page()
            await _load(page, url)
            first, _closed = await _first_layer(page)
            clicks, path = await accept_flow(page, first)
            result.update(clicks_accept=clicks, accept_path=path)
            await say(f"Accepted in {clicks} click(s)" if clicks else "No way to accept was found")
        finally:
            await context.close()
    else:
        result.update(clicks_accept=None, accept_path=[])

    await say("Done")
    return result


async def audit_once(url: str, screenshot_path: str | None = None, offline: bool = False,
                     on_step: Step | None = None) -> dict:
    """Convenience wrapper for the command line and tests: launches and closes its own browser."""
    from playwright.async_api import async_playwright

    async with async_playwright() as p:
        browser = await p.chromium.launch(args=["--disable-dev-shm-usage"])
        try:
            return await audit(url, browser, screenshot_path, offline, on_step)
        finally:
            await browser.close()


if __name__ == "__main__":
    import json
    import sys

    logging.basicConfig(level=logging.INFO)
    print(json.dumps(asyncio.run(audit_once(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else None)), indent=2,
                     ensure_ascii=False))
