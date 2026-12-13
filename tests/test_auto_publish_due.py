"""
tests/test_auto_publish_due.py

`auto publish-due`: the autopilot step. It must only drive core.release.publish, only for the
OLDEST draft the gate itself accepts, only with both switches on, at most once per ET day.
WordPress is faked.
"""

import asyncio
from datetime import timedelta

import pytest

from blog_engine.core import auto_collect, auto_run, release
from tests.release_support import META, NOW, FakePublic, FakeWP, fake_render, rendered, _noop_sleep, w  # noqa: F401


def meta_for(slug):
    return dict(META, slug=slug)


def due(w, wp, public, now=NOW, publish=None):
    kw = dict(releases_repo=str(w.repo), state_dir=str(w.state), data_dir=str(w.data),
              auto_dir=w.auto, wp=wp, public=public, now=now)
    if publish:
        kw["publish"] = publish
    return asyncio.run(auto_run.publish_due(**kw))


def draft(w, pid, now):
    auto_collect.append_ledger(w.auto, {"event": "draft", "post_id": pid, "shas": []}, now)


@pytest.fixture
def d(w, tmp_path):
    w.auto = tmp_path / "auto"
    public = FakePublic()
    wp = FakeWP(public)
    wp.post = rendered()
    return w, wp, public


def test_switches_gate_everything(d):
    w, wp, public = d
    w.release("auto-a-1", meta_for("a-1"))
    draft(w, "auto-a-1", NOW - timedelta(days=1))
    assert "release switch is off" in due(w, wp, public)[0]
    release.switch_on(str(w.data))
    assert "auto switch is off" in due(w, wp, public)[0]
    wp.publish_release.assert_not_called()


def test_publishes_the_oldest_approved_draft_via_the_gate(d):
    w, wp, public = d
    release.switch_on(str(w.data))
    auto_run.switch_on(w.auto)
    w.release("auto-b-2", meta_for("b-2"), review=None, log=False)       # newer, unapproved
    w.release("auto-a-1", meta_for("a-1"))                                # older, approved
    draft(w, "auto-a-1", NOW - timedelta(days=2))
    draft(w, "auto-b-2", NOW - timedelta(days=1))
    out = asyncio.run(auto_run.publish_due(
        releases_repo=str(w.repo), state_dir=str(w.state), data_dir=str(w.data), auto_dir=w.auto,
        wp=wp, public=public, now=NOW,
        publish=lambda *a, **k: release.publish(*a, sleep=_noop_sleep, render=fake_render, **k)))
    assert any(l.startswith("published: auto-a-1") for l in out)
    assert wp.publish_release.await_count == 1
    assert wp.publish_release.await_args.kwargs["post_id"] == "auto-a-1"
    assert [e["event"] for e in release.read_ledger(str(w.data))] == ["attempt", "published"]


def test_unapproved_draft_is_skipped_not_published(d):
    w, wp, public = d
    release.switch_on(str(w.data))
    auto_run.switch_on(w.auto)
    w.release("auto-a-1", meta_for("a-1"), review=None, log=False)
    draft(w, "auto-a-1", NOW - timedelta(days=1))
    out = due(w, wp, public)
    assert "no approved draft is due" in out[-1] and "evidence" in out[0]
    wp.publish_release.assert_not_called()


def test_at_most_once_per_et_day(d):
    w, wp, public = d
    release.switch_on(str(w.data))
    auto_run.switch_on(w.auto)
    w.release("auto-a-1", meta_for("a-1"))
    w.release("auto-b-2", meta_for("b-2"))
    draft(w, "auto-a-1", NOW - timedelta(days=2))
    draft(w, "auto-b-2", NOW - timedelta(days=1))
    calls = []

    async def fake_publish(pid, apply=False, **kw):
        calls.append((pid, apply))
        if apply:
            release.append_ledger(str(w.data), {"event": "published", "post_id": pid})
        return [f"published: {pid}"] if apply else ["dry"]

    due(w, wp, public, publish=fake_publish)
    assert calls == [("auto-a-1", False), ("auto-a-1", True)]
    out = due(w, wp, public, now=NOW + timedelta(hours=3), publish=fake_publish)
    assert "already ran today" in out[0] and len(calls) == 2
    due(w, wp, public, now=NOW + timedelta(days=1), publish=fake_publish)
    assert calls[-1] == ("auto-b-2", True)


def test_a_preflight_refusal_stops_without_publishing(d):
    w, wp, public = d
    release.switch_on(str(w.data))
    auto_run.switch_on(w.auto)
    w.release("auto-a-1", meta_for("a-1"))
    draft(w, "auto-a-1", NOW - timedelta(days=1))
    public.recent = [{"id": 9, "slug": "x", "date_gmt": NOW.replace(tzinfo=None).isoformat()}]
    out = asyncio.run(auto_run.publish_due(
        releases_repo=str(w.repo), state_dir=str(w.state), data_dir=str(w.data), auto_dir=w.auto,
        wp=wp, public=public, now=NOW))
    assert "gate refused" in out[-1] and "rate limit" in out[-1]
    wp.publish_release.assert_not_called()
