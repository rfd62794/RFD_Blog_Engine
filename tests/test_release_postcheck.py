"""
tests/test_release_postcheck.py

Release gate: post-check and unpublish.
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


def test_post_check_text_mismatch_unpublishes(w):
    wp, public = ready(w)
    wp.post = rendered(html="<p>different words</p>")
    with pytest.raises(Refusal) as exc:
        do_publish(w, wp, public)
    assert exc.value.code == 4
    wp.update_post.assert_awaited_once()


def test_post_check_deny_term_in_rendered_page_unpublishes(w):
    wp, public = ready(w)
    wp.post = rendered()
    wp.post["content"]["rendered"] += "<p>footer by zorblax</p>"
    with pytest.raises(Refusal) as exc:
        do_publish(w, wp, public)
    assert exc.value.code == 4
    assert "zorblax" not in str(exc.value).lower()
    wp.update_post.assert_awaited_once()


def test_post_check_not_public_or_not_publish_status_unpublishes(w):
    wp, public = ready(w)
    wp.post = rendered(status="draft")
    with pytest.raises(Refusal) as exc:
        do_publish(w, wp, public)
    assert exc.value.code == 4


def test_post_check_retries_three_times_then_passes(w):
    wp, public = ready(w)
    sleeps = []

    async def sleep(s):
        sleeps.append(s)
    codes = iter([500, 500, 200])

    async def status(url):
        return next(codes)
    public.status = status
    asyncio.run(release.publish(
        "rel-1", releases_repo=str(w.repo), state_dir=str(w.state), data_dir=str(w.data),
        wp=wp, public=public, apply=True, now=NOW, sleep=sleep, render=fake_render))
    assert sleeps == [10, 10]
    wp.update_post.assert_not_called()


# --- unpublish ------------------------------------------------------------------------

def test_unpublish_works_with_switch_off(w):
    wp, public = ready(w)
    do_publish(w, wp, public)
    release.switch_off(str(w.data))
    assert not release.switch_state(str(w.data))
    lines = asyncio.run(release.unpublish("rel-1", data_dir=str(w.data), wp=wp, public=public))
    wp.update_post.assert_awaited_once_with("rel-1", 77, {"status": "draft"})
    assert any("not retracted" in ln for ln in lines)
    assert release.read_ledger(str(w.data))[-1]["event"] == "unpublished"


def test_unpublish_refuses_post_not_in_ledger(w):
    wp = FakeWP(FakePublic())
    with pytest.raises(Refusal, match="not in the release ledger"):
        asyncio.run(release.unpublish("rel-9", data_dir=str(w.data), wp=wp, public=FakePublic()))
    wp.update_post.assert_not_called()


def test_unpublish_still_public_reports_admin_id_and_url(w):
    wp, public = ready(w)
    do_publish(w, wp, public)
    wp.update_post = AsyncMock(return_value={})   # WordPress ignored the request
    with pytest.raises(Refusal) as exc:
        asyncio.run(release.unpublish("rel-1", data_dir=str(w.data), wp=wp, public=public))
    assert "77" in str(exc.value) and "https://blog.example.com/x/" in str(exc.value)


# --- switch, status, check ------------------------------------------------------------
