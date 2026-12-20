"""
blog_engine/core/release_schedule.py

Gated SCHEDULING (docs/directives/Blog_Auto_Posts_Directive.md 3.4/3.5), through the same
gate as `release publish`. WordPress cron makes a `future` post live on its own, so the
gate runs at SCHEDULE time and again after the scheduled time:

- schedule: release switch + evidence (review record and merge log at the exact head) +
  content guard + slot/rate limit (future posts counted on their ET date); the only sender
  of `future` is WordPressHandler.schedule_release (its gate-tagged line), sent once.
- unschedule: returns a scheduled post to draft; works with the switch off.
- check_scheduled: after the time, verifies published scheduled posts against the ledger
  and the bundle (post-check) and withdraws any that fail; a still-future post whose text or
  date drifted is returned to draft.
"""

import asyncio
import re
import tempfile
from datetime import datetime, time, timedelta, timezone
from pathlib import Path

from blog_engine.api.wordpress import MIN_SCHEDULE_LEAD
from blog_engine.core import featured_image, release, release_guard
from blog_engine.core.lanes import lane_for
from blog_engine.core.release import (Refusal, SITE_TZ, SWITCH_FILE, _visible, _withdraw, append_ledger,
                                      read_ledger)

LEAD_DEFAULT = timedelta(hours=24)
HORIZON_DAYS = 90
DEFAULT_SLOTS = ["DAILY 14:00"]


def parse_slots(slots) -> list[time]:
    out = []
    for s in slots or DEFAULT_SLOTS:
        m = re.fullmatch(r"DAILY (\d{2}):(\d{2})", str(s))
        if not m or int(m[1]) > 23 or int(m[2]) > 59:
            raise Refusal(f"slots: {s!r} must look like 'DAILY 14:00' (UTC)")
        out.append(time(int(m[1]), int(m[2])))
    return sorted(out)


def parse_when(text) -> datetime:
    try:
        when = datetime.fromisoformat(str(text).replace("Z", "+00:00"))
    except ValueError:
        raise Refusal(f"date: {text!r} is not ISO 8601 (naive means UTC)")
    return (when.astimezone(timezone.utc) if when.tzinfo else when.replace(tzinfo=timezone.utc))


def pick_slot(slots, days, now) -> datetime:
    """The first policy slot at least 24h away on a free ET day (one post per day, 7 per 7 days)."""
    for offset in range(HORIZON_DAYS + 1):
        for t in parse_slots(slots):
            cand = datetime.combine(now.date() + timedelta(days=offset), t, tzinfo=timezone.utc)
            if cand >= now + LEAD_DEFAULT and not release.slot_refusal(days, cand.astimezone(SITE_TZ).date()):
                return cand
    raise Refusal(f"slot: no free slot within {HORIZON_DAYS} days")


def _stamp(when: datetime) -> str:
    return when.astimezone(timezone.utc).replace(tzinfo=None, microsecond=0).isoformat()


