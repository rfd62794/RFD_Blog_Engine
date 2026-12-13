"""
tests/test_auto_collect.py

auto_collect: allowlisted personal repos only, titles/bodies only, sha watermark,
fail-closed item guard. `gh` is a fake; no network, no .env.
"""

import json
from datetime import datetime, timezone

import pytest

from blog_engine.core import auto_collect as ac
from blog_engine.core.release_evidence import Refusal

NOW = datetime(2026, 12, 12, 16, 0, 0, tzinfo=timezone.utc)
POLICY = {"owner": "me", "group": [{
    "name": "games", "label": "My game projects", "repos": ["me/game-a"],
    "categories": [4], "category_name": "Building", "tags": [1, 2, 3]}]}
TERMS = ["zorblax"]


class FakeGh:
    def __init__(self, commits=(), prs=(), info=None, fail=False):
        self.commits, self.prs, self.fail = list(commits), list(prs), fail
        self.info = info or {"fork": False, "private": False}
        self.calls = []

    def __call__(self, args):
        self.calls.append(list(args))
        if self.fail:
            raise RuntimeError("gh down")
        if args[:2] == ["pr", "list"]:
            return json.dumps(self.prs)
        if "commits" in " ".join(args):
            return json.dumps(self.commits)
        return json.dumps(self.info)


def commit(sha, msg, author="me"):
    return {"sha": sha, "commit": {"message": msg}, "author": {"login": author} if author else None}


def pr(n, title, body="", oid=None, merged="2026-12-12T10:00:00Z", author="me"):
    return {"author": {"login": author} if author else None, "number": n, "title": title, "body": body, "mergedAt": merged,
            "mergeCommit": {"oid": oid} if oid else None}


def collect(gh, used=(), policy=POLICY, terms=TERMS):
    return ac.collect(policy, terms, gh, set(used), NOW)


def test_policy_must_be_personal_nonempty_and_owner_prefixed():
    ac.validate_policy(POLICY, TERMS)
    for bad in (None, {}, {"owner": "me", "group": []},
                {"owner": "me", "group": [dict(POLICY["group"][0], repos=["acme/x"])]},
                {"owner": "me", "group": [dict(POLICY["group"][0], repos=["me/*"])]},
                {"owner": "me", "group": [dict(POLICY["group"][0], repos=["me/zorblax-tool"])]}):
        with pytest.raises(Refusal):
            ac.validate_policy(bad, TERMS)


def test_fork_refuses_the_whole_run():
    with pytest.raises(Refusal):
        collect(FakeGh(info={"fork": True, "private": False}))


def test_collects_commits_and_prs_and_skips_bookkeeping():
    gh = FakeGh(commits=[commit("a" * 40, "Add jump physics\n\nbody"), commit("b" * 40, "Merge pull request #3"),
                         commit("c" * 40, "Queue: X.md Approved -> In progress"),
                         commit("d" * 40, "chore(deps): bump foo from 1 to 2"),
                         commit("e" * 40, "Squashed PR change (#7)")],
                prs=[pr(7, "Add dash move", "Lets the player dash.", oid="e" * 40)])
    items = collect(gh).items
    got = sorted((i.kind, i.ref) for i in items)
    assert got == [("commit", "me/game-a@" + "a" * 7), ("pr", "me/game-a#7")]


def test_used_shas_are_never_reused():
    gh = FakeGh(commits=[commit("a" * 40, "Add jump physics")])
    assert collect(gh, used={"a" * 40}).items == []


def test_only_titles_and_bodies_are_requested():
    gh = FakeGh(commits=[commit("a" * 40, "Add x")], prs=[])
    collect(gh)
    flat = " ".join(" ".join(c) for c in gh.calls)
    for forbidden in ("diff", "files", "issues", "comments", "contents"):
        assert forbidden not in flat
    assert all(c[0] in ("api", "pr") for c in gh.calls)


def test_item_text_is_sanitized_and_cut():
    gh = FakeGh(prs=[pr(1, "Add <b>thing</b> https://x.example/y", "x" * 900, oid="f" * 40)])
    item = collect(gh).items[0]
    assert "<" not in item.title and "http" not in item.title and len(item.body) <= 300


def test_items_that_trip_the_guard_are_dropped_not_echoed(capsys):
    secret = "ghp_" + "A" * 20
    gh = FakeGh(commits=[commit("a" * 40, "rotate " + secret), commit("b" * 40, "Mention zorblax here"),
                         commit("c" * 40, "Fine change")])
    res = collect(gh)
    assert [i.sha for i in res.items] == ["c" * 40]
    assert res.dropped == 2
    assert secret not in repr(res) and "zorblax" not in repr(res)


def test_gh_error_skips_that_group_and_says_which():
    res = collect(FakeGh(fail=True))
    assert res.items == [] and res.skipped_groups == ["games"]


def test_ledger_watermark_roundtrip(tmp_path):
    assert ac.used_shas(tmp_path) == set()
    ac.append_ledger(tmp_path, {"event": "draft", "post_id": "p", "shas": ["a" * 40, "b" * 40]}, NOW)
    ac.append_ledger(tmp_path, {"event": "publish_due", "post_id": "p"}, NOW)
    assert ac.used_shas(tmp_path) == {"a" * 40, "b" * 40}


def test_only_the_owners_accounts_are_used():
    gh = FakeGh(commits=[commit("a" * 40, "Mine"), commit("b" * 40, "Theirs", author="stranger"),
                         commit("c" * 40, "Unlinked", author=None), commit("d" * 40, "Mixed case", author="ME")],
                prs=[pr(1, "Their PR", oid="e" * 40, author="stranger"),
                     pr(2, "My PR", oid="f" * 40), pr(3, "Bot PR", oid="1" * 40, author="app/dependabot")])
    assert sorted(i.title for i in collect(gh).items) == ["Mine", "Mixed case", "My PR"]


def test_policy_authors_extend_the_owner_and_must_be_strings():
    pol = dict(POLICY, authors=["me", "me-alt"])
    gh = FakeGh(commits=[commit("a" * 40, "Alt account", author="me-alt"), commit("b" * 40, "Other", author="x")])
    assert [i.title for i in collect(gh, policy=pol).items] == ["Alt account"]
    with pytest.raises(Refusal):
        ac.validate_policy(dict(POLICY, authors="me"), TERMS)
