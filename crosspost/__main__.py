"""Entry point: `python -m crosspost`. One article per run; dry run unless CROSSPOST_LIVE=1."""
from __future__ import annotations

import json
import logging
import os
import sys
import time
from datetime import datetime, timezone

from .convert import html_to_markdown
from .devto import DevTo, normalize_url
from .errors import CrosspostError, LedgerConflict
from .ledger import open_ledger
from .wordpress import WordPress

log = logging.getLogger("crosspost")
DEFAULT_BLOG = "https://blog.rfditservices.com"
DEFAULT_BACKFILL = os.path.join(os.path.dirname(os.path.abspath(__file__)), "backfill.json")
# A pending claim older than this cannot belong to a live run (task timeout is 300 s).
STALE_CLAIM_SECONDS = 600


def normalize_since(value: str) -> str:
    """CROSSPOST_SINCE in WordPress's date_gmt form (YYYY-MM-DDTHH:MM:SS, UTC)."""
    try:
        dt = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        raise CrosspostError("CROSSPOST_SINCE must look like 2026-12-23T00:00:00") from None
    if dt.tzinfo is not None:
        dt = dt.astimezone(timezone.utc).replace(tzinfo=None)
    return dt.strftime("%Y-%m-%dT%H:%M:%S")


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _parse(ts: str) -> datetime:
    return datetime.fromisoformat(ts.replace("Z", "+00:00")).astimezone(timezone.utc) \
        if "+" in ts or ts.endswith("Z") else datetime.fromisoformat(ts).replace(tzinfo=timezone.utc)


def load_backfill(path: str) -> tuple[list[int], float]:
    if not os.path.exists(path):
        return [], 3.0
    with open(path) as fh:
        data = json.load(fh)
    return [int(i) for i in data.get("ids", [])], float(data.get("every_days", 3))


def build_body(post: dict, markdown: str, backfill: bool) -> str:
    if backfill:
        day = post["date_gmt"][:10]
        return f"Originally published on {day} on my blog.\n\n{markdown}"
    return markdown


