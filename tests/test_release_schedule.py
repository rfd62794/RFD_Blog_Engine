"""
tests/test_release_schedule.py

Gated scheduling: `future` goes only through release_schedule, behind the switch, the evidence
(review record + merge log at the exact head), the content guard and the cadence (future posts
counted on their ET date). WordPress and the public API are faked.
"""

import asyncio
from datetime import datetime, timedelta, timezone

import pytest

from blog_engine.core import release, release_schedule as rs
from blog_engine.core.release import Refusal
from tests.release_support import (HTML, META, NOW, FakePublic, FakeWP, fake_render, rendered, _noop_sleep,
                                   w)  # noqa: F401

DAY2 = NOW + timedelta(days=2)      # 2026-12-14 12:00 UTC


def sched(w, wp, public, apply=True, pid="rel-1", date=DAY2.isoformat(), now=NOW, **kw):
    return asyncio.run(rs.schedule(
        pid, releases_repo=str(w.repo), state_dir=str(w.state), data_dir=str(w.data), wp=wp, public=public,
        apply=apply, date=date, now=now, sleep=_noop_sleep, render=fake_render, **kw))


def ready(w, switch=True):
    w.release()
    public = FakePublic()
    wp = FakeWP(public)
    wp.post = rendered()
    if switch:
        release.switch_on(str(w.data))
    return wp, public


def future_on(day_utc, wp_id=8):
    return {"id": wp_id, "slug": f"s{wp_id}", "status": "future",
            "date_gmt": day_utc.replace(tzinfo=None).isoformat()}


def events(w):
    return [e["event"] for e in release.read_ledger(str(w.data))]


def test_schedule_happy_path_sends_future_once_through_the_gate(w):
    wp, public = ready(w)
    out = sched(w, wp, public)
    wp.schedule_release.assert_awaited_once()
    kw = wp.schedule_release.await_args.kwargs
    assert kw["date"] == "2026-12-14T12:00:00" and kw["content"] == HTML and kw["featured_media"] == 55
    wp.publish_release.assert_not_called()
    assert events(w) == ["attempt", "scheduled"] and out[0].startswith("scheduled: rel-1")


def test_schedule_dry_run_writes_and_sends_nothing(w):
    wp, public = ready(w, switch=False)
    out = sched(w, wp, public, apply=False)
    assert out[-1] == "dry run: nothing written" and "switch: off" in out
    wp.schedule_release.assert_not_called()
    assert events(w) == []


def test_schedule_refuses_when_the_release_switch_is_off(w):
    wp, public = ready(w, switch=False)
    with pytest.raises(Refusal, match="scheduling is off"):
        sched(w, wp, public)
    wp.schedule_release.assert_not_called()
    assert events(w) == []


@pytest.mark.parametrize("kw", [dict(review=None), dict(log=False), dict(review="REJECT")])
def test_schedule_refuses_without_evidence_at_the_exact_head(w, kw):
    w.release(**kw)
    release.switch_on(str(w.data))
    wp = FakeWP(FakePublic())
    with pytest.raises(Refusal, match="evidence"):
        sched(w, wp, FakePublic())
    wp.schedule_release.assert_not_called()


def test_schedule_content_guard_refuses_a_denied_term(w):
    w.release(html="<p>zorblax leaked</p>")
    release.switch_on(str(w.data))
    wp = FakeWP(FakePublic())
    with pytest.raises(Refusal, match="content"):
        sched(w, wp, FakePublic())
    wp.schedule_release.assert_not_called()


def test_an_occupied_et_day_is_refused_by_a_scheduled_post(w):
    wp, public = ready(w)
    wp.future = [future_on(DAY2 + timedelta(hours=1))]      # same ET day, different hour
    with pytest.raises(Refusal, match="already taken"):
        sched(w, wp, public)
    wp.schedule_release.assert_not_called()


def test_an_occupied_day_is_refused_by_a_public_post_and_day_is_et_not_utc(w):
    wp, public = ready(w)
    public.recent = [future_on(datetime(2026, 12, 15, 2, 0, tzinfo=timezone.utc))]  # = 12-14 21:00 ET
    with pytest.raises(Refusal, match="already taken"):
        sched(w, wp, public)
    public.recent = [future_on(datetime(2026, 12, 15, 6, 0, tzinfo=timezone.utc))]  # = 12-15 01:00 ET
    sched(w, wp, public)


def test_unreadable_future_list_refuses(w):
    wp, public = ready(w)
    wp.list_future_posts.side_effect = RuntimeError("401")
    with pytest.raises(Refusal, match="future posts"):
        sched(w, wp, public)
    wp.schedule_release.assert_not_called()


def test_scheduled_slug_in_use_and_ledger_repeat_are_refused(w):
    wp, public = ready(w)
    wp.future = [{"id": 8, "slug": META["slug"], "status": "future", "date_gmt": "2027-01-01T12:00:00"}]
    with pytest.raises(Refusal, match="slug"):
        sched(w, wp, public)
    wp.future = []
    sched(w, wp, public)
    wp.future = []
    with pytest.raises(Refusal, match="ledger"):
        sched(w, wp, public, date=(NOW + timedelta(days=3)).isoformat())


def test_date_under_one_hour_refused(w):
    wp, public = ready(w)
    with pytest.raises(Refusal, match="under"):
        sched(w, wp, public, date=(NOW + timedelta(minutes=30)).isoformat())


