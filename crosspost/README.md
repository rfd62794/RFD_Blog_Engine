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
3. HTML is converted to Markdown with the standard library; Liquid openers (`{%`, `{{`) are
   wrapped in raw tags. Up to four tags are sent (letters and digits only).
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

Without `-Apply` this only prints the commands. With `-Apply` it runs them. The job is
created with `CROSSPOST_LIVE=0`. Add the key to the secret yourself (the script never
touches a secret value), run the job once and read the log line `DRY RUN: would create ...`.

## Going live

Redeploy with `-Live` (sets `CROSSPOST_LIVE=1`), or run
`gcloud run jobs update devto-crosspost --update-env-vars CROSSPOST_LIVE=1 --region <region>`.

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
