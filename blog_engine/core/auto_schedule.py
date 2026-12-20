"""
blog_engine/core/auto_schedule.py

`auto run --schedule`: hand merged, reviewed auto drafts to the gated schedule path
(core.release_schedule.schedule), oldest first, each into the next free ET day. This module
never talks to WordPress itself and never sends a status: every post goes through
release_schedule, which applies the release switch, the evidence, the content guard and the
slot/rate limits. `auto publish-due` stays as the publish-today fallback.
"""

from blog_engine.core import auto_collect, auto_run, release, release_schedule
from blog_engine.core.release_evidence import Refusal

_SKIPPABLE = ("evidence", "content:", "ledger:")   # this draft is not (yet) fit; try the next oldest


async def schedule_due(*, releases_repo, state_dir, data_dir, auto_dir, wp, public, now, slots=None,
                       schedule=release_schedule.schedule) -> list[str]:
    if not release.switch_state(data_dir):
        return ["schedule: release switch is off; nothing done"]
    if not auto_run.switch_state(auto_dir):
        return ["schedule: auto switch is off; nothing done"]
    done = {e.get("post_id") for e in release.read_ledger(data_dir)
            if e.get("event") in ("attempt", "published", "scheduled")}
    kw = dict(releases_repo=releases_repo, state_dir=state_dir, data_dir=data_dir, wp=wp, public=public,
              slots=slots, now=now)
    out, scheduled = [], 0
    for post_id in [e["post_id"] for e in auto_collect.read_ledger(auto_dir) if e.get("event") == "draft"]:
        if post_id in done:
            continue
        try:
            await schedule(post_id, apply=False, **kw)       # the gate's own evidence + slot preflight
        except Refusal as e:
            if str(e).startswith(_SKIPPABLE):
                out.append(f"{post_id}: {str(e).split(':')[0]} not ready")
                continue
            return out + [f"schedule: gate refused: {e}"]
        out += await schedule(post_id, apply=True, **kw)
        scheduled += 1
    return out + [f"scheduled={scheduled}" if scheduled else "schedule: no approved draft is due"]
