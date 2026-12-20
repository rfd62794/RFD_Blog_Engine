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
from dataclasses import dataclass

from blog_engine.core.auto_pr import open_draft_pr  # noqa: F401  (re-export)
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


def _display_ref(item, private) -> str:
    """A private repo's name never reaches evidence.md: only `private-repo#N` / `@sha`."""
    if item.repo not in private:
        return item.ref
    return "private-repo" + item.ref[len(item.repo):]


def build_bundle(group, items, now, private=()) -> Bundle:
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
        ev.append(f"- [S{k}] {_display_ref(i, private)} ({i.kind}, {i.sha[:12]}): {i.title}")
        if i.body:
            ev.append(f"  body: {i.body}")
    return Bundle(f"auto-{name}-{day.isoformat()}", meta, body, "\n".join(ev) + "\n", chosen)


def name_variants(repo) -> list[str]:
    short = repo.split("/")[-1]
    base = re.sub(r"[-_ ]+", " ", short).strip()
    return sorted({short, *(base.replace(" ", s) for s in ("-", "_", " "))})