async def schedule(post_id, *, releases_repo, state_dir, data_dir, wp, public, apply=False, date=None,
                   slots=None, now=None, sleep=asyncio.sleep, render=featured_image.render) -> list[str]:
    now = now or release._now()
    if not re.fullmatch(r"[A-Za-z0-9_-]+", post_id or "") or post_id.startswith("-"):
        raise Refusal(f"post id: {post_id!r} must match [A-Za-z0-9_-]+ (and not start with -)")
    r = release.load_reviewed(releases_repo, post_id, state_dir)
    problems = release.content_problems(r)
    if problems:
        raise Refusal("content: " + "; ".join(problems))
    slug = r.meta["slug"]
    future = await release.read_future(wp)
    try:
        recent = await public.posts({"per_page": 100, "orderby": "date", "order": "desc",
                                     "_fields": "id,slug,date_gmt,status"})
        if await public.posts({"slug": slug, "_fields": "id,slug,link"}):
            raise Refusal("slug: a public post already uses this slug")
        if any(p.get("slug") == slug for p in future):
            raise Refusal("slug: a scheduled post already uses this slug")
        days = [release.post_day(p) for p in list(recent) + future]
    except Refusal:
        raise
    except Exception as e:
        raise Refusal(f"public API: cannot be read ({type(e).__name__}); refusing")
    if date is None:
        when = pick_slot(slots, days, now)
    else:
        when = parse_when(date)
        if when < now + MIN_SCHEDULE_LEAD:
            raise Refusal(f"date: {when.isoformat()} is under {MIN_SCHEDULE_LEAD} from now")
        problem = release.slot_refusal(days, when.astimezone(SITE_TZ).date())
        if problem:
            raise Refusal(problem)
    release._check_ledger(data_dir, r)
    on = release.switch_state(data_dir)
    if not apply:
        return [f"post id: {post_id}", f"title: {r.meta['title']}", f"slug: {slug}", f"head: {r.head}",
                f"scheduled for: {_stamp(when)} UTC ({when.astimezone(SITE_TZ).date()} ET)",
                "switch: " + ("on" if on else "off"), "dry run: nothing written"]
    if not on:
        raise Refusal(f"switch: {Path(data_dir) / SWITCH_FILE} is absent, so scheduling is off")

    base = {"post_id": post_id, "slug": slug, "head": r.head, "tree": r.tree, "scheduled_for": _stamp(when)}
    append_ledger(data_dir, {"event": "attempt", **base}, now)
    with tempfile.TemporaryDirectory() as tmp:
        img = str(Path(tmp) / "featured.png")
        render(r.meta["title"], r.meta["category_name"], lane_for([r.meta["category_name"]]), img)
        media = await wp.upload_media(img, r.meta["title"])
    try:
        created = await wp.schedule_release(
            post_id=post_id, title=r.meta["title"], content=r.html, excerpt=r.meta["excerpt"], slug=slug,
            categories=r.meta["categories"], tags=r.meta["tags"], featured_media=media, date=_stamp(when))
        wp_id, url = created["wp_post_id"], created.get("wp_url", "")
    except Exception as e:
        # Never send the create again: look for the post among the scheduled ones.
        try:
            found = [p for p in await wp.list_future_posts() if p.get("slug") == slug]
        except Exception:
            found = []
        if not found:
            raise Refusal(f"schedule: the request failed ({type(e).__name__}) and the post was not "
                          f"found; check WordPress before any retry (ledger keeps the attempt)")
        wp_id, url = found[0]["id"], found[0].get("link", "")

    probs = await _readback(wp, wp_id, r, base["scheduled_for"])
    if probs:
        note = await _to_draft(post_id, wp_id, url, wp)
        append_ledger(data_dir, {"event": "failed_check", "wp_post_id": wp_id, "url": url, **base}, now)
        raise Refusal("schedule read-back failed, post returned to draft: " + "; ".join(probs) + note, code=4)
    append_ledger(data_dir, {"event": "scheduled", "wp_post_id": wp_id, "url": url, **base}, now)
    return [f"scheduled: {post_id} wp_post_id={wp_id} for {base['scheduled_for']} UTC", f"head: {r.head}",
            f"tree: {r.tree}"]


async def _readback(wp, wp_id, r, stamp) -> list[str]:
    """Authenticated read of the scheduled post: status, date and text equal the bundle."""
    try:
        post = await wp.get_post(wp_id)
    except Exception:
        return ["cannot read the scheduled post back"]
    probs = []
    if post.get("status") != "future":
        probs.append("status is not future")
    if str(post.get("date_gmt", ""))[:19] != stamp:
        probs.append("scheduled date differs from the ledger")
    title = (post.get("title") or {}).get("rendered", "")
    content = (post.get("content") or {}).get("rendered", "")
    if _visible(title) != _visible(r.meta["title"]):
        probs.append("title text differs from the bundle")
    if _visible(content) != _visible(r.html):
        probs.append("content text differs from the bundle")
    return probs + release_guard.scan_sources([("content", content), ("content (text)", _visible(content))], r.terms)


async def _to_draft(post_id, wp_id, url, wp) -> str:
    try:
        await wp.update_post(post_id, wp_id, {"status": "draft"})
        if (await wp.get_post(wp_id)).get("status") == "draft":
            return ""
    except Exception:
        pass
    return f"; STILL SCHEDULED: admin id {wp_id} {url}"


def scheduled_entries(data_dir) -> dict:
    """post_id -> its latest ledger event, for posts whose latest event is `scheduled`."""
    last = {}
    for e in read_ledger(data_dir):
        if e.get("post_id"):
            last[e["post_id"]] = e
    return {k: v for k, v in last.items() if v["event"] == "scheduled"}


