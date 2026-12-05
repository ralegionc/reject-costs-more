from datetime import datetime

from rcm import config
from rcm.digest import site_changes
from rcm.models import Audit
from rcm.worker import last_weekly_slot


def local(*args):
    return datetime(*args, tzinfo=config.TZ)


def test_weekly_slot_is_last_sunday_3am():
    # 2026-12-06 is a Sunday.
    assert last_weekly_slot(local(2026, 12, 2, 10, 0)) == local(2026, 11, 29, 3, 0)
    assert last_weekly_slot(local(2026, 12, 6, 2, 59)) == local(2026, 11, 29, 3, 0)
    assert last_weekly_slot(local(2026, 12, 6, 3, 0)) == local(2026, 12, 6, 3, 0)
    assert last_weekly_slot(local(2026, 12, 7, 0, 0)) == local(2026, 12, 6, 3, 0)


def tr(*domains, denied=0):
    return [{"domain": d, "company": "x", "requests": 2, "denied_pings": denied} for d in domains]


def test_digest_notes_real_changes():
    prev = Audit(banner_found=True, clicks_reject=3, cmp="OneTrust", trackers_before=tr("doubleclick.net"))
    cur = Audit(banner_found=True, clicks_reject=1, cmp="OneTrust", trackers_before=tr("doubleclick.net", "hotjar.com"))
    assert site_changes(prev, cur) == ["clicks to reject 3 -> 1", "new trackers before consent: hotjar.com"]


def test_digest_ignores_consent_mode_pings_and_no_change():
    prev = Audit(banner_found=True, clicks_reject=2, cmp=None, trackers_before=[])
    cur = Audit(banner_found=True, clicks_reject=2, cmp=None, trackers_before=tr("google-analytics.com", denied=2))
    assert site_changes(prev, cur) == []


def test_digest_banner_removed():
    prev = Audit(banner_found=True, clicks_reject=None, cmp="Didomi", trackers_before=[])
    cur = Audit(banner_found=False, clicks_reject=None, cmp="Didomi", trackers_before=[])
    assert site_changes(prev, cur) == ["banner disappeared"]
