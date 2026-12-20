"""
tests/test_auto_cli_and_invariants.py

`auto` CLI (default off) and the part-1 invariants: auto code adds no sender of
publish/future, never imports the WordPress client, never calls publish_release.
"""

import re
from pathlib import Path

from click.testing import CliRunner

from blog_engine.cli import cli

PKG = Path(__file__).parent.parent / "blog_engine"
AUTO_FILES = ["core/auto_collect.py", "core/auto_draft.py", "core/auto_run.py", "core/auto_pr.py",
              "core/auto_lock.py", "core/auto_schedule.py", "cli_auto.py"]


def test_auto_is_off_by_default_and_switches(tmp_path):
    r = CliRunner()
    d = str(tmp_path / "auto")
    assert "switch: off" in r.invoke(cli, ["auto", "status", "--auto-dir", d]).output
    assert "switch: on" in r.invoke(cli, ["auto", "on", "--auto-dir", d]).output
    assert "switch: on" in r.invoke(cli, ["auto", "status", "--auto-dir", d]).output
    assert "switch: off" in r.invoke(cli, ["auto", "off", "--auto-dir", d]).output
    assert "switch: off" in r.invoke(cli, ["auto", "status", "--auto-dir", d]).output


def test_auto_run_apply_refuses_when_off_before_any_network(tmp_path):
    res = CliRunner().invoke(cli, ["auto", "run", "--apply", "--releases", str(tmp_path),
                                   "--auto-dir", str(tmp_path / "auto")])
    assert res.exit_code == 3 and "auto is off" in res.output


def test_help_lists_the_commands():
    out = CliRunner().invoke(cli, ["auto", "--help"]).output
    for c in ("run", "status", "on", "off", "publish-due"):
        assert re.search(rf"^\s+{c}\b", out, re.M)


def test_auto_code_has_no_publish_future_or_wordpress_path():
    for rel in AUTO_FILES:
        text = (PKG / rel).read_text(encoding="utf-8")
        assert "publish_release" not in text, rel
        assert not re.search(r"^\s*(?:from|import)\s+blog_engine\.(?:api|infra)", text, re.M), rel
        assert not re.search(r"['\"](?:publish|future)['\"]", text), rel
        assert "release-gate" not in text and "schedule_post" not in text, rel


def test_publish_due_reaches_wordpress_only_through_release_publish():
    text = (PKG / "core/auto_run.py").read_text(encoding="utf-8")
    assert "release.publish" in text and ".create_post(" not in text and ".update_post(" not in text


def test_auto_schedules_only_through_release_schedule():
    text = (PKG / "core/auto_schedule.py").read_text(encoding="utf-8")
    assert "release_schedule.schedule" in text and ".schedule_release(" not in text
    assert ".create_post(" not in text and ".update_post(" not in text


def test_all_new_files_stay_under_300_lines():
    for rel in AUTO_FILES + ["core/release.py", "core/release_schedule.py", "cli.py"]:
        assert len((PKG / rel).read_text(encoding="utf-8").splitlines()) <= 300, rel
