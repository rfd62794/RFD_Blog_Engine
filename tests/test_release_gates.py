"""
tests/test_release_gates.py

Release gate: publish gates, rate limit, ledger and failed post-check.
"""

import asyncio
import json
from datetime import timedelta

import pytest
from unittest.mock import AsyncMock  # noqa: F401

from blog_engine.core import release
from blog_engine.core.release import Refusal
from tests.release_support import (  # noqa: F401
    FakePublic, FakeWP, META, NOW, HTML, World, ago, do_publish, ready, rendered, w, _noop_sleep, fake_render, git,
)


def test_publish_gates_dry_run_writes_nothing(w):
    w.release()
    public, wp = FakePublic(), FakeWP()
    lines = do_publish(w, wp, public, apply=False)
    text = "\n".join(lines)
    assert "dry run: nothing written" in text and "fixing-a-flaky-test" in text
    assert "switch: off" in text
    wp.publish_release.assert_not_called()
    wp.upload_media.assert_not_called()
    assert not w.data.exists()


def test_publish_gates_switch_off_refuses(w):
    w.release()
    wp = FakeWP()
    with pytest.raises(Refusal, match="switch"):
        do_publish(w, wp, FakePublic())
    wp.publish_release.assert_not_called()
    assert not (w.data / "ledger.jsonl").exists()


def test_publish_gates_content_failure_refuses(w):
    w.release(html="<p>we use zorblax</p>")
    release.switch_on(str(w.data))
    wp = FakeWP()
    with pytest.raises(Refusal, match="content") as exc:
        do_publish(w, wp, FakePublic())
    assert "zorblax" not in str(exc.value).lower()
    wp.publish_release.assert_not_called()


def test_publish_gates_slug_already_public_refuses(w):
    wp, _ = ready(w)
    with pytest.raises(Refusal, match="slug"):
        do_publish(w, wp, FakePublic(slugs={"fixing-a-flaky-test"}))
    wp.publish_release.assert_not_called()


def test_publish_gates_rate_limit_24h(w):
    wp, _ = ready(w)
    with pytest.raises(Refusal, match="1 per day"):
        do_publish(w, wp, FakePublic(recent=[ago(hours=3)]))
    wp.publish_release.assert_not_called()


def test_publish_gates_rate_limit_7_per_week(w):
    wp, _ = ready(w)
    recent = [ago(days=d) for d in (1, 2, 3, 4, 5, 6)] + [ago(days=6, hours=1)]
    with pytest.raises(Refusal, match="7 per 7 days"):
        do_publish(w, wp, FakePublic(recent=recent))
    wp.publish_release.assert_not_called()


def test_publish_gates_six_in_a_week_still_allowed(w):
    wp, public = ready(w)
    public.recent = [ago(days=d) for d in (1, 2, 3, 4, 5, 6)]
    do_publish(w, wp, public)
    wp.publish_release.assert_awaited_once()


def test_publish_gates_daily_post_seconds_early_is_allowed(w):
    """Yesterday's post was 23h59m50s ago, but on the previous calendar day (site tz)."""
    wp, public = ready(w)
    public.recent = [ago(hours=23, minutes=59, seconds=50)]
    do_publish(w, wp, public)
    wp.publish_release.assert_awaited_once()


def test_publish_gates_scheduled_future_post_counts_toward_the_limit(w):
    """A post WordPress already has scheduled for today uses today's slot."""
    wp, _ = ready(w)
    later_today = {"id": 8, "slug": "sched", "status": "future",
                   "date_gmt": (NOW + timedelta(hours=2)).replace(tzinfo=None).isoformat()}
    with pytest.raises(Refusal, match="1 per day"):
        do_publish(w, wp, FakePublic(recent=[later_today]))
    wp.publish_release.assert_not_called()