def test_default_slot_skips_taken_days_and_keeps_24h(w):
    wp, public = ready(w)
    wp.future = [future_on(datetime(2026, 12, 13, 14, 0, tzinfo=timezone.utc), 8)]
    sched(w, wp, public, date=None, slots=["DAILY 14:00"])
    assert wp.schedule_release.await_args.kwargs["date"] == "2026-12-14T14:00:00"
    with pytest.raises(Refusal, match="slots"):
        rs.parse_slots(["WEEKLY 9"])


def test_pick_slot_refuses_beyond_the_horizon():
    days = [(NOW + timedelta(days=i)).date() for i in range(0, 95)]
    with pytest.raises(Refusal, match="no free slot"):
        rs.pick_slot(["DAILY 14:00"], days, NOW)


def test_readback_mismatch_returns_the_post_to_draft_with_exit_4(w):
    wp, public = ready(w)
    wp.post_template = rendered(html="<p>different text</p>")
    with pytest.raises(Refusal, match="returned to draft") as ei:
        sched(w, wp, public)
    assert ei.value.code == 4
    assert wp.stored[77]["status"] == "draft" and events(w) == ["attempt", "failed_check"]


def test_ambiguous_send_error_never_sends_again(w):
    wp, public = ready(w)
    wp.schedule_release.side_effect = RuntimeError("timeout")
    with pytest.raises(Refusal, match="not found"):
        sched(w, wp, public)
    assert wp.schedule_release.await_count == 1


def test_publish_counts_a_future_post_scheduled_for_today(w):
    wp, public = ready(w)
    wp.future = [future_on(NOW + timedelta(hours=2))]
    from tests.release_support import do_publish
    with pytest.raises(Refusal, match="per day"):
        do_publish(w, wp, public)
    wp.publish_release.assert_not_called()


def test_slot_refusal_week_cap():
    base = datetime(2026, 12, 1).date()
    days = [base + timedelta(days=i) for i in range(7)]
    assert "already taken" in release.slot_refusal(days, base)
    assert release.slot_refusal(days, base + timedelta(days=7)) is None


# --- unschedule ---------------------------------------------------------------------------

def test_unschedule_works_with_the_switch_off_and_returns_to_draft(w):
    wp, public = ready(w)
    sched(w, wp, public)
    release.switch_off(str(w.data))
    out = asyncio.run(rs.unschedule("rel-1", data_dir=str(w.data), wp=wp))
    assert out == ["unscheduled: rel-1 wp_post_id=77 is now a draft"]
    assert wp.stored[77]["status"] == "draft" and events(w)[-1] == "unscheduled"
    wp.publish_release.assert_not_called()


def test_unschedule_refuses_posts_not_in_the_ledger_and_public_posts(w):
    wp, public = ready(w)
    with pytest.raises(Refusal, match="not a scheduled post"):
        asyncio.run(rs.unschedule("other", data_dir=str(w.data), wp=wp))
    sched(w, wp, public)
    wp.stored[77]["status"] = "publish"
    with pytest.raises(Refusal, match="release unpublish"):
        asyncio.run(rs.unschedule("rel-1", data_dir=str(w.data), wp=wp))
    wp.update_post.assert_not_called()


def test_unschedule_all(w):
    wp, public = ready(w)
    sched(w, wp, public)
    assert asyncio.run(rs.unschedule(None, data_dir=str(w.data), wp=wp, all_posts=True))[0].startswith("unscheduled")
    assert asyncio.run(rs.unschedule(None, data_dir=str(w.data), wp=wp, all_posts=True)) == ["unschedule: nothing scheduled"]


# --- check-scheduled ----------------------------------------------------------------------

def check(w, wp, public, now=DAY2 + timedelta(days=1)):
    return asyncio.run(rs.check_scheduled(releases_repo=str(w.repo), state_dir=str(w.state),
                                          data_dir=str(w.data), wp=wp, public=public, now=now, sleep=_noop_sleep))


def test_check_scheduled_passes_a_matching_published_post(w):
    wp, public = ready(w)
    sched(w, wp, public)
    wp.stored[77]["status"] = "publish"
    public.live[77] = rendered()
    out = check(w, wp, public)
    assert out[0].startswith("checked: rel-1") and out[-1].endswith("withdrawn=0")
    assert events(w)[-1] == "published"
    assert check(w, wp, public)[-1] == "check-scheduled: checked=0 withdrawn=0"


def test_check_scheduled_withdraws_a_published_post_that_does_not_match(w):
    wp, public = ready(w)
    sched(w, wp, public)
    wp.stored[77]["status"] = "publish"
    public.live[77] = rendered(html="<p>tampered</p>")
    out = check(w, wp, public)
    assert out[0].startswith("WITHDRAWN: rel-1") and out[-1].endswith("withdrawn=1")
    assert wp.stored[77]["status"] == "draft" and events(w)[-1] == "failed_check"


def test_check_scheduled_unschedules_a_drifted_future_post_and_reports_foreign(w):
    wp, public = ready(w)
    sched(w, wp, public)
    wp.stored[77]["content"] = {"rendered": "<p>edited in wp</p>"}
    wp.future.append({"id": 500, "slug": "hand", "status": "future", "date_gmt": "2027-01-01T00:00:00"})
    out = check(w, wp, public)
    assert out[0].startswith("UNSCHEDULED: rel-1")
    assert any("foreign scheduled post" in l and "id=500" in l for l in out)
    assert all(c.args[1] == 77 for c in wp.update_post.await_args_list)


def test_check_scheduled_leaves_a_clean_future_post_alone(w):
    wp, public = ready(w)
    sched(w, wp, public)
    assert check(w, wp, public)[0].startswith("pending: rel-1")
    wp.update_post.assert_not_called()
