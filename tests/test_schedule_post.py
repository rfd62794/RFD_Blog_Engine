"""
tests/test_schedule_post.py

Scheduling path: the engine may schedule an approved, pushed post for a future
date, and nothing else. "publish" stays refused everywhere; the date must be at
least an hour ahead; the generic update path still refuses a scheduling status.
All WordPress calls mocked - no network.
"""

import asyncio
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import AsyncMock, Mock

import pytest

from blog_engine.api.wordpress import (
    WordPressHandler,
    ROBERT_ONLY_PUBLISH_MESSAGE,
    validate_schedule_date,
    validate_writable_status,
)
from blog_engine.infra.base_api_handler import BlogEngineHTTPError

_PKG_DIR = Path(__file__).parent.parent / "blog_engine"
_MARKER = "# scheduling-gate"


def _iso(delta: timedelta) -> str:
    when = datetime.now(timezone.utc).replace(tzinfo=None) + delta
    return when.replace(microsecond=0).isoformat()


def _handler() -> WordPressHandler:
    return WordPressHandler(Mock(), "https://blog.example.com", "user", "app-pass")


def _response(payload: dict) -> Mock:
    resp = Mock()
    resp.json = Mock(return_value=payload)
    return resp


# --- date gate -----------------------------------------------------------------

def test_date_in_the_past_refused():
    with pytest.raises(ValueError, match="immediately"):
        validate_schedule_date(_iso(timedelta(days=-1)))


def test_date_less_than_an_hour_ahead_refused():
    with pytest.raises(ValueError, match="immediately"):
        validate_schedule_date(_iso(timedelta(minutes=10)))


def test_date_two_days_ahead_accepted():
    assert isinstance(validate_schedule_date(_iso(timedelta(days=2))), datetime)


def test_garbage_date_refused():
    with pytest.raises(ValueError, match="Invalid scheduled date"):
        validate_schedule_date("next tuesday")


# --- the generic paths still refuse publish and future ------------------------------

def test_generic_status_validation_still_refuses_publish_and_future():
    for status in ("publish", "future"):
        with pytest.raises(ValueError) as exc:
            validate_writable_status(status)
        assert str(exc.value) == ROBERT_ONLY_PUBLISH_MESSAGE


def test_update_post_still_refuses_future_status():
    handler = _handler()
    handler._make_request = AsyncMock()

    with pytest.raises(ValueError) as exc:
        asyncio.run(handler.update_post("wp-1", 1, {"status": "future"}))

    assert str(exc.value) == ROBERT_ONLY_PUBLISH_MESSAGE
    handler._make_request.assert_not_called()


# --- WordPressHandler.schedule_post --------------------------------------------------

def test_schedule_post_sends_future_status_and_date():
    handler = _handler()
    when = _iso(timedelta(days=3))
    handler._make_request = AsyncMock(
        return_value=_response({"status": "future", "link": "https://blog.example.com/?p=5", "date": when})
    )

    result = asyncio.run(handler.schedule_post("dev-001", 5, when))

    kwargs = handler._make_request.call_args[1]
    assert kwargs["json"] == {"status": "future", "date": when}
    assert kwargs["url"].endswith("/wp-json/wp/v2/posts/5")
    assert result["status"] == "future"
    assert result["wp_post_id"] == 5


def test_schedule_post_refuses_near_date_without_calling_wordpress():
    handler = _handler()
    handler._make_request = AsyncMock()

    with pytest.raises(ValueError):
        asyncio.run(handler.schedule_post("dev-001", 5, _iso(timedelta(minutes=5))))

    handler._make_request.assert_not_called()


def test_schedule_post_errors_if_wordpress_did_not_schedule():
    """If WordPress answers with anything but a scheduled post, it is an error."""
    handler = _handler()
    handler._make_request = AsyncMock(
        return_value=_response({"status": "publish", "link": "https://blog.example.com/x"})
    )

    with pytest.raises(RuntimeError, match="check the post in WordPress now"):
        asyncio.run(handler.schedule_post("dev-001", 5, _iso(timedelta(days=3))))


def test_schedule_post_propagates_wordpress_rejection():
    """A Contributor-role account is rejected by WordPress; the error surfaces."""
    handler = _handler()
    handler._make_request = AsyncMock(
        side_effect=BlogEngineHTTPError(403, "rest_cannot_publish")
    )

    with pytest.raises(BlogEngineHTTPError):
        asyncio.run(handler.schedule_post("dev-001", 5, _iso(timedelta(days=3))))


# --- the scheduling marker cannot spread ------------------------------------------------

def test_scheduling_gate_marker_only_in_wordpress_handler():
    files = set()
    for path in sorted(_PKG_DIR.rglob("*.py")):
        if _MARKER in path.read_text(encoding="utf-8"):
            files.add(path.relative_to(_PKG_DIR).as_posix())
    assert files == {"api/wordpress.py"}
