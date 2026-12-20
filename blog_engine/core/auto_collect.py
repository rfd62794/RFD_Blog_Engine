"""
blog_engine/core/auto_collect.py

Auto posts, part 2 (reconciled with docs/directives/Blog_Gated_Publish_Directive.md):
collect material for a DRAFT from an explicit allowlist of the owner's personal repos.

- Only repos written out in policy `group.repos` are read; every one must start with
  `<owner>/`, must not be a fork, and must not match a deny term (employer and
  protected repos are on the deny list). Any violation refuses the whole run.
- Only commit messages and merged-PR titles/bodies are fetched, through `gh` argument
  lists. Never diffs, files, issues or comments.
- A sha watermark ledger (data/auto/ledger.jsonl) means a sha is used once.
- Every item passes release_guard.scan_sources (deny terms, secrets, PII). A failing
  item is dropped (fail closed) and only counted: the match is never echoed.

Nothing here talks to WordPress.
"""

import json
import re
import subprocess
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path

from blog_engine.core import release_guard
from blog_engine.core.release_evidence import Refusal

LEDGER_FILE = "ledger.jsonl"
LOOKBACK_DAYS = 14
BODY_MAX = 300

_REPO = re.compile(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+")
_SKIP = re.compile(
    r"^(merge\b|queue:|bump\b|revert\b)"
    r"|^(chore|build|fix)\(deps[^)]*\)"
    r"|^(docs?|chore)(\([^)]*\))?:.*\b(status|bookkeeping|queue)\b", re.IGNORECASE)
_URL = re.compile(r"\b(?:https?://|www\.)\S+", re.IGNORECASE)
_TAG = re.compile(r"<[^>]*>")
_EMAIL = re.compile(r"\S+@\S+\.\S+")
_TOKEN = re.compile(r"\b(?:ghp_|github_pat_|sk-|AKIA|AIza|xox[abprs]-)\S*|\b[A-Fa-f0-9]{32,}\b")


@dataclass
class Item:
    repo: str
    kind: str       # "pr" | "commit"
    ref: str        # "owner/repo#12" or "owner/repo@abc1234"
    sha: str        # watermark key (full sha, or "pr:<repo>#<n>" when GitHub gives none)
    title: str
    body: str = ""


@dataclass
class Collected:
    items: list = field(default_factory=list)
    dropped: int = 0
    skipped_groups: list = field(default_factory=list)
    private_repos: list = field(default_factory=list)


def run_gh(args, cwd=None) -> str:
    r = subprocess.run(["gh", *args], capture_output=True, text=True, timeout=60, cwd=cwd)
    if r.returncode != 0:
        raise RuntimeError("gh failed")
    return r.stdout


# --- policy ------------------------------------------------------------------------

def validate_policy(policy, terms) -> None:
    """Refuse the whole run unless every repo is an explicit personal, non-denied repo."""
    if not isinstance(policy, dict) or not isinstance(policy.get("owner"), str) or not policy["owner"]:
        raise Refusal("auto policy: missing or unreadable (policy/sources.toml)")
    authors = policy.get("authors", [])
    if not isinstance(authors, list) or not all(isinstance(a, str) and a for a in authors):
        raise Refusal("auto policy: authors must be a list of account names")
    groups = policy.get("group")
    if not isinstance(groups, list) or not groups:
        raise Refusal("auto policy: no groups")
    for g in groups:
        repos = g.get("repos") if isinstance(g, dict) else None
        if not isinstance(repos, list) or not repos or not g.get("name") or not g.get("label"):
            raise Refusal("auto policy: a group needs name, label and repos")
        for repo in repos:
            if not isinstance(repo, str) or not _REPO.fullmatch(repo) or "*" in repo:
                raise Refusal("auto policy: a repo is not an explicit owner/name")
            if not repo.startswith(policy["owner"] + "/"):
                raise Refusal("auto policy: a repo is not owned by the policy owner "
                              "(work/employer repos are never read; there is no override)")
            if release_guard.scan_sources([("repo", repo)], terms):
                raise Refusal("auto policy: a repo matches the denylist (or the denylist is empty)")


def policy_authors(policy) -> set:
    """Accounts whose work may be used: policy `authors`, default just the owner."""
    names = policy.get("authors") or [policy["owner"]]
    return {n.lower() for n in names if isinstance(n, str)}


# --- text hygiene ------------------------------------------------------------------

def clean(text, limit) -> str:
    text = _TAG.sub(" ", text or "")
    for pat in (_URL, _EMAIL, _TOKEN):
        text = pat.sub(" ", text)
    return " ".join(text.split())[:limit]


def _meaningful(subject) -> bool:
    return bool(subject.strip()) and not _SKIP.search(subject.strip())


# --- collection --------------------------------------------------------------------

def _mine(record, authors) -> bool:
    """Only the owner's own account(s); a missing or foreign author is dropped (fail closed)."""
    login = (record.get("author") or {}).get("login")
    return isinstance(login, str) and login.lower() in authors


def _collect_repo(repo, since, gh, used, authors) -> list[Item]:
    """Raw items (guarded and cleaned by collect)."""
    prs = json.loads(gh(["pr", "list", "-R", repo, "--state", "merged", "--limit", "50",
                         "--json", "number,title,body,mergedAt,mergeCommit,author"]))
    commits = json.loads(gh(["api", "-X", "GET", f"repos/{repo}/commits",
                             "-f", f"since={since.strftime('%Y-%m-%dT%H:%M:%SZ')}", "-f", "per_page=100"]))
    items, pr_oids = [], set()
    for p in prs:
        oid = (p.get("mergeCommit") or {}).get("oid") or ""
        if oid:
            pr_oids.add(oid)
        merged = datetime.fromisoformat(p["mergedAt"].replace("Z", "+00:00")) if p.get("mergedAt") else None
        key = oid or f"pr:{repo}#{p['number']}"
        if (merged is None or merged < since or key in used or not _mine(p, authors)
                or not _meaningful(p.get("title", ""))):
            continue
        items.append(Item(repo, "pr", f"{repo}#{p['number']}", key,
                          p["title"], p.get("body") or ""))
    for c in commits:
        sha, message = c["sha"], c["commit"]["message"]
        subject, _, rest = message.partition("\n")
        if sha in used or sha in pr_oids or not _mine(c, authors) or not _meaningful(subject):
            continue
        items.append(Item(repo, "commit", f"{repo}@{sha[:7]}", sha, subject, rest))
    return items


def collect(policy, terms, gh, used, now) -> Collected:
    """Material from every group; a gh error skips that whole group. Items are guard-checked."""
    validate_policy(policy, terms)
    since, out = now - timedelta(days=LOOKBACK_DAYS), Collected()
    authors = policy_authors(policy)
    for g in policy["group"]:
        found = []
        try:
            for repo in g["repos"]:
                info = json.loads(gh(["api", f"repos/{repo}"]))
                if info.get("fork"):
                    raise Refusal("auto policy: a repo is a fork; refusing the whole run")
                if info.get("private"):
                    out.private_repos.append(repo)
                found += _collect_repo(repo, since, gh, used, authors)
        except Refusal:
            raise
        except Exception:
            out.skipped_groups.append(g["name"])
            continue
        for item in found:
            # Guard the RAW text first (fail closed), then cut and strip what is kept.
            if release_guard.scan_sources([("item", item.title + "\n" + item.body)], terms):
                out.dropped += 1
            else:
                item.title, item.body = clean(item.title, 200), clean(item.body, BODY_MAX)
                out.items.append(item)
    return out


# --- watermark ledger --------------------------------------------------------------

def read_ledger(data_dir) -> list[dict]:
    path = Path(data_dir) / LEDGER_FILE
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def append_ledger(data_dir, entry: dict, now) -> None:
    Path(data_dir).mkdir(parents=True, exist_ok=True)
    with open(Path(data_dir) / LEDGER_FILE, "a", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps({"ts": now.isoformat(), **entry}) + "\n")


def used_shas(data_dir) -> set:
    return {s for e in read_ledger(data_dir) if e.get("event") == "draft" for s in e.get("shas", [])}
