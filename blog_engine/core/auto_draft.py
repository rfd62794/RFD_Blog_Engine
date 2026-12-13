"""
blog_engine/core/auto_draft.py

Deterministic auto draft: collected items -> a release bundle (meta.json, post.html,
evidence.md) in exactly the form the release gate takes as input
(docs/directives/Blog_Gated_Publish_Directive.md section 3.1). No model, no markup from
sources (everything is escaped), citations [S#] live in evidence.md only.

A draft is a bundle on a branch of the content repo, opened as a DRAFT pull request.
It never publishes, never schedules, and sets no WordPress status at all.
"""

import html
import json
import re
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path

from blog_engine.core.release import SITE_TZ

MAX_ITEMS = 12
_IDENT = re.compile(r"`|[\\/]|\.\w{1,5}\b|\w+_\w+|[a-z]+[A-Z]\w*|[A-Z][a-z]+[A-Z]")


@dataclass
class Bundle:
    post_id: str
    meta: dict
    html: str
    evidence: str
    items: list

    @property
    def files(self) -> dict:
        return {"meta.json": json.dumps(self.meta, indent=2) + "\n", "post.html": self.html,
                "evidence.md": self.evidence}


def _slug(text) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-") or "group"


def identifier_like(text) -> bool:
    """Code-ish text (paths, file names, snake_case, CamelCase) that could name a private repo."""
    return bool(_IDENT.search(text))


def et_day(now):
    return now.astimezone(SITE_TZ).date()


def build_bundle(group, items, now) -> Bundle:
    """The ET calendar day of `now` names the post."""
    day = et_day(now)
    chosen = sorted(items, key=lambda i: (i.kind, i.ref))[:MAX_ITEMS]
    name, label, n = _slug(group["name"]), group["label"], len(chosen)
    meta = {
        "title": f"{label}: what changed on {day:%B} {day.day}, {day.year}",
        "slug": f"{name}-changes-{day.isoformat()}",
        "excerpt": f"{n} change{'s' if n != 1 else ''} shipped in {label} on {day.isoformat()}.",
        "categories": list(group["categories"]),
        "category_name": group["category_name"],
        "tags": list(group["tags"]),
    }
    lis = "\n".join(f"<li>{html.escape(i.title)}</li>" for i in chosen)
    body = f"<h2>What changed</h2>\n<ul>\n{lis}\n</ul>\n"
    ev = ["# Evidence (auto-generated, deterministic, no model)", "",
          "Every line in the post is a commit or merged-PR title from the sources below.", ""]
    for k, i in enumerate(chosen, 1):
        ev.append(f"- [S{k}] {i.ref} ({i.kind}, {i.sha[:12]}): {i.title}")
        if i.body:
            ev.append(f"  body: {i.body}")
    return Bundle(f"auto-{name}-{day.isoformat()}", meta, body, "\n".join(ev) + "\n", chosen)


def name_variants(repo) -> list[str]:
    short = repo.split("/")[-1]
    base = re.sub(r"[-_ ]+", " ", short).strip()
    return sorted({short, *(base.replace(" ", s) for s in ("-", "_", " "))})


def open_draft_pr(releases_repo, bundle: Bundle, gh) -> str:
    """Branch auto/<post_id> from origin/main in a TEMPORARY worktree; commit, push, DRAFT PR.

    Never touches the content repo's main or its working tree.
    """
    repo, branch, base = str(releases_repo), f"auto/{bundle.post_id}", f"releases/{bundle.post_id}"

    def git(*args, cwd=repo):
        r = subprocess.run(["git", "-C", str(cwd), *args], capture_output=True, text=True)
        if r.returncode != 0:
            raise RuntimeError("git " + args[0] + " failed")
        return r.stdout

    git("fetch", "-q", "origin", "main")
    with tempfile.TemporaryDirectory() as tmp:
        wt = Path(tmp) / "wt"
        git("worktree", "add", "-q", "-b", branch, str(wt), "origin/main")
        try:
            for fname, text in bundle.files.items():
                p = wt / base / fname
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text(text, encoding="utf-8", newline="\n")
            git("add", "-A", cwd=wt)
            git("-c", "commit.gpgsign=false", "commit", "-q", "-m", f"auto draft: {bundle.post_id}", cwd=wt)
            git("push", "-q", "origin", f"{branch}:{branch}", cwd=wt)
            return gh(["pr", "create", "--draft", "--base", "main", "--head", branch,
                       "--title", f"auto draft: {bundle.meta['title']}",
                       "--body", "Auto draft (deterministic, cited in evidence.md). Needs verify, "
                                 "an independent review at the exact head and a gated merge "
                                 "before `release publish`."], cwd=wt).strip()
        finally:
            subprocess.run(["git", "-C", repo, "worktree", "remove", "--force", str(wt)], capture_output=True)
            subprocess.run(["git", "-C", repo, "worktree", "prune"], capture_output=True)
            subprocess.run(["git", "-C", repo, "branch", "-D", branch], capture_output=True)
