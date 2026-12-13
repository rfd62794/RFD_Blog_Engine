"""
blog_engine/core/release.py

Gated publish (docs/directives/Blog_Gated_Publish_Directive.md): the engine's only
path that makes a post live. The content comes only from a reviewed, merged commit
of the private content repo; the evidence and the content are re-checked here; the
public page is checked afterwards; and `unpublish` takes it back.

Exit codes (CLI): 3 = a gate refused, 4 = the post-check failed (post withdrawn).
"""

import asyncio
import html as html_lib
import json
import re
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from blog_engine.core import featured_image, release_guard
from blog_engine.core.lanes import lane_for
from blog_engine.core.release_evidence import Refusal, Reviewed, load_reviewed  # noqa: F401 (re-exported)

SWITCH_FILE = "PUBLISH_ON"
LEDGER_FILE = "ledger.jsonl"
CHECK_TRIES, CHECK_WAIT = 3, 10
MAX_PER_DAY, MAX_PER_WEEK = 1, 7   # owner 2026-12-12: "Maximize one draft a day"
SITE_TZ = ZoneInfo("America/New_York")



# --- ledger and switch ------------------------------------------------------------

def _now():
    return datetime.now(timezone.utc)


def read_ledger(data_dir) -> list[dict]:
    path = Path(data_dir) / LEDGER_FILE
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def append_ledger(data_dir, entry: dict, now=None) -> None:
    Path(data_dir).mkdir(parents=True, exist_ok=True)
    entry = {"ts": (now or _now()).isoformat(), **entry}
    with open(Path(data_dir) / LEDGER_FILE, "a", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(entry) + "\n")


def switch_state(data_dir) -> bool:
    return (Path(data_dir) / SWITCH_FILE).exists()


def switch_on(data_dir) -> None:
    Path(data_dir).mkdir(parents=True, exist_ok=True)
    (Path(data_dir) / SWITCH_FILE).write_text("on\n", encoding="utf-8")


def switch_off(data_dir) -> None:
    (Path(data_dir) / SWITCH_FILE).unlink(missing_ok=True)


def status_lines(data_dir) -> list[str]:
    lines = ["switch: " + ("on" if switch_state(data_dir) else "off")]
    lines += [json.dumps(e) for e in read_ledger(data_dir)[-10:]]
    return lines



def content_problems(r: Reviewed) -> list[str]:
    return release_guard.check_bundle(r.meta, r.html, r.evidence, r.terms, r.names)


def check_dir(releases_dir) -> tuple[int, int, list[str]]:
    """`release check`: content rules on every bundle (policy/ is next to the dir)."""
    root = Path(releases_dir)
    try:
        terms = release_guard.parse_terms((root.parent / "policy" / "denylist.txt").read_text(encoding="utf-8"))
    except OSError:
        terms = None
    passed, failed, lines = 0, 0, []
    for d in sorted(p for p in root.iterdir() if p.is_dir()) if root.is_dir() else []:
        def read(n):
            return (d / n).read_text(encoding="utf-8") if (d / n).exists() else ""
        try:
            meta = json.loads(read("meta.json"))
        except ValueError:
            meta = None
        problems = release_guard.check_bundle(meta, read("post.html"), read("evidence.md"), terms,
                                              sorted(p.name for p in d.iterdir()))
        passed, failed = passed + (not problems), failed + bool(problems)
        lines += [f"{d.name}: PASS"] if not problems else [f"{d.name}: FAIL {r}" for r in problems]
    return passed, failed, lines


# --- public checks and post-check (3.4, 3.5) --------------------------------------

def _visible(markup: str) -> str:
    text = html_lib.unescape(html_lib.unescape(re.sub(r"<[^>]+>", " ", markup or "")))
    for a, b in (("‘", "'"), ("’", "'"), ("“", '"'), ("”", '"'),
                 ("–", "-"), ("—", "-"), ("…", "..."), (" ", " ")):
        text = text.replace(a, b)
    text = text.replace("--", "-")
    return " ".join(text.split())


