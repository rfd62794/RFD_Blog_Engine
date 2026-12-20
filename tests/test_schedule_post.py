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

    with pytest.raises(ValueError, match="release schedule"):
        asyncio.run(handler.schedule_post("dev-001", 5, _iso(timedelta(days=3))))

    handler._make_request.assert_not_called()


def test_calendar_schedule_post_refuses_and_points_at_release_publish():
    from blog_engine.tools import calendar

    with pytest.raises(ValueError, match="release schedule"):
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



def test_future_status_is_sent_only_by_the_one_gated_schedule_line():
    """Replaces 'no module sends future': exactly one future-status line, tagged release-gate:schedule."""
    found = []
    for path in sorted(_PKG_DIR.rglob("*.py")):
        for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if _MARKER in line:
                found.append(f"{path.name}:{n}: old marker")
            if "# read-only filter" in line:
                continue
            if re.search(r"['\"]status['\"]\s*:\s*['\"]future['\"]", line):
                found.append((path.name, line.rstrip().endswith("# release-gate:schedule")))
    assert found == [("wordpress.py", True)], found


def test_no_module_sends_future_or_carries_the_scheduling_marker():
    """Restored name: the old marker is gone; the only future-status line is the one gated sender."""
    offenders, gated = [], []
    for path in sorted(_PKG_DIR.rglob("*.py")):
        rel = path.relative_to(_PKG_DIR).as_posix()
        for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if _MARKER in line:
                offenders.append(f"{rel}:{n}: marker")
            if "# read-only filter" in line:
                continue
            if re.search(r"['\"]status['\"]\s*:\s*['\"]future['\"]", line):
                if line.rstrip().endswith("# release-gate:schedule"):
                    gated.append(rel)
                else:
                    offenders.append(f"{rel}:{n}: {line.strip()}")
    assert not offenders, offenders
    assert gated == ["api/wordpress.py"], gated


def test_only_release_module_calls_publish_release():
    callers = {
        p.relative_to(_PKG_DIR).as_posix()
        for p in _PKG_DIR.rglob("*.py")
        if ".publish_release(" in p.read_text(encoding="utf-8")
    }
    assert callers == {"core/release.py"}


def test_only_release_modules_call_the_gated_senders():
    def callers(name):
        return {p.relative_to(_PKG_DIR).as_posix() for p in _PKG_DIR.rglob("*.py")
                if f".{name}(" in p.read_text(encoding="utf-8")}
    assert callers("publish_release") == {"core/release.py"}
    assert callers("schedule_release") == {"core/release_schedule.py"}


# --- the gated sender and the authenticated future read ----------------------------------

def _gated_handler(payload, pages=None):
    h = _handler()
    h._make_request = AsyncMock(side_effect=[_response(p) for p in (pages or [payload])])
    return h


def _kw(date):
    return dict(post_id="p", title="t", content="c", excerpt="e", slug="s", categories=[1], tags=[2],
                featured_media=3, date=date)


def test_schedule_release_sends_future_once_and_checks_the_answer():
    date = _iso(timedelta(days=3))
    h = _gated_handler({"id": 9, "status": "future", "date_gmt": date, "link": "u"})
    out = asyncio.run(h.schedule_release(**_kw(date)))
    assert out["status"] == "future"
    call = h._make_request.await_args
    assert call.kwargs["max_attempts"] == 1 and call.kwargs["json"]["status"] == "future"
    assert call.kwargs["json"]["date_gmt"] == date and h._make_request.await_count == 1


def test_schedule_release_refuses_a_wrong_answer_and_a_near_date():
    date = _iso(timedelta(days=3))
    h = _gated_handler({"id": 9, "status": "publish", "date_gmt": date})
    with pytest.raises(RuntimeError, match="check the post"):
        asyncio.run(h.schedule_release(**_kw(date)))
    h = _gated_handler({})
    with pytest.raises(ValueError, match="immediately"):
        asyncio.run(h.schedule_release(**_kw(_iso(timedelta(minutes=5)))))
    h._make_request.assert_not_called()


def test_list_future_posts_is_authenticated_and_pages():
    page1 = [{"id": i} for i in range(100)]
    h = _gated_handler(None, pages=[page1, [{"id": 100}]])
    assert len(asyncio.run(h.list_future_posts())) == 101
    for call in h._make_request.await_args_list:
        assert call.kwargs["auth"] == ("user", "app-pass") and call.kwargs["params"]["status"] == "future"
