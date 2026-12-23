# Dev.to cross-post job

Copies newly published blog posts to Dev.to, once each, with `canonical_url` pointing back
to the blog. A Cloud Run job runs it every 15 minutes. It reads only the public WordPress
REST API (no credential, no writes) and creates **at most one** Dev.to article per run.

## What it does

1. New posts: published posts with `date_gmt` on or after `CROSSPOST_SINCE`, newest first.
   A post already in the ledger, or whose link is already a `canonical_url` among the
   account's own Dev.to articles, is skipped.
   If the only Dev.to article pointing at a new post is an **unpublished draft** (for
   example one made by hand ahead of the blog date), the job publishes that draft instead
   of creating a second article, so exactly one copy goes out. Canonical URLs are compared
   without a trailing slash or host case. Backfill never publishes a draft.
2. Slow roll-out: if there is no new post, and `every_days` have passed since the last
   backfill entry in the ledger, the next id in `backfill.json` that is still public and
   not yet on Dev.to is copied. It opens with
   `Originally published on <date> on my blog.` `backfill.json` ships empty
   (`{"ids": [], "every_days": 3}`); only listed ids are ever backfilled.
3. HTML is converted to Markdown with the standard library; Liquid openers (`{%`, `{{`) in
   prose are wrapped in raw tags (code is left alone: Dev.to escapes code itself). Up to four
   tags are sent (letters and digits only, 30 characters each); titles over 128 characters
   are shortened. Password-protected posts are never copied.
4. The ledger (JSON in a Cloud Storage object) is claimed with a generation precondition
   *before* the create and finalised right after, so two overlapping runs cannot both create.
   A failed create removes the claim. A leftover unfinished claim fails every run with one
   clear line until someone checks Dev.to and edits the ledger.

## Settings (environment)

| Name | Meaning |
|---|---|
| `CROSSPOST_SINCE` | Required. Older posts are never copied. Go-live value `2026-12-23T00:00:00` (posts published before go-live go through `backfill.json` instead, so switching on does not copy a month of posts in a row). |
| `CROSSPOST_LIVE` | `1` to publish. Anything else is a dry run: logs only, writes nothing. |
| `LEDGER_URI` | Required. `gs://bucket/object.json`, or `file:/path` for local tests. |
| `DEVTO_API_KEY` | Required. Mounted from Secret Manager; never logged. |
| `WP_BASE_URL` | Optional, defaults to the blog's public address. |
| `BACKFILL_FILE` | Optional path to the backfill list. |

## Deploy, dry run first

```powershell
./crosspost/deploy.ps1 -Project <project-id> -Region <region> -AlertEmail <you@example.com>
```

Without `-Apply` this only prints the commands. With `-Apply` it runs them (PowerShell 7.2+;
Cloud Shell has `pwsh`). It is safe to re-run: resources that exist are skipped. The first
`-Apply` stops before the job deploy because the secret has no key yet. Add the key yourself
(the script never touches a secret value), re-run, then run the job once and read the log
line `DRY RUN: would ...`.

## Going live

`gcloud run jobs update devto-crosspost --update-env-vars CROSSPOST_LIVE=1 --region <region>`.

A run that died between Dev.to and the ledger leaves a pending claim. The next run blocks for
10 minutes (another run may still be going), then cleans it up by itself: marked done if the
post is published on Dev.to, dropped otherwise.

Do not also run the engine's `devto_sync` / `publish_to_devto` for new posts while this job is
live: `devto_sync` only checks its own local log, so it could create a second copy. An
unpublished Dev.to draft made by `publish_to_devto` for a post newer than `CROSSPOST_SINCE`
is published by this job (that is the "one copy" rule above).

## Rollback

Pause the trigger: `gcloud scheduler jobs pause devto-crosspost-trigger --location <region>`.
Already-created Dev.to articles stay; delete them on Dev.to if wanted. Setting
`CROSSPOST_LIVE=0` returns to dry run.

## Cost

One tiny container run every 15 minutes (a few seconds each), one small JSON object, one
secret, and one scheduler job. This should stay inside the Google Cloud free tier
(Cloud Run, Scheduler's free jobs, Secret Manager's free versions); check current pricing.
Artifact Registry storage for the image may cost a few cents a month.

## Tests

`uv run pytest -q tests/test_crosspost.py` (fake HTTP clients only; no network).
