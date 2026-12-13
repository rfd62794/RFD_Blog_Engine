"""
blog_engine/core/auto_pr.py

The git/gh side of an auto draft: branch auto/<post_id> from origin/main in a TEMPORARY
worktree, commit the bundle, push, and open a DRAFT pull request. Never touches the content
repo's main or working tree, and never publishes anything.

Safety: `origin` must be the configured content repo before anything is fetched or pushed.
Every failure surfaces as DraftError(stage) (no traceback, no command output echoed), and a
`gh pr create` that fails after a successful push is recoverable (ensure_pr / recover_pr).
"""

import json
import re
import subprocess
import tempfile
from pathlib import Path

_REMOTE = re.compile(r"^(?:https://(?:[^@/]+@)?github\.com/|git@github\.com:|ssh://git@github\.com/)"
                     r"([\w.-]+/[\w.-]+?)(?:\.git)?/?$")
PR_BODY = ("Auto draft (deterministic, cited in evidence.md). Needs verify, an independent "
           "review at the exact head and a gated merge before `release publish`.")


class DraftError(Exception):
    def __init__(self, stage):
        super().__init__(stage)
        self.stage = stage


def _git(repo, *args, stage=None):
    r = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True)
    if r.returncode != 0:
        raise DraftError(stage or args[0])
    return r.stdout


def check_origin(repo, content_repo) -> None:
    """Refuse unless origin's own URL is the configured owner/name content repo."""
    if not isinstance(content_repo, str) or not content_repo:
        raise DraftError("origin: no content_repo configured")
    r = subprocess.run(["git", "-C", str(repo), "config", "--get", "remote.origin.url"],
                       capture_output=True, text=True)
    m = _REMOTE.match(r.stdout.strip()) if r.returncode == 0 else None
    if not m or m.group(1).lower() != content_repo.lower():
        raise DraftError("origin: is not the content repo")


def ensure_pr(repo, branch, title, gh) -> str:
    """The open PR for `branch` if one exists, else a new DRAFT PR."""
    try:
        found = json.loads(gh(["pr", "list", "--head", branch, "--state", "open", "--json", "url"], cwd=repo))
        if found:
            return found[0]["url"]
        return gh(["pr", "create", "--draft", "--base", "main", "--head", branch,
                   "--title", title, "--body", PR_BODY], cwd=repo).strip()
    except Exception:
        raise DraftError("pr")


def open_draft_pr(releases_repo, bundle, gh, content_repo=None) -> str:
    repo, branch, base = str(releases_repo), f"auto/{bundle.post_id}", f"releases/{bundle.post_id}"
    check_origin(repo, content_repo)
    _git(repo, "fetch", "-q", "origin", "main", stage="fetch")
    title = f"auto draft: {bundle.meta['title']}"
    if _git(repo, "ls-remote", "--heads", "origin", branch, stage="fetch").strip():
        return ensure_pr(repo, branch, title, gh)       # pushed by an earlier, interrupted run
    with tempfile.TemporaryDirectory() as tmp:
        wt = Path(tmp) / "wt"
        subprocess.run(["git", "-C", repo, "branch", "-D", branch], capture_output=True)
        _git(repo, "worktree", "add", "-q", "-b", branch, str(wt), "origin/main", stage="worktree")
        try:
            for fname, text in bundle.files.items():
                p = wt / base / fname
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text(text, encoding="utf-8", newline="\n")
            _git(wt, "add", "-A", stage="commit")
            _git(wt, "-c", "commit.gpgsign=false", "commit", "-q", "-m", f"auto draft: {bundle.post_id}",
                 stage="commit")
            _git(wt, "push", "-q", "origin", f"{branch}:{branch}", stage="push")
        finally:
            subprocess.run(["git", "-C", repo, "worktree", "remove", "--force", str(wt)], capture_output=True)
            subprocess.run(["git", "-C", repo, "worktree", "prune"], capture_output=True)
            subprocess.run(["git", "-C", repo, "branch", "-D", branch], capture_output=True)
    return ensure_pr(repo, branch, title, gh)


def recover_pr(releases_repo, post_id, title, gh, content_repo=None) -> str:
    """The branch was pushed but the PR step failed: open (or reuse) the PR for that branch."""
    repo, branch = str(releases_repo), f"auto/{post_id}"
    check_origin(repo, content_repo)
    _git(repo, "fetch", "-q", "origin", "main", stage="fetch")
    if not _git(repo, "ls-remote", "--heads", "origin", branch, stage="fetch").strip():
        raise DraftError("recover: branch is gone")
    return ensure_pr(repo, branch, title, gh)
