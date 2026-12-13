"""
tests/test_schedule_post.py

Scheduling path: the engine may schedule an approved, pushed post for a future
date, and nothing else. "publish" stays refused everywhere; the date must be at
least an hour ahead; the generic update path still refuses a scheduling status.
All WordPress calls mocked - no network.
"""

import asyncio
import re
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


# --- scheduling is disabled: WordPress cron would publish around the release gate -----

def test_handler_schedule_post_refuses_and_never_calls_wordpress():
    handler = _handler()
    handler._make_request = AsyncMock()

    with pytest.raises(ValueError, match="release publish"):
        asyncio.run(handler.schedule_post("dev-001", 5, _iso(timedelta(days=3))))

    handler._make_request.assert_not_called()


def test_calendar_schedule_post_refuses_and_points_at_release_publish():
    from blog_engine.tools import calendar

    with pytest.raises(ValueError, match="release publish"):
        asyncio.run(calendar.schedule_post("dev-001"))


def test_calendar_schedule_post_is_not_an_mcp_tool():
    from blog_engine.tools import calendar

    registered = []
    mcp = Mock()
    mcp.tool = Mock(side_effect=lambda: (lambda fn: registered.append(fn.__name__) or fn))
    calendar.register_calendar_tools(mcp)
    assert "schedule_post" not in registered
    assert "reschedule_post" in registered


# --- no engine path can send status future ----------------------------------------------



def test_no_module_sends_future_or_carries_the_scheduling_marker():
    offenders = []
    for path in sorted(_PKG_DIR.rglob("*.py")):
        for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if _MARKER in line:
                offenders.append(f"{path.name}:{n}: marker")
            if "future" in line and re.search(r"['\"]status['\"]\s*:\s*['\"]future['\"]", line):
                offenders.append(f"{path.name}:{n}: {line.strip()}")
    assert not offenders, offenders


def test_only_release_module_calls_publish_release():
    callers = {
        p.relative_to(_PKG_DIR).as_posix()
        for p in _PKG_DIR.rglob("*.py")
        if ".publish_release(" in p.read_text(encoding="utf-8")
    }
    assert callers == {"core/release.py"}