def run(env: dict, http, now: datetime | None = None, sleep=time.sleep) -> str:
    """Do one run. Returns a one-line outcome. Raises CrosspostError on failure."""
    since = env.get("CROSSPOST_SINCE")
    if not since:
        raise CrosspostError("CROSSPOST_SINCE is required")
    since = normalize_since(since)
    live = env.get("CROSSPOST_LIVE") == "1"
    now = now or _now()
    key = env.get("DEVTO_API_KEY")
    if not key:
        raise CrosspostError("DEVTO_API_KEY is not set")
    uri = env.get("LEDGER_URI")
    if not uri:
        raise CrosspostError("LEDGER_URI is required")

    wp = WordPress(env.get("WP_BASE_URL", DEFAULT_BLOG), http)
    devto = DevTo(key, http, sleep=sleep)
    ledger = open_ledger(uri, http)
    data, generation = ledger.load()
    entries = data.setdefault("entries", [])
    remote = devto.own_articles()

    # An unfinished claim: a run is still going, or one died between Dev.to and the ledger.
    stale = []
    for e in entries:
        if e.get("status") != "pending":
            continue
        age = (now - _parse(e["created_at"])).total_seconds()
        if age < STALE_CLAIM_SECONDS:
            raise CrosspostError(
                f"ledger has an unfinished entry for post {e['wp_id']} from a run still going"
            )
        stale.append(e)
    if stale:
        for e in stale:
            art = remote.get(normalize_url(e["link"]))
            if art is not None and art["published"]:
                e.update(status="done", devto_id=art.get("id"), resolved="found on Dev.to")
                log.info("stale claim for post %s: found on Dev.to, marked done", e["wp_id"])
            else:
                entries.remove(e)
                log.info("stale claim for post %s: not on Dev.to, dropped", e["wp_id"])
        if not live:
            return "dry run: stale claims would be cleaned up; nothing written"
        ledger.save(data, generation)
        return f"cleaned up {len(stale)} stale ledger claim(s)"

    copied_ids = {e["wp_id"] for e in entries}
    copied_links = {e["link"] for e in entries}

    def on_devto(p: dict) -> dict | None:
        return remote.get(normalize_url(p["link"]))

    def done(p: dict) -> bool:
        if p["id"] in copied_ids or p["link"] in copied_links:
            return True
        art = on_devto(p)
        return art is not None and art["published"]

    # A new post may already have an unpublished Dev.to article pointing at it (a draft made
    # by hand ahead of the blog date). Publishing that draft, instead of creating a second
    # article, keeps exactly one copy on Dev.to. Backfill never publishes such a draft.
    chosen, backfill, draft = None, False, None
    for p in wp.new_posts(since):
        if done(p):
            log.info("skip post %s: already copied", p["id"])
            continue
        chosen = p
        art = on_devto(p)
        if art is not None and art.get("id") is not None:
            draft = art
        break

    if chosen is None:
        ids, every_days = load_backfill(env.get("BACKFILL_FILE", DEFAULT_BACKFILL))
        last = [e for e in entries if e.get("kind") == "backfill"]
        due = True
        if last:
            age = now - _parse(max(e["created_at"] for e in last))
            due = age.total_seconds() >= every_days * 86400
        if ids and due:
            for pid in ids:
                if pid in copied_ids:
                    continue
                p = wp.get_post(pid)
                if p is None:
                    log.info("skip listed post %s: not publicly readable", pid)
                    continue
                if done(p) or on_devto(p) is not None:
                    log.info("skip listed post %s: already on Dev.to", pid)
                    continue
                chosen, backfill = p, True
                break

    if chosen is None:
        return "nothing to copy"

    title = chosen["title"]
    body = build_body(chosen, html_to_markdown(chosen["content"]), backfill)
    tags = wp.tag_names(chosen["tag_ids"])
    kind = "backfill" if backfill else "new"
    if not live:
        if draft is not None:
            log.info("DRY RUN: would publish existing Dev.to draft %s for %r (post %s) "
                     "canonical=%s", draft["id"], title, chosen["id"], chosen["link"])
        else:
            log.info("DRY RUN: would create %s article %r (post %s) tags=%s canonical=%s",
                     kind, title, chosen["id"], tags[:4], chosen["link"])
        return "dry run: nothing written"

    # Claim the post in the ledger first (generation precondition), then create.
    entry = {"wp_id": chosen["id"], "link": chosen["link"], "kind": kind,
             "status": "pending", "created_at": now.isoformat()}
    entries.append(entry)
    generation = ledger.save(data, generation)  # LedgerConflict => nothing was created
    if draft is not None:
        entry["devto_draft"] = True
    try:
        if draft is not None:
            article = devto.publish_draft(draft["id"])
        else:
            article = devto.create(title, body, tags, chosen["link"])
    except Exception:
        entries.remove(entry)
        try:
            ledger.save(data, generation)
        except CrosspostError:
            log.error("could not remove the ledger claim for post %s", chosen["id"])
        raise
    entry.update(status="done", devto_id=article["id"], devto_url=article["url"])
    ledger.save(data, generation)
    if draft is not None:
        return f"published existing Dev.to draft for post {chosen['id']}"
    return f"created {kind} article for post {chosen['id']}"


def main(env: dict | None = None, http=None) -> int:
    logging.basicConfig(level=logging.INFO, stream=sys.stderr, format="%(levelname)s %(message)s")
    env = dict(os.environ) if env is None else env
    own_http = http is None
    if own_http:
        import httpx
        http = httpx.Client(timeout=30.0)
    try:
        log.info(run(env, http))
        return 0
    except LedgerConflict:
        log.error("FAILED: another run changed the ledger; nothing was created by this run")
        return 1
    except CrosspostError as e:
        log.error("FAILED: %s", e)
        return 1
    except Exception as e:  # never print headers or the key
        log.error("FAILED: unexpected %s", type(e).__name__)
        return 1
    finally:
        if own_http:
            http.close()


if __name__ == "__main__":
    sys.exit(main())
