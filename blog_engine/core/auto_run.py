"""
blog_engine/core/auto_run.py

Auto posts, part 2: `auto run` (collect -> one draft PR per ET day), the switch and
status, and `auto publish-due` (the autopilot step of the gated path).

Invariants kept from part 1:
- exactly one sender of status 'publish' (`# release-gate` in api/wordpress.py); nothing
  here imports the WordPress client or creates `future` posts;
- publish-due only calls core.release.publish (the gate's own entry point) and only for a
  draft whose reviewed merge the gate itself accepts;
- cadence is core.release.cadence_refusal (1 per ET day, 7 per 7 days), not a copy.
"""

import json
import re
import tomllib
from datetime import timedelta
from pathlib import Path

from blog_engine.core import auto_collect, auto_draft, release, release_guard
from blog_engine.core.release_evidence import Refusal, _git

SWITCH_FILE = "AUTO_ON"


# --- switch and status (default OFF; absent file means off) ---------------------------

def switch_state(auto_dir) -> bool:
    return (Path(auto_dir) / SWITCH_FILE).exists()


def switch_on(auto_dir) -> None:
    Path(auto_dir).mkdir(parents=True, exist_ok=True)
    (Path(auto_dir) / SWITCH_FILE).write_text("on\n", encoding="utf-8")


def switch_off(auto_dir) -> None:
    (Path(auto_dir) / SWITCH_FILE).unlink(missing_ok=True)


def status_lines(auto_dir) -> list[str]:
    lines = ["switch: " + ("on" if switch_state(auto_dir) else "off")]
    return lines + [json.dumps(e) for e in auto_collect.read_ledger(auto_dir)[-10:]]


# --- policy (read only from origin/main of the content repo) ----------------------------

def load_policy(releases_repo):
    try:
        _git(releases_repo, "fetch", "-q", "origin", "main")
        policy = tomllib.loads(_git(releases_repo, "show", "origin/main:policy/sources.toml"))
        terms = release_guard.parse_terms(_git(releases_repo, "show", "origin/main:policy/denylist.txt"))
    except Exception as e:
        raise Refusal(f"auto policy: cannot read policy from origin/main ({type(e).__name__})")
    return policy, terms


def _draft_days(auto_dir):
    from datetime import datetime
    return [auto_draft.et_day(datetime.fromisoformat(e["ts"]))
            for e in auto_collect.read_ledger(auto_dir) if e.get("event") == "draft"]


# --- auto run -----------------------------------------------------------------------------

def run(*, releases_repo, auto_dir, gh, now, apply=False, open_pr=auto_draft.open_draft_pr) -> list[str]:
    if apply and not switch_state(auto_dir):
        raise Refusal(f"switch: {Path(auto_dir) / SWITCH_FILE} is absent, so auto is off")
    policy, terms = load_policy(releases_repo)
    problem = release.cadence_refusal(_draft_days(auto_dir), auto_draft.et_day(now))
    if problem:
        return ["no draft: " + problem]
    got = auto_collect.collect(policy, terms, gh, auto_collect.used_shas(auto_dir), now)
    notes = [f"skipped group (gh error): {g}" for g in got.skipped_groups]
    private = {r for r in got.private_repos}
    extra = [v for r in private for v in auto_draft.name_variants(r)]
    for g in policy["group"]:
        items = [i for i in got.items if i.repo in g["repos"]]
        if private.intersection(g["repos"]):
            items = [i for i in items if not auto_draft.identifier_like(i.title)]
        if not items:
            continue
        b = auto_draft.build_bundle(g, items, now)
        reasons = release_guard.check_bundle(b.meta, b.html, b.evidence, terms + extra, sorted(b.files))
        if reasons:     # rule names and lines only; nothing is kept and no sha is consumed
            return notes + [f"draft refused: {len(reasons)} rule(s) failed"] + reasons
        head = [f"draft: {b.post_id}", f"title: {b.meta['title']}", f"sources: {len(b.items)}"]
        if not apply:
            return notes + head + ["dry run: nothing written"]
        url = open_pr(releases_repo, b, gh)
        auto_collect.append_ledger(auto_dir, {"event": "draft", "post_id": b.post_id,
                                              "shas": [i.sha for i in b.items], "pr": url}, now)
        return notes + head + [f"pr (draft): {url}"]
    return notes + ["NO_MATERIAL"]


# --- auto publish-due: the autopilot step, through the gate ---------------------------------

_SKIPPABLE = ("evidence", "content:", "ledger:")   # this draft is not (yet) fit; try the next oldest


async def publish_due(*, releases_repo, state_dir, data_dir, auto_dir, wp, public, now,
                      publish=release.publish) -> list[str]:
    """Publish the OLDEST approved auto draft, at most once per ET day, via release.publish."""
    if not release.switch_state(data_dir):
        return ["publish-due: release switch is off; nothing done"]
    if not switch_state(auto_dir):
        return ["publish-due: auto switch is off; nothing done"]
    today = auto_draft.et_day(now)
    from datetime import datetime
    ledger = auto_collect.read_ledger(auto_dir)
    if any(e.get("event") == "publish_due" and auto_draft.et_day(datetime.fromisoformat(e["ts"])) == today
           for e in ledger):
        return ["publish-due: already ran today (ET); nothing done"]
    gate_ledger = release.read_ledger(data_dir)
    done = {e.get("post_id") for e in gate_ledger if e.get("event") in ("attempt", "published")}
    kw = dict(releases_repo=releases_repo, state_dir=state_dir, data_dir=data_dir, wp=wp,
              public=public, now=now)
    skipped = []
    for post_id in [e["post_id"] for e in ledger if e.get("event") == "draft"]:   # oldest first
        if post_id in done:
            continue
        try:
            await publish(post_id, apply=False, **kw)       # the gate's own evidence + preflight
        except Refusal as e:
            if str(e).startswith(_SKIPPABLE):
                skipped.append(f"{post_id}: {str(e).split(':')[0]} not ready")
                continue
            return skipped + [f"publish-due: gate refused: {e}"]
        auto_collect.append_ledger(auto_dir, {"event": "publish_due", "post_id": post_id}, now)
        return skipped + await publish(post_id, apply=True, **kw)
    return skipped + ["publish-due: no approved draft is due"]
