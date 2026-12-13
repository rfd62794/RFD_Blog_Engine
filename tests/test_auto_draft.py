"""
tests/test_auto_draft.py

auto_draft / auto_run: a deterministic cited draft in the exact form the release gate
takes as input (a releases/<post_id>/ bundle in the content repo, opened as a DRAFT PR),
at most one per ET calendar day. `gh` is fake, git is real and local; no WordPress.
"""

import subprocess
from datetime import datetime, timezone

import pytest

from blog_engine.core import auto_collect, auto_draft, auto_run, release_guard
from blog_engine.core.release_evidence import Refusal
from tests.release_support import World, git
from tests.test_auto_collect import FakeGh, NOW, POLICY, commit, pr

SOURCES_TOML = """owner = "me"
[[group]]
name = "games"
label = "My game projects"
repos = ["me/game-a"]
categories = [4]
category_name = "Building"
tags = [1, 2, 3]
"""
PID = "auto-games-2026-12-12"


class Prs:
    """Fake `gh pr create`, plus the normal FakeGh reads."""

    def __init__(self, gh):
        self.gh, self.created = gh, []

    existing, fail_create = "[]", 0

    def __call__(self, args, cwd=None):
        if args[:2] == ["pr", "create"]:
            if self.fail_create:
                self.fail_create -= 1
                raise RuntimeError("gh failed")
            self.created.append((list(args), cwd))
            return "https://github.example/pr/1\n"
        if args[:2] == ["pr", "list"] and "--head" in args:
            return self.existing
        return self.gh(args)


def push_main(w, msg):
    git(w.repo, "add", "-A")
    git(w.repo, "commit", "-q", "-m", msg)
    git(w.repo, "push", "-q", "origin", "main")


@pytest.fixture
def world(tmp_path):
    w = World(tmp_path)
    w.write("policy/sources.toml", SOURCES_TOML)
    push_main(w, "policy")
    w.auto = tmp_path / "auto"
    git(w.repo, "config", "remote.origin.url", "https://github.com/me/content.git")   # what origin "is"
    git(w.repo, "config", f"url.{w.origin}.insteadOf", "https://github.com/me/content.git")
    return w


def gh_with_material():
    return FakeGh(commits=[commit("a" * 40, "Add jump physics"), commit("b" * 40, "Fix save slot bug")],
                  prs=[pr(7, "Add dash move", "Lets the player dash.", oid="c" * 40)])


def run(world, gh, now=NOW, apply=True, on=True):
    if on:
        auto_run.switch_on(world.auto)
    runner = Prs(gh)
    out = auto_run.run(releases_repo=str(world.repo), auto_dir=world.auto, gh=runner, now=now, apply=apply,
                       content_repo="me/content")
    return out, runner


def origin_ls(world, ref, path=None):
    args = ["git", "-C", str(world.origin), "ls-tree", "-r", "--name-only", ref] + ([path] if path else [])
    return subprocess.run(args, capture_output=True, text=True).stdout.split()


def test_bundle_is_deterministic_cited_and_passes_the_gate_rules():
    items = auto_collect.collect(POLICY, ["zorblax"], gh_with_material(), set(), NOW).items
    a = auto_draft.build_bundle(POLICY["group"][0], items, NOW)
    b = auto_draft.build_bundle(POLICY["group"][0], list(reversed(items)), NOW)
    assert a == b
    assert a.post_id == PID and set(a.meta) == release_guard.META_KEYS
    assert "[S1]" in a.evidence and "me/game-a#7" in a.evidence and "me/game-a@" + "a" * 7 in a.evidence
    assert release_guard.check_bundle(a.meta, a.html, a.evidence, ["zorblax"], sorted(a.files)) == []


def test_html_is_escaped():
    items = [auto_collect.Item("me/g", "commit", "me/g@1", "1" * 40, "Use a < b && <em>c</em>")]
    b = auto_draft.build_bundle(POLICY["group"][0], items, NOW)
    assert "&lt;" in b.html and "<em>c" not in b.html


def test_apply_opens_a_draft_pr_with_exactly_the_gate_input_and_consumes_shas(world):
    lines, runner = run(world, gh_with_material())
    assert any(l.startswith(f"draft: {PID}") for l in lines)
    (args, _), = runner.created
    assert "--draft" in args and args[args.index("--head") + 1] == f"auto/{PID}"
    got = origin_ls(world, f"auto/{PID}", f"releases/{PID}/")
    assert sorted(n.split("/")[-1] for n in got) == ["evidence.md", "meta.json", "post.html"]
    assert not any(n.startswith("releases/") for n in origin_ls(world, "main"))
    assert not (world.repo / "releases").exists() and git(world.repo, "status", "--porcelain") == ""
    assert auto_collect.used_shas(world.auto) == {"a" * 40, "b" * 40, "c" * 40}
    assert "worktree" not in git(world.repo, "worktree", "list").replace(str(world.repo), "")


def test_no_material_means_no_draft(world):
    lines, runner = run(world, FakeGh())
    assert lines == ["NO_MATERIAL"] and runner.created == []
    assert auto_collect.read_ledger(world.auto) == []