async def unschedule(post_id, *, data_dir, wp, all_posts=False, now=None) -> list[str]:
    """Return scheduled posts of this ledger to draft. Works with the switch off."""
    pending = scheduled_entries(data_dir)
    if all_posts:
        ids = sorted(pending)
    elif post_id in pending:
        ids = [post_id]
    else:
        raise Refusal(f"unschedule: {post_id} is not a scheduled post in the release ledger")
    out = []
    for pid in ids:
        wp_id, url = pending[pid]["wp_post_id"], pending[pid].get("url", "")
        try:
            status = (await wp.get_post(wp_id)).get("status")
        except Exception as e:
            raise Refusal(f"unschedule: cannot read {pid} ({type(e).__name__}); nothing changed")
        if status == "publish":
            raise Refusal(f"unschedule: {pid} is already public; use `release unpublish {pid}`")
        note = await _to_draft(pid, wp_id, url, wp)
        if note:
            raise Refusal(f"unschedule: {pid}{note[1:]}")
        append_ledger(data_dir, {"event": "unscheduled", "post_id": pid, "wp_post_id": wp_id, "url": url,
                                 "head": pending[pid].get("head")}, now)
        out.append(f"unscheduled: {pid} wp_post_id={wp_id} is now a draft")
    return out or ["unschedule: nothing scheduled"]


async def check_scheduled(*, releases_repo, state_dir, data_dir, wp, public, now=None,
                          sleep=asyncio.sleep) -> list[str]:
    """After the scheduled time: post-check what went live, withdraw what does not match the ledger.

    Works with the switch off and only ever withdraws. Posts of this ledger only; scheduled
    posts the gate did not create are reported, never touched.
    """
    now = now or release._now()
    out, failed = [], 0
    pending = scheduled_entries(data_dir)
    for pid, e in sorted(pending.items()):
        wp_id, url = e["wp_post_id"], e.get("url", "")
        try:
            r = release.load_reviewed(releases_repo, pid, state_dir)
            bad = release.content_problems(r)
            post = await wp.get_post(wp_id)
        except Exception as ex:
            r, bad, post = None, [f"cannot re-verify ({type(ex).__name__})"], {}
        status = post.get("status")
        if status == "publish":
            probs = bad or (r.head != e.get("head") and ["bundle head moved since scheduling"]) \
                or await release.post_check(public, wp_id, r, sleep)
            if probs:
                note = await release._withdraw(pid, wp_id, url, wp, public)
                append_ledger(data_dir, {"event": "failed_check", "post_id": pid, "wp_post_id": wp_id,
                                         "url": url, "head": e.get("head")}, now)
                out.append(f"WITHDRAWN: {pid}: " + "; ".join(probs) + note)
                failed += 1
            else:
                append_ledger(data_dir, {"event": "published", "post_id": pid, "wp_post_id": wp_id, "url": url,
                                         "head": e.get("head"), "tree": e.get("tree"), "via": "scheduled"}, now)
                out.append(f"checked: {pid} is public and matches the ledger")
        elif status == "future":
            probs = bad or await _readback(wp, wp_id, r, e["scheduled_for"])
            if probs:
                note = await _to_draft(pid, wp_id, url, wp)
                append_ledger(data_dir, {"event": "unscheduled", "post_id": pid, "wp_post_id": wp_id, "url": url,
                                         "head": e.get("head")}, now)
                out.append(f"UNSCHEDULED: {pid}: " + "; ".join(probs) + note)
                failed += 1
            else:
                out.append(f"pending: {pid} still scheduled for {e['scheduled_for']} UTC")
        else:
            append_ledger(data_dir, {"event": "unscheduled", "post_id": pid, "wp_post_id": wp_id, "url": url,
                                     "head": e.get("head")}, now)
            out.append(f"gone: {pid} is no longer scheduled (status {status!r}); ledger updated")
    known = {e["wp_post_id"] for e in read_ledger(data_dir) if e.get("wp_post_id")}
    for p in await release.read_future(wp):
        if p["id"] not in known:
            out.append(f"foreign scheduled post (not in the ledger, not touched): id={p['id']} {p.get('slug')}")
    out.append(f"check-scheduled: checked={len(pending)} withdrawn={failed}")
    return out
