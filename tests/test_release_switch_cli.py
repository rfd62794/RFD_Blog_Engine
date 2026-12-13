"""
tests/test_release_switch_cli.py

Release gate: switch, status, check and CLI.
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


def test_switch_default_off_and_toggle(tmp_path):
    d = str(tmp_path / "rel")
    assert release.switch_state(d) is False
    release.switch_on(d)
    assert release.switch_state(d) is True
    release.switch_off(d)
    assert release.switch_state(d) is False
    release.switch_off(d)  # idempotent


def test_status_lines_show_switch_and_last_ten(tmp_path):
    d = str(tmp_path / "rel")
    for i in range(12):
        release.append_ledger(d, {"event": "attempt", "post_id": f"p{i}"})
    lines = release.status_lines(d)
    assert lines[0] == "switch: off" and len(lines) == 11
    assert "p11" in lines[-1] and "p1\"" not in "".join(lines)


def test_check_dir_counts_passed_and_failed(tmp_path):
    root = tmp_path / "content"
    (root / "policy").mkdir(parents=True)
    (root / "policy" / "denylist.txt").write_text("zorblax\n")
    for pid, html in (("a", "<p>fine</p>"), ("b", "<p>zorblax</p>")):
        d = root / "releases" / pid
        d.mkdir(parents=True)
        (d / "meta.json").write_text(json.dumps(META))
        (d / "post.html").write_text(html)
        (d / "evidence.md").write_text("e")
    n_pass, n_fail, lines = release.check_dir(str(root / "releases"))
    assert (n_pass, n_fail) == (1, 1)
    assert "zorblax" not in "\n".join(lines).lower()


def test_check_dir_empty_is_not_a_pass(tmp_path):
    root = tmp_path / "content"
    (root / "releases").mkdir(parents=True)
    n_pass, n_fail, _ = release.check_dir(str(root / "releases"))
    assert n_pass == 0


def test_cli_release_check_exit_codes(tmp_path):
    from click.testing import CliRunner
    from blog_engine.cli import cli
    root = tmp_path / "content"
    (root / "policy").mkdir(parents=True)
    (root / "policy" / "denylist.txt").write_text("zorblax\n")
    d = root / "releases" / "a"
    d.mkdir(parents=True)
    (d / "meta.json").write_text(json.dumps(META))
    (d / "post.html").write_text("<p>fine</p>")
    (d / "evidence.md").write_text("e")
    ok = CliRunner().invoke(cli, ["release", "check", str(root / "releases")])
    assert ok.exit_code == 0 and "1 passed, 0 failed" in ok.output
    (d / "post.html").write_text("<p>zorblax</p>")
    bad = CliRunner().invoke(cli, ["release", "check", str(root / "releases")])
    assert bad.exit_code == 1 and "0 passed, 1 failed" in bad.output


def test_cli_release_publish_requires_state_dir_and_repo(tmp_path, monkeypatch):
    from click.testing import CliRunner
    from blog_engine.cli import cli
    monkeypatch.delenv("BLOG_RELEASES_REPO", raising=False)
    monkeypatch.delenv("BLOG_AGENTFLOW_STATE", raising=False)
    res = CliRunner().invoke(cli, ["release", "publish", "rel-1"])
    assert res.exit_code != 0