def test_publish_gates_unsafe_post_id_refused_before_git(w):
    wp, _ = ready(w)
    for bad in ("../x", "a b", "rel-1:/etc", "-rf", ""):
        with pytest.raises(Refusal, match="post id"):
            do_publish(w, wp, FakePublic(), pid=bad)


def test_publish_gates_unreadable_public_api_refuses(w):
    wp, _ = ready(w)
    with pytest.raises(Refusal, match="public API"):
        do_publish(w, wp, FakePublic(fail=True))
    wp.publish_release.assert_not_called()


def test_publish_gates_happy_path_writes_ledger_and_sends_bundle(w):
    wp, public = ready(w)
    lines = do_publish(w, wp, public)
    kw = wp.publish_release.call_args.kwargs
    assert kw["slug"] == "fixing-a-flaky-test" and kw["featured_media"] == 55
    assert kw["content"] == HTML and kw["categories"] == [4] and kw["tags"] == [1, 2, 3]
    events = [e["event"] for e in release.read_ledger(str(w.data))]
    assert events == ["attempt", "published"]
    assert any("published" in ln for ln in lines)


def test_publish_gates_second_release_of_same_post_refused(w):
    wp, public = ready(w)
    do_publish(w, wp, public)
    with pytest.raises(Refusal, match="ledger"):
        do_publish(w, wp, FakePublic())


def test_publish_gates_unpublished_post_needs_new_merge(w):
    wp, public = ready(w)
    do_publish(w, wp, public)
    asyncio.run(release.unpublish("rel-1", data_dir=str(w.data), wp=wp, public=public))
    wp2 = FakeWP(public)
    with pytest.raises(Refusal, match="ledger"):  # same merge H: still refused
        do_publish(w, wp2, FakePublic())
    # a new reviewed merge of the same post id is allowed again
    git(w.repo, "checkout", "-q", "-b", "fix", "main")
    w.write("releases/rel-1/post.html", "<p>fixed it again</p>\n")
    git(w.repo, "add", "-A")
    git(w.repo, "commit", "-q", "-m", "fix")
    head = git(w.repo, "rev-parse", "HEAD")
    git(w.repo, "checkout", "-q", "main")
    git(w.repo, "merge", "-q", "--no-ff", "-m", "merge fix", "fix")
    git(w.repo, "push", "-q", "origin", "main")
    w.review(head)
    w.merge_log(head)
    wp2.post = rendered(html="<p>fixed it again</p>\n")
    do_publish(w, wp2, public)
    wp2.publish_release.assert_awaited_once()


def test_publish_gates_publish_error_looks_up_slug_and_never_resends(w):
    wp, public = ready(w)
    posted = []

    async def boom(**kw):
        posted.append(kw)
        public.live[77] = wp.post          # WordPress did create it
        public.slugs.add(META["slug"])
        raise RuntimeError("timeout")

    wp.publish_release = AsyncMock(side_effect=boom)

    async def posts(params):
        if "slug" in params:
            return [{"id": 77, "slug": META["slug"], "link": "https://blog.example.com/x/"}] \
                if public.slugs else []
        return []
    first = {"calls": 0}

    async def posts_once(params):
        if "slug" in params:
            first["calls"] += 1
            if first["calls"] == 1:        # the pre-flight slug check, before the create
                return []
        return await posts(params)
    public.posts = posts_once
    do_publish(w, wp, public)
    assert len(posted) == 1
    assert [e["event"] for e in release.read_ledger(str(w.data))] == ["attempt", "published"]


# --- post-check -----------------------------------------------------------------------

def test_publish_gates_failed_post_check_unpublishes_and_exits_4(w):
    wp, public = ready(w)
    public.link_code = 500
    with pytest.raises(Refusal) as exc:
        do_publish(w, wp, public)
    assert exc.value.code == 4
    wp.update_post.assert_awaited_once()
    assert 77 not in public.live
    assert [e["event"] for e in release.read_ledger(str(w.data))] == ["attempt", "failed_check"]

