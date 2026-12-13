"""
tests/test_publish_release.py

WordPressHandler.publish_release: the one method that sends the publish status.
WordPress is faked; no network.
"""

import asyncio
from unittest.mock import AsyncMock, Mock

import httpx
import pytest

from blog_engine.api.wordpress import WordPressHandler
from blog_engine.infra.base_api_handler import BlogEngineHTTPError

FIELDS = dict(
    post_id="rel-1", title="T", content="<p>x</p>", excerpt="e", slug="t",
    categories=[4], tags=[1, 2, 3], featured_media=9,
)


def _handler():
    return WordPressHandler(Mock(), "https://blog.example.com", "user", "app-pass")


def _resp(payload):
    r = Mock()
    r.json = Mock(return_value=payload)
    return r


def test_publish_release_sends_one_payload_with_max_attempts_one():
    h = _handler()
    h._make_request = AsyncMock(return_value=_resp(
        {"id": 7, "link": "https://blog.example.com/t/", "status": "publish", "date_gmt": "2026-12-12T10:00:00"}))
    out = asyncio.run(h.publish_release(**FIELDS))
    kwargs = h._make_request.call_args[1]
    assert h._make_request.await_count == 1
    assert kwargs["max_attempts"] == 1
    assert kwargs["url"].endswith("/wp-json/wp/v2/posts")
    assert kwargs["json"] == {
        "title": "T", "content": "<p>x</p>", "excerpt": "e", "slug": "t",
        "categories": [4], "tags": [1, 2, 3], "featured_media": 9, "status": "publish",
    }
    assert out["wp_post_id"] == 7 and out["status"] == "publish"


def test_publish_release_raises_unless_wordpress_says_publish():
    h = _handler()
    h._make_request = AsyncMock(return_value=_resp({"id": 7, "link": "x", "status": "pending"}))
    with pytest.raises(RuntimeError, match="check the post in WordPress now"):
        asyncio.run(h.publish_release(**FIELDS))


def test_publish_release_sends_a_single_request_on_timeout(monkeypatch):
    """Real retry path: a timeout must not be retried, or WordPress could make two posts."""
    calls = []

    async def fake_request(self, **kwargs):
        calls.append(kwargs)
        raise httpx.ReadTimeout("slow")

    monkeypatch.setattr(httpx.AsyncClient, "request", fake_request)
    with pytest.raises(BlogEngineHTTPError):
        asyncio.run(_handler().publish_release(**FIELDS))
    assert len(calls) == 1


def test_publish_release_sends_a_single_request_on_5xx(monkeypatch):
    calls = []

    async def fake_request(self, **kwargs):
        calls.append(kwargs)
        return httpx.Response(502, text="bad gateway")

    monkeypatch.setattr(httpx.AsyncClient, "request", fake_request)
    with pytest.raises(BlogEngineHTTPError):
        asyncio.run(_handler().publish_release(**FIELDS))
    assert len(calls) == 1
