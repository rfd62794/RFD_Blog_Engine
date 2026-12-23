# Dev.to cross-post job for Google Cloud Run

## 1. Why this exists

Approved by Robert on 2026-11-28 ("I approve all recommendations for automating Blog Posts").
WordPress publishes scheduled posts by itself; copying each one to Dev.to is still manual. A
Cloud Scheduler job already nudges WordPress every 5 minutes (`blog-wp-cron-nudge`). This
directive builds the second half: a small job that copies newly published posts to Dev.to, once
each, pointing back to the blog.

**Read first:** `blog_engine/api/devto.py` (`DevToHandler.create_article` takes `canonical_url`,
`tags` and `published`; it strips `-` and `_` from tags and keeps four).

Public WordPress data, no credential needed, real response on 2026-11-28 from
`https://blog.rfditservices.com/wp-json/wp/v2/posts?per_page=1&_fields=id,date_gmt,link,slug,title,excerpt,tags,categories,status,featured_media`:

```json
{"id":239,"date_gmt":"2026-11-24T14:00:00","slug":"how-to-enforce-tcpa-calling-hours-by-state-in-your-dialer","status":"publish","link":"https://blog.rfditservices.com/2026/11/24/how-to-enforce-tcpa-calling-hours-by-state-in-your-dialer/","title":{"rendered":"How to Enforce TCPA Calling Hours by State in Your Dialer"},"excerpt":{"rendered":"<p>Federal TCPA hours are 8 a.m. to 9 p.m. at the called party&#8217;s location. ...</p>\n"},"featured_media":238,"categories":[32],"tags":[57,88,30,89,49]}
```

Post bodies are in `content.rendered` (add `content` to `_fields`). Tag names:
`/wp-json/wp/v2/tags?include=57,88&_fields=id,name` returns `[{"id":57,"name":"compliance"},...]`.
This repository is public: no secret, account name or private detail may be committed.

## 2. Scope

New package `crosspost/` (`__main__.py`, `wordpress.py`, `devto.py`, `convert.py`,
`ledger.py`), `crosspost/Dockerfile`, `crosspost/deploy.ps1`, `crosspost/README.md`, and
`tests/test_crosspost.py`.

## 3. The work

1. Read published posts from the public API, newest first, only those with `date_gmt` on or after
   `CROSSPOST_SINCE` (required setting; the first value was `2026-11-29T00:00:00`; at go-live on 2026-12-23 it became `2026-12-23T00:00:00`, see `crosspost/README.md`). Older posts
   are never copied.
2. Skip a post that is in the ledger, or whose `link` already appears as `canonical_url` in the
   account's own articles (`GET https://dev.to/api/articles/me/all`, header `api-key`, paged).
3. Convert `content.rendered` to Markdown with the standard library (`html.parser`): headings,
   paragraphs, links, lists, emphasis, inline code, `pre` blocks, images, tables as raw HTML.
   Unescape entities. Escape Liquid openers (`{%`, `{{`) so Dev.to does not interpret them.
4. Create the article with title, converted body, up to four tags and `canonical_url` = `link`.
5. Publish only when `CROSSPOST_LIVE=1`. Without it, do a dry run: log what would be sent and
   write nothing, remote or ledger.
6. At most one article per run. Respect `Retry-After`; Dev.to allows 10 creates per 30 seconds.
7. Ledger: JSON in a Cloud Storage object (`LEDGER_URI=gs://...`), with a local-file backend for
   tests (`LEDGER_URI=file:...`). Write the ledger entry immediately after a successful create.
   Use the object generation precondition so two runs cannot both create.
8. The key comes from the `DEVTO_API_KEY` environment variable (mounted from Secret Manager).
   Never log it or any request header.
9. Exit non-zero with one clear line on any failure, so Cloud Run marks the run failed.
10. `deploy.ps1 -Project <id> -Region <r>` prints, and with `-Apply` runs, the commands for the
    Cloud Run job, a service account with only the roles it needs, the secret reference, the
    bucket, a 15-minute Scheduler trigger and a failed-run email alert. It never takes or prints a
    secret value.

### Slow roll-out of older posts (added 2026-11-28, Robert: "a slow roll-out of Older Blog Posts to Dev.To along-side the newer ones, automated")

11. `crosspost/backfill.json` is an ordered list of WordPress post ids approved for copying, plus
    `every_days` (default 3). It ships **empty**; only ids in it are ever backfilled. Older posts
    not in the list are never copied.
12. A new post (item 1) always goes first. If there is none, and at least `every_days` have passed
    since the last backfill entry in the ledger, copy the next listed id that is still published
    and not already on Dev.to. Still at most one article per run.
13. A listed id that is not publicly readable (hidden, draft, deleted) is skipped and logged.
14. A backfilled article begins with one line: "Originally published on <date> on my blog." and
    keeps `canonical_url`.
15. Tests cover: empty list copies nothing; order; spacing; new post takes priority; skipped
    hidden and already-copied ids; the opening line.

## 4. What NOT to do

- Do not change `blog_engine/`, existing tests, or any publishing gate.
- No WordPress write, no WordPress credential.
- No call to Dev.to or Google Cloud during the run or in tests. Do not run `deploy.ps1 -Apply`.
- No new dependency except what `pyproject.toml` already lists; if Cloud Storage needs one, use
  the JSON API over the existing HTTP client with the metadata-server token.
- No Medium, Hashnode, Bluesky or LinkedIn support in this directive.

## 5. Verification

```
uv run pytest -q tests/test_crosspost.py
```

Expected: all pass, none skipped. Tests use fake HTTP clients and cover: cutoff date; ledger
skip; canonical-URL skip; dry run writes nothing; one article per run; four-tag limit; conversion
of each element including Liquid escaping; a failed create leaves no ledger entry; a ledger
precondition conflict creates nothing; the key never appears in logs.

Then `uv run pytest -q` must not have more failures than the base branch.

## 6. Rules for this run

- The run is non-interactive: no installs, downloads or fetches; read nothing outside the
  worktree. Everything needed is in this file and the repository.
- Do not search for missing things; if something expected is absent, stop and write why in the
  Status row.
- Commit only on the `directive/<slug>` branch. Never commit to main, never push, never deploy.
- Create no scratch or debug files outside `.devin-scratch/`; delete nothing.

## 7. Completion criteria

- [ ] `crosspost/` implements items 1-9
- [ ] `deploy.ps1` prints a complete command list without `-Apply`
- [ ] `uv run pytest -q tests/test_crosspost.py` passes with nothing skipped
- [ ] README explains settings, dry run, going live, rollback (disable the Scheduler job) and cost

## 8. Report

Findings first (what works, what could not be proven offline), then the test output tail, then the
exact commands the controller should run to deploy in dry-run mode.