def test_one_draft_per_et_day_and_material_is_never_reused(world):
    run(world, gh_with_material())
    lines, runner = run(world, gh_with_material(), now=NOW.replace(hour=23))   # still Dec 12 in ET
    assert lines[0].startswith("no draft: rate limit") and runner.created == []
    lines, _ = run(world, gh_with_material(), now=NOW.replace(day=13))
    assert lines == ["NO_MATERIAL"]


def test_et_day_boundary_not_utc(world):
    run(world, gh_with_material(), now=datetime(2026, 12, 13, 2, 0, tzinfo=timezone.utc))
    lines, _ = run(world, FakeGh(commits=[commit("d" * 40, "More")]),
                   now=datetime(2026, 12, 13, 4, 0, tzinfo=timezone.utc))
    assert lines[0].startswith("no draft: rate limit")


def test_default_off_and_dry_run_writes_nothing(world):
    with pytest.raises(Refusal, match="switch"):
        run(world, gh_with_material(), on=False)
    lines, runner = run(world, gh_with_material(), apply=False)
    assert lines[-1] == "dry run: nothing written" and runner.created == []
    assert auto_collect.read_ledger(world.auto) == []


def test_failing_bundle_keeps_nothing_and_consumes_nothing(world):
    world.write("policy/denylist.txt", "zorblax\nDash\n")
    push_main(world, "terms")
    gh = FakeGh(prs=[pr(7, "Ship Dash", oid="c" * 40)])
    lines, runner = run(world, gh)
    assert lines == ["NO_MATERIAL"] and runner.created == []     # the only item was dropped by the guard
    assert auto_collect.read_ledger(world.auto) == []


def test_private_group_drops_identifier_like_titles(world):
    gh = gh_with_material()
    gh.info = {"fork": False, "private": True}
    gh.commits.append(commit("e" * 40, "Refactor save_manager.rs"))
    lines, runner = run(world, gh)
    assert "e" * 40 not in auto_collect.used_shas(world.auto)
    assert "game-a" not in "".join(lines) and len(runner.created) == 1


def test_foreign_policy_refuses(world):
    world.write("policy/sources.toml", SOURCES_TOML.replace("me/game-a", "acme/dialer"))
    push_main(world, "bad")
    with pytest.raises(Refusal):
        run(world, gh_with_material())


def test_status_lines(world):
    run(world, gh_with_material())
    text = "\n".join(auto_run.status_lines(world.auto))
    assert "switch: on" in text and PID in text


def test_et_day_across_dst_changes():
    from datetime import date
    utc = lambda *a: datetime(*a, tzinfo=timezone.utc)      # noqa: E731
    # spring forward, Sun 2026-03-08: EST (UTC-5) until 07:00 UTC, then EDT (UTC-4)
    assert auto_draft.et_day(utc(2026, 3, 8, 4, 59)) == date(2026, 3, 7)
    assert auto_draft.et_day(utc(2026, 3, 8, 5, 0)) == date(2026, 3, 8)
    assert auto_draft.et_day(utc(2026, 3, 9, 3, 59)) == date(2026, 3, 8)      # 23:59 EDT
    assert auto_draft.et_day(utc(2026, 3, 9, 4, 0)) == date(2026, 3, 9)       # 00:00 EDT
    # fall back, Sun 2026-11-01: EDT until 06:00 UTC, then EST
    assert auto_draft.et_day(utc(2026, 11, 1, 3, 59)) == date(2026, 10, 31)
    assert auto_draft.et_day(utc(2026, 11, 1, 4, 0)) == date(2026, 11, 1)
    assert auto_draft.et_day(utc(2026, 11, 1, 5, 30)) == date(2026, 11, 1)    # 01:30 EDT
    assert auto_draft.et_day(utc(2026, 11, 1, 6, 30)) == date(2026, 11, 1)    # 01:30 EST (repeated hour)
    assert auto_draft.et_day(utc(2026, 11, 2, 4, 59)) == date(2026, 11, 1)    # 23:59 EST
    assert auto_draft.et_day(utc(2026, 11, 2, 5, 0)) == date(2026, 11, 2)


def test_private_repo_names_stay_out_of_evidence_and_evidence_is_deny_scanned():
    items = [auto_collect.Item("me/secret-proj", "pr", "me/secret-proj#4", "p" * 40, "Faster saves")]
    b = auto_draft.build_bundle(POLICY["group"][0], items, NOW, private={"me/secret-proj"})
    assert "secret-proj" not in b.evidence and "private-repo#4" in b.evidence
    leaky = auto_draft.build_bundle(POLICY["group"][0], items, NOW)
    reasons = release_guard.check_bundle(leaky.meta, leaky.html, leaky.evidence, ["secret-proj"],
                                         sorted(leaky.files))
    assert any(r.startswith("evidence.md") and "deny term" in r for r in reasons)
    assert release_guard.check_bundle(b.meta, b.html, b.evidence, ["secret-proj"], sorted(b.files)) == []
