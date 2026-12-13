"""
tests/test_release_evidence.py

Release gate: evidence checks (fetch, merge, review and merge-log rules).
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


def test_evidence_happy_path_reads_origin_main(w):
    head = w.release()
    r = w.load()
    assert r.head == head and len(r.tree) == 40
    assert r.meta["slug"] == "fixing-a-flaky-test" and r.terms == ["zorblax"]
    # working tree edits after the merge are never read
    w.write("releases/rel-1/post.html", "<p>tampered locally</p>")
    assert "tampered" not in w.load().html


def test_evidence_step1_fetch_failure_refuses(w):
    w.release()
    git(w.repo, "remote", "set-url", "origin", str(w.origin) + "-gone")
    with pytest.raises(Refusal, match="evidence 1"):
        w.load()


def test_evidence_step2_direct_push_refused(w):
    w.release(merge="none", review=None, log=False)  # branch only; now push straight to main
    git(w.repo, "checkout", "-q", "main")
    git(w.repo, "checkout", "-q", "post-rel-1", "--", "releases")
    git(w.repo, "add", "-A")
    git(w.repo, "commit", "-q", "-m", "direct")
    git(w.repo, "push", "-q", "origin", "main")
    w.review(git(w.repo, "rev-parse", "HEAD"))
    with pytest.raises(Refusal, match="evidence 2"):
        w.load()


def test_evidence_step2_squash_refused(w):
    w.release(merge="squash")
    with pytest.raises(Refusal, match="evidence 2"):
        w.load()


def test_evidence_step2_unknown_post_refused(w):
    with pytest.raises(Refusal, match="evidence 2"):
        w.load("rel-404")


def test_evidence_step3_merge_touching_other_paths_refused(w):
    w.release(extra={"README.md": "changed in the same PR\n"})
    with pytest.raises(Refusal, match="evidence 3"):
        w.load()


def test_evidence_step4_evil_merge_changing_content_refused(w):
    git(w.repo, "checkout", "-q", "-b", "post-rel-1", "main")
    w.write("releases/rel-1/meta.json", json.dumps(META))
    w.write("releases/rel-1/post.html", HTML)
    w.write("releases/rel-1/evidence.md", "e")
    git(w.repo, "add", "-A")
    git(w.repo, "commit", "-q", "-m", "add")
    head = git(w.repo, "rev-parse", "HEAD")
    git(w.repo, "checkout", "-q", "main")
    git(w.repo, "merge", "-q", "--no-ff", "--no-commit", "post-rel-1")
    w.write("releases/rel-1/post.html", "<p>swapped in the merge commit</p>")
    git(w.repo, "add", "-A")
    git(w.repo, "commit", "-q", "-m", "evil merge")
    git(w.repo, "push", "-q", "origin", "main")
    w.review(head)
    w.merge_log(head)
    with pytest.raises(Refusal, match="evidence 4"):
        w.load()


def test_evidence_step5_review_rules(w):
    head = w.release(review=None)
    with pytest.raises(Refusal, match="evidence 5"):  # no record at all
        w.load()
    w.review(head, "NEEDS_CHANGES")
    with pytest.raises(Refusal, match="evidence 5"):
        w.load()
    w.review(head, "MERGE", reviewer="human-robert")  # overwrites the file
    with pytest.raises(Refusal, match="evidence 5"):
        w.load()
    w.review(head, "MERGE", source="manual")
    with pytest.raises(Refusal, match="evidence 5"):
        w.load()
    w.review(head, "MERGE", sha="0" * 40)
    with pytest.raises(Refusal, match="evidence 5"):
        w.load()
    w.review(head, "MERGE_WITH_NITS")
    assert w.load().head == head


def test_evidence_step5_any_needs_changes_blocks(w):
    head = w.release()
    other = w.state / "reviews" / f"content-repo--other@{head}.json"
    other.write_text(json.dumps({"verdict": "NEEDS_CHANGES", "sha": head, "reviewer": "subagent-x",
                                 "source": "review-record"}))
    with pytest.raises(Refusal, match="evidence 5"):
        w.load()


def test_evidence_step5_corrupt_record_refuses(w):
    head = w.release()
    (w.state / "reviews" / f"content-repo--bad@{head}.json").write_text("{not json")
    with pytest.raises(Refusal, match="evidence 5"):
        w.load()


def test_evidence_step6_merge_log_rules(w):
    head = w.release(log=False)
    with pytest.raises(Refusal, match="evidence 6"):  # no log file
        w.load()
    w.merge_log(head, result="refused")
    with pytest.raises(Refusal, match="evidence 6"):
        w.load()
    w.merge_log(head, repo="other-repo")
    with pytest.raises(Refusal, match="evidence 6"):
        w.load()
    w.merge_log(head)
    assert w.load().head == head


def test_evidence_missing_state_dir_refuses(w):
    w.release()
    with pytest.raises(Refusal, match="state"):
        release.load_reviewed(str(w.repo), "rel-1", None)


