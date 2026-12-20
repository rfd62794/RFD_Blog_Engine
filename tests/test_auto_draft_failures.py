"""
tests/test_auto_draft_failures.py

open_draft_pr safety and recovery (origin must be the content repo; git/gh failures are
recorded, not tracebacks; a PR step that fails after a push is recoverable), the refused-group
cap, and group isolation. git is real and local, `gh` is fake; no WordPress.
"""

import json

import pytest
from datetime import timedelta

from blog_engine.core import auto_collect, auto_draft, auto_pr, auto_run
from tests.release_support import git
from tests.test_auto_collect import NOW, POLICY, FakeGh, commit
from tests.test_auto_draft import PID, SOURCES_TOML, Prs, gh_with_material, origin_ls, push_main, run, world  # noqa: F401

URL = "https://github.com/me/content.git"


def events(world, name):
    return [e for e in auto_collect.read_ledger(world.auto) if e["event"] == name]


def apply_run(world, gh, now=NOW):
    auto_run.switch_on(world.auto)
    return auto_run.run(releases_repo=str(world.repo), auto_dir=world.auto, gh=gh, now=now, apply=True,
                        content_repo="me/content")


def test_origin_that_is_not_the_content_repo_is_refused_before_any_git_io(world):
    git(world.repo, "config", "remote.origin.url", "https://github.com/me/other.git")
    lines, runner = run(world, gh_with_material())
    assert any("draft failed: origin" in l for l in lines) and runner.created == []
    assert events(world, "draft") == [] and auto_collect.used_shas(world.auto) == set()
    assert events(world, "draft_failed")[0]["stage"] == "origin"
    assert origin_ls(world, f"auto/{PID}") == []


def test_fetch_and_push_failures_are_recorded_not_raised(world):
    items = auto_collect.collect(POLICY, ["zorblax"], gh_with_material(), set(), NOW).items
    b = auto_draft.build_bundle(POLICY["group"][0], items, NOW)
    git(world.repo, "config", "--unset", f"url.{world.origin}.insteadOf")
    with pytest.raises(auto_pr.DraftError) as e:        # a typed error, never a bare RuntimeError
        auto_pr.open_draft_pr(world.repo, b, Prs(gh_with_material()), "me/content")
    assert e.value.stage == "fetch"
    git(world.repo, "config", f"url.{world.origin}.insteadOf", URL)
    git(world.repo, "config", "url.NOPE/none.pushInsteadOf", URL)
    lines, runner = run(world, gh_with_material())
    assert any("draft failed: push" in l for l in lines) and runner.created == []
    assert [e["stage"] for e in events(world, "draft_failed")] == ["push"]
    assert events(world, "draft") == []
    assert "worktree" not in git(world.repo, "worktree", "list").replace(str(world.repo), "")


def test_pr_create_failure_after_push_is_recovered_on_the_next_run(world):
    first = Prs(gh_with_material())
    first.fail_create = 1
    out = apply_run(world, first)
    assert any("draft failed: pr" in l for l in out)
    assert origin_ls(world, f"auto/{PID}") and events(world, "draft") == []      # pushed, no PR, day not stuck
    assert auto_collect.used_shas(world.auto) == set()
    second = Prs(gh_with_material())
    out = apply_run(world, second, NOW + timedelta(days=1))
    assert any("recovered" in l for l in out) and len(second.created) == 1
    args = second.created[0][0]
    assert args[args.index("--head") + 1] == f"auto/{PID}"
    assert auto_collect.used_shas(world.auto) == {"a" * 40, "b" * 40, "c" * 40}


def test_recovery_reuses_an_existing_open_pr(world):
    first = Prs(gh_with_material())
    first.fail_create = 1
    apply_run(world, first)
    second = Prs(gh_with_material())
    second.existing = json.dumps([{"url": "https://github.example/pr/9"}])
    out = apply_run(world, second)
    assert any("pr/9" in l for l in out) and second.created == []


def test_lost_branch_abandons_the_recovery_and_collects_afresh(world):
    first = Prs(gh_with_material())
    first.fail_create = 1
    apply_run(world, first)
    git(world.repo, "push", "-q", "origin", "--delete", f"auto/{PID}")
    second = Prs(gh_with_material())
    out = apply_run(world, second)
    assert events(world, "draft_abandoned") and len(second.created) == 1
    assert any(l.startswith("draft:") for l in out)


TWO = SOURCES_TOML + """
[[group]]
name = "tools"
label = "My tools"
repos = ["me/tool-b"]
categories = [4]
category_name = "Building"
tags = [1, 2, 3]
"""


class PerRepoGh:
    def __init__(self, by_repo):
        self.by_repo = by_repo

    def __call__(self, args):
        flat = " ".join(args)
        for repo, gh in self.by_repo.items():
            if repo in flat:
                return gh(args)
        raise AssertionError(flat)


def two_groups(world):
    world.write("policy/sources.toml", TWO)
    push_main(world, "two groups")
    return PerRepoGh({"me/game-a": FakeGh(commits=[commit("a" * 40, "[VERIFY] unfinished")]),
                      "me/tool-b": FakeGh(commits=[commit("b" * 40, "Add batch export")])})


def test_a_refused_group_does_not_block_the_next_group(world):
    lines, runner = run(world, two_groups(world))
    assert any("draft refused (games)" in l for l in lines)
    assert any(l.startswith("draft: auto-tools-") for l in lines) and len(runner.created) == 1
    assert [e["group"] for e in events(world, "draft_refused")] == ["games"]
    assert auto_collect.used_shas(world.auto) == {"b" * 40}        # the refused group consumed nothing


def test_an_always_refused_group_is_paused_after_three_days(world):
    gh = two_groups(world)
    for back in (1, 2, 3):
        auto_collect.append_ledger(world.auto, {"event": "draft_refused", "group": "games", "rules": 1},
                                   NOW - timedelta(days=back))
    lines, _ = run(world, gh)
    assert any("group paused" in l and "games" in l for l in lines)
    assert not any("draft refused (games)" in l for l in lines)
    assert any(l.startswith("draft: auto-tools-") for l in lines)