async def _check_once(public, wp_id, r: Reviewed) -> list[str]:
    try:
        post = await public.post(wp_id)
    except Exception:
        return ["public API: cannot read the post"]
    if not post:
        return ["post is not public"]
    probs = []
    if post.get("status") != "publish":
        probs.append("public status is not publish")
    try:
        if await public.status(post.get("link", "")) != 200:
            probs.append("post link did not return 200")
    except Exception:
        probs.append("post link could not be fetched")
    title = (post.get("title") or {}).get("rendered", "")
    content = (post.get("content") or {}).get("rendered", "")
    excerpt = (post.get("excerpt") or {}).get("rendered", "")
    if _visible(title) != _visible(r.meta["title"]):
        probs.append("public title text differs from the bundle")
    if _visible(content) != _visible(r.html):
        probs.append("public content text differs from the bundle")
    sources = []
    for label, raw in (("public title", title), ("public excerpt", excerpt), ("public content", content)):
        sources += [(label, raw), (label + " (unescaped)", html_lib.unescape(raw)),
                    (label + " (text)", _visible(raw))]
    return probs + release_guard.scan_sources(sources, r.terms)


async def post_check(public, wp_id, r: Reviewed, sleep=asyncio.sleep) -> list[str]:
    probs = []
    for attempt in range(CHECK_TRIES):
        probs = await _check_once(public, wp_id, r)
        if not probs:
            return []
        if attempt < CHECK_TRIES - 1:
            await sleep(CHECK_WAIT)
    return probs


def post_day(p):
    """The site-tz calendar day a post (published or scheduled) occupies."""
    when = datetime.fromisoformat(p["date_gmt"])
    when = when if when.tzinfo else when.replace(tzinfo=timezone.utc)
    return when.astimezone(SITE_TZ).date()


async def read_future(wp) -> list:
    """Scheduled posts, read with the engine's credentials (the public API cannot list them)."""
    try:
        return list(await wp.list_future_posts())
    except Exception as e:
        raise Refusal(f"future posts: cannot be read ({type(e).__name__}); refusing")


async def _preflight(public, slug, now, future=()):
    try:
        if await public.posts({"slug": slug, "_fields": "id,slug,link"}):
            raise Refusal("slug: a public post already uses this slug")
        if any(p.get("slug") == slug for p in future):
            raise Refusal("slug: a scheduled post already uses this slug")
        recent = await public.posts({"per_page": 100, "orderby": "date", "order": "desc",
                                     "_fields": "id,slug,date_gmt,status"})
        days = [post_day(p) for p in list(recent) + list(future)]
    except Refusal:
        raise
    except Exception as e:
        raise Refusal(f"public API: cannot be read ({type(e).__name__}); refusing")
    # Counted per calendar day in the site's timezone, so a daily post that lands
    # seconds early is not refused. Scheduled (future) posts count on their date.
    problem = cadence_refusal(days, now.astimezone(SITE_TZ).date())
    if problem:
        raise Refusal(problem)


def cadence_refusal(days, today) -> str | None:
    """The one cadence rule (per site-tz calendar day and per 7 days). Also used by auto drafts."""
    if sum(d == today for d in days) >= MAX_PER_DAY:
        return (f"rate limit: a post already uses today ({today}, {SITE_TZ.key}) "
                f"(limit {MAX_PER_DAY} per day)")
    if sum(timedelta(0) <= today - d < timedelta(days=7) or d > today for d in days) >= MAX_PER_WEEK:
        return f"rate limit: {MAX_PER_WEEK} posts in the last 7 days (limit {MAX_PER_WEEK} per 7 days)"
    return None


def slot_refusal(days, target) -> str | None:
    """Cadence for a scheduled day: the day must be free and no 7-day window may exceed the cap."""
    if sum(d == target for d in days) >= MAX_PER_DAY:
        return f"rate limit: {target} ({SITE_TZ.key}) is already taken (limit {MAX_PER_DAY} per day)"
    for start in range(-6, 1):
        lo = target + timedelta(days=start)
        if sum(lo <= d < lo + timedelta(days=7) for d in days) + 1 > MAX_PER_WEEK:
            return f"rate limit: {MAX_PER_WEEK} posts in the 7 days around {target} (limit {MAX_PER_WEEK} per 7 days)"
    return None


def _check_ledger(data_dir, r: Reviewed):
    mine = [e for e in read_ledger(data_dir) if e.get("post_id") == r.post_id]
    live = [e for e in mine if e["event"] in ("attempt", "published", "scheduled", "unscheduled",
                                              "unpublished", "failed_check")]
    if (live and live[-1]["event"] in ("attempt", "published", "scheduled")) or any(
            e["event"] in ("attempt", "published", "scheduled") and e.get("head") == r.head for e in mine):
        raise Refusal("ledger: this post id was already attempted or published; an unpublished "
                      "post can be released again only from a new reviewed merge")


