"""tests/test_auto_schedule.py: `auto run --schedule` goes only through release_schedule.schedule."""

import asyncio

import pytest

from blog_engine.core import auto_collect, auto_run, auto_schedule, release
from tests.release_support import META, NOW, FakePublic, FakeWP, rendered, w  # noqa: F401


@pytest.fixture
def d(w, tmp_path):
    w.auto = tmp_path / "auto"
    public = FakePublic()
    wp = FakeWP(public)
    wp.post = rendered()
    return w, wp, public


def due(w, wp, public):
    return asyncio.run(auto_schedule.schedule_due(
        releases_repo=str(w.repo), state_dir=str(w.state), data_dir=str(w.data), auto_dir=w.auto,
        wp=wp, public=public, now=NOW))


def test_both_switches_are_needed(d):
    w, wp, public = d
    assert "release switch is off" in due(w, wp, public)[0]
    release.switch_on(str(w.data))
    assert "auto switch is off" in due(w, wp, public)[0]


def test_schedules_oldest_first_through_the_gated_path_into_the_next_free_day(d):
    w, wp, public = d
    release.switch_on(str(w.data))
    auto_run.switch_on(w.auto)
    w.release("auto-a-1", dict(META, slug="a-1"))
    auto_collect.append_ledger(w.auto, {"event": "draft", "post_id": "auto-a-1", "shas": []}, NOW)
    out = due(w, wp, public)
    assert any(l.startswith("scheduled: auto-a-1") for l in out) and out[-1] == "scheduled=1"
    assert wp.schedule_release.await_args.kwargs["date"] == "2026-12-13T14:00:00"
    wp.publish_release.assert_not_called()
    assert due(w, wp, public)[-1] == "schedule: no approved draft is due"


def test_an_unapproved_draft_is_skipped(d):
    w, wp, public = d
    release.switch_on(str(w.data))
    auto_run.switch_on(w.auto)
    w.release("auto-a-1", dict(META, slug="a-1"), review=None, log=False)
    auto_collect.append_ledger(w.auto, {"event": "draft", "post_id": "auto-a-1", "shas": []}, NOW)
    out = due(w, wp, public)
    assert out[0].startswith("auto-a-1: evidence") and "not ready" in out[0] and out[-1] == "schedule: no approved draft is due"
    wp.schedule_release.assert_not_called()
