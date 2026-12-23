"""
blog_engine/core/release_evidence.py

The six evidence checks of the release gate (directive section 3.3). Everything
about a release comes from `origin/main` of the private content repo, never from
its working tree. Any lookup error is a refusal naming the step that failed.
"""

import json
import subprocess
from dataclasses import dataclass
from pathlib import Path

from blog_engine.core import release_guard

_OK_VERDICTS = {"MERGE", "MERGE_WITH_NITS"}


class Refusal(Exception):
    """A gate refused. `code` is the CLI exit code."""

    def __init__(self, message, code=3):
        super().__init__(message)
        self.code = code



@dataclass
class Reviewed:
    post_id: str
    head: str
    merge: str
    tree: str
    meta: object
    html: str
    evidence: str
    terms: object
    names: list


def _git(repo, *args, text=True):
    r = subprocess.run(["git", "-C", str(repo), *args], capture_output=True)
    if r.returncode != 0:
        raise RuntimeError(r.stderr.decode("utf-8", "replace").strip() or "git failed")
    out = r.stdout.decode("utf-8")
    return out.strip() if text else out


def _step(n, what, fn):
    """Run one evidence lookup; any error is a refusal naming the step."""
    try:
        return fn()
    except Refusal:
        raise
    except Exception as e:
        raise Refusal(f"evidence {n}: {what} ({type(e).__name__})")


def load_reviewed(releases_repo, post_id, state_dir) -> Reviewed:
    """All six evidence checks; refuses naming the first that fails."""
    if not releases_repo or not state_dir:
        raise Refusal("evidence: releases repo and state dir are required "
                      "(--releases/BLOG_RELEASES_REPO, --state-dir/BLOG_AGENTFLOW_STATE)")
    repo, name, base = Path(releases_repo), Path(releases_repo).name, f"releases/{post_id}"

    _step(1, "git fetch origin main failed", lambda: _git(repo, "fetch", "-q", "origin", "main"))

    def merge_commit():
        m = _git(repo, "log", "origin/main", "--first-parent", "-n1", "--format=%H", "--", base)
        parents = _git(repo, "rev-list", "--parents", "-n1", m).split() if m else []
        if len(parents) != 3:
            raise Refusal(f"evidence 2: no two-parent merge commit for {base} on origin/main "
                          "(a direct push or a squash is refused)")
        return parents
    merge, p1, head = _step(2, "cannot find the merge commit", merge_commit)

    def diff_paths():
        paths = _git(repo, "diff", "--name-only", p1, merge).splitlines()
        if not paths or not all(p.startswith(base + "/") for p in paths):
            raise Refusal(f"evidence 3: the merge changes paths outside {base}/ (or nothing)")
    _step(3, "cannot diff the merge", diff_paths)

    def trees():
        tree = _git(repo, "rev-parse", f"{head}:{base}")
        if tree != _git(repo, "rev-parse", f"origin/main:{base}"):
            raise Refusal(f"evidence 4: {base} on origin/main differs from the reviewed head")
        return tree
    tree = _step(4, "cannot compare trees", trees)

    def reviews():
        found = []
        for p in sorted((Path(state_dir) / "reviews").glob(f"{name}--*@{head}.json")):
            found.append(json.loads(p.read_text(encoding="utf-8")))
        if any(r.get("verdict") == "NEEDS_CHANGES" for r in found):
            raise Refusal(f"evidence 5: a review of {head[:12]} says NEEDS_CHANGES")
        if not any(r.get("verdict") in _OK_VERDICTS and r.get("source") == "review-record"
                   and r.get("sha") == head and str(r.get("reviewer", "")).startswith("subagent-")
                   for r in found):
            raise Refusal(f"evidence 5: no independent MERGE review record at {head[:12]}")
    _step(5, "cannot read review records", reviews)

    def merge_log():
        text = (Path(state_dir) / "merge_log.jsonl").read_text(encoding="utf-8")
        for line in text.splitlines():
            try:
                e = json.loads(line)
            except ValueError:
                continue
            if e.get("result") == "merged" and e.get("repo") == name and e.get("head") == head:
                return
        raise Refusal(f"evidence 6: merge_log.jsonl has no merged entry for {head[:12]}")
    _step(6, "cannot read merge_log.jsonl", merge_log)

    def show(path):
        return _git(repo, "show", f"origin/main:{path}", text=False)
    try:
        meta = json.loads(show(f"{base}/meta.json"))
    except Exception:
        meta = None
    names = [Path(p).name for p in _git(repo, "ls-tree", "--name-only", "origin/main", f"{base}/").splitlines()]
    try:
        terms = release_guard.parse_terms(show("policy/denylist.txt"))
    except Exception:
        terms = None
    return Reviewed(post_id, head, merge, tree, meta, _safe(show, f"{base}/post.html"),
                    _safe(show, f"{base}/evidence.md"), terms, names)


def _safe(fn, arg):
    try:
        return fn(arg)
    except Exception:
        return ""