# --- publish (3.4) and unpublish (3.6) ----------------------------------------------

async def publish(post_id, *, releases_repo, state_dir, data_dir, wp, public, apply=False,
                  now=None, sleep=asyncio.sleep, render=featured_image.render) -> list[str]:
    now = now or _now()
    if not re.fullmatch(r"[A-Za-z0-9_-]+", post_id or "") or post_id.startswith("-"):
        raise Refusal(f"post id: {post_id!r} must match [A-Za-z0-9_-]+ (and not start with -)")
    r = load_reviewed(releases_repo, post_id, state_dir)
    problems = content_problems(r)
    if problems:
        raise Refusal("content: " + "; ".join(problems))
    slug = r.meta["slug"]
    future = await read_future(wp) if wp is not None else []
    await _preflight(public, slug, now, future)
    _check_ledger(data_dir, r)
    on = switch_state(data_dir)
    if not apply:
        return [f"post id: {post_id}", f"title: {r.meta['title']}", f"slug: {slug}",
                f"head: {r.head}", f"tree: {r.tree}", "switch: " + ("on" if on else "off"),
                "dry run: nothing written"]
    if not on:
        raise Refusal(f"switch: {Path(data_dir) / SWITCH_FILE} is absent, so publishing is off")

    base = {"post_id": post_id, "slug": slug, "head": r.head, "tree": r.tree}
    append_ledger(data_dir, {"event": "attempt", **base}, now)
    with tempfile.TemporaryDirectory() as tmp:
        img = str(Path(tmp) / "featured.png")
        render(r.meta["title"], r.meta["category_name"], lane_for([r.meta["category_name"]]), img)
        media = await wp.upload_media(img, r.meta["title"])
    try:
        created = await wp.publish_release(
            post_id=post_id, title=r.meta["title"], content=r.html, excerpt=r.meta["excerpt"],
            slug=slug, categories=r.meta["categories"], tags=r.meta["tags"], featured_media=media)
        wp_id, url = created["wp_post_id"], created.get("wp_url", "")
    except Exception as e:
        # Never send the create again: see whether WordPress made the post anyway.
        try:
            found = await public.posts({"slug": slug, "_fields": "id,slug,link"})
        except Exception:
            found = None
        if not found:
            raise Refusal(f"publish: the request failed ({type(e).__name__}) and the post was not "
                          f"found publicly; check WordPress before any retry (ledger keeps the attempt)")
        wp_id, url = found[0]["id"], found[0].get("link", "")

    probs = await post_check(public, wp_id, r, sleep)
    if probs:
        note = await _withdraw(post_id, wp_id, url, wp, public)
        append_ledger(data_dir, {"event": "failed_check", "wp_post_id": wp_id, "url": url, **base}, now)
        raise Refusal("post-check failed, post withdrawn: " + "; ".join(probs) + note, code=4)
    append_ledger(data_dir, {"event": "published", "wp_post_id": wp_id, "url": url, **base}, now)
    return [f"published: {post_id} wp_post_id={wp_id} {url}", f"head: {r.head}", f"tree: {r.tree}"]


async def _withdraw(post_id, wp_id, url, wp, public) -> str:
    """Set the post to draft and confirm it is no longer public. Returns a note on failure."""
    try:
        await wp.update_post(post_id, wp_id, {"status": "draft"})
        if not await public.post(wp_id):
            return ""
    except Exception:
        pass
    return f"; STILL PUBLIC: admin id {wp_id} {url}"


async def unpublish(post_id, *, data_dir, wp, public) -> list[str]:
    ours = [e for e in read_ledger(data_dir) if e.get("post_id") == post_id and e.get("wp_post_id")]
    if not ours:
        raise Refusal(f"unpublish: {post_id} is not in the release ledger (or has no WordPress id)")
    wp_id, url = ours[-1]["wp_post_id"], ours[-1].get("url", "")
    note = await _withdraw(post_id, wp_id, url, wp, public)
    if note:
        raise Refusal(f"unpublish: the post is still public{note[1:]}")
    append_ledger(data_dir, {"event": "unpublished", "post_id": post_id, "wp_post_id": wp_id,
                             "url": url, "head": ours[-1].get("head")})
    return [f"unpublished: {post_id} wp_post_id={wp_id} is now a draft",
            "note: syndicated copies and caches are not retracted"]
