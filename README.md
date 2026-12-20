# rfd-blog-engine

MCP server for blog post generation and publishing to WordPress and Dev.to.

## Overview

A self-contained Python MCP server that generates, stores, approves, and publishes blog posts. Runs on Nitro via stdio transport for Claude Desktop. Designed to fold into PrivyBot Phase 31 later via SSE transport on Tower.

## Installation

```bash
uv sync
```

## Configuration

Copy `.env.example` to `.env` and fill in credentials:

```bash
cp .env.example .env
```

Required credentials:
- WordPress: `WORDPRESS_URL`, `WORDPRESS_USER`, `WORDPRESS_APP_PASSWORD`
- Dev.to: `DEVTO_API_KEY`
- Model router: `GROQ_API_KEY`, `GEMINI_API_KEY`, `OPENROUTER_API_KEY`, `OLLAMA_MODEL`

## Usage

### Running the MCP server

```bash
uv run python -m blog_engine.server
```

### Claude Desktop configuration

Add to `claude_desktop_config.json`:

```json
{
  "mcpServers": {
    "rfd-blog-engine": {
      "command": "uv",
      "args": ["run", "python", "-m", "blog_engine.server"],
      "cwd": "C:/Github/rfd-blog-engine"
    }
  }
}
```

## Publishing

Robert approves a draft from the CLI — `uv run rfd-blog-engine approve <post_id>` flips it to `approved`; approval is what lets a draft reach WordPress at all, and it never publishes anything.

The engine drafts; Robert publishes. `publish_to_wordpress` pushes an approved
draft to WordPress with status `pending` (submit for review) — Robert reviews
and publishes (or schedules) it in WordPress itself. Passing `publish=True` or
a `scheduled_date` is refused, and a content guard blocks drafts that still
contain `[ROBERT: ...]` placeholders, `[TODO`/`TBD`/`lorem ipsum` markers, an
empty excerpt, or no categories.

For the guarantee to hold even if the engine is told to do the wrong thing, the
engine's WordPress user should have the **Contributor** role — WordPress then
rejects anything beyond drafts and pending-review submissions.

### Scheduling (through the gate)

Owner-approved: future posts may be scheduled, at most one per America/New_York day. WordPress
cron publishes a `future` post on its own, so scheduling goes through the SAME gate as publish and
nowhere else:

- Exactly one sender of `future`: `WordPressHandler.schedule_release` (the line tagged
  `# release-gate:schedule`), called only by `core/release_schedule.py`; exactly one sender of
  `publish`: `publish_release` (`# release-gate:publish`), called only by `core/release.py`. Both use
  `max_attempts=1` and are never retried. `schedule_post` / `calendar.schedule_post` stay refused;
  `update_post` still only accepts `draft`/`pending`. Source-scan tests enforce all of this.
- Before anything is sent: the release switch (`PUBLISH_ON`), the review record and merge log at the
  exact head, the content guard, and the cadence. `release.cadence_refusal` / `slot_refusal` count
  scheduled posts on their ET date, read with the authenticated engine client
  (`list_future_posts()`, because the public API cannot list `future` posts). An unreadable list refuses.
- The invariant: WordPress publishes the post later, unattended, which is acceptable only because the
  evidence was checked at schedule time and the post-check and unpublish path still exist. After the
  time, `release check-scheduled` verifies every post this ledger scheduled: a public one is
  post-checked against the bundle (and the head must not have moved) and withdrawn on any mismatch;
  a still-future one whose text or date drifted is returned to draft. Scheduled posts the ledger did
  not create are reported, never touched. Run it on a schedule (e.g. hourly).

```
rfd-blog-engine release schedule <post_id> [--at 2026-12-14T14:00:00] [--apply]   # default: next free policy slot
rfd-blog-engine release unschedule <post_id> | --all     # back to draft; works with the switch off
rfd-blog-engine release check-scheduled                  # exit 4 if anything was withdrawn
rfd-blog-engine auto run --schedule --apply ...          # gated schedule of merged auto drafts, then drafts
```

Slots come from `slots = ["DAILY 14:00"]` (UTC) in the content repo's `policy/sources.toml`.
`auto publish-due` remains as the publish-today fallback. Dev.to cross-posting must wait for the
post-check: a scheduled post is not retracted by unschedule once it is public.

Dev.to syndication (`publish_to_devto`, `devto_sync`) only follows a post that
is already live on WordPress; it verifies the post's status via the REST API
before creating anything on Dev.to.

### Auto drafts (stacked on the gated publish)

`auto run` turns merged changes in an explicit allowlist of the owner's personal repos
(`policy/sources.toml` in the content repo, read from `origin/main`) into ONE deterministic,
cited DRAFT pull request per America/New_York day: a `releases/<post_id>/` bundle, the exact
input `release publish` expects. It reads only commit and merged-PR titles/bodies through `gh`,
keeps a sha watermark in `data/auto/ledger.jsonl` (gitignored), runs
`release_guard.check_bundle` on every draft and fails closed. No material means no draft.
Cadence uses `release.cadence_refusal`. It never publishes, never schedules and never touches
WordPress. Default OFF (`data/auto/AUTO_ON`).

```
rfd-blog-engine auto on | off | status
rfd-blog-engine auto run --releases <repo>            # dry run
rfd-blog-engine auto run --releases <repo> --apply    # opens the draft PR
rfd-blog-engine auto run --releases <repo> --content-repo owner/name --apply   # origin must be that repo (env BLOG_CONTENT_REPO)
rfd-blog-engine auto publish-due --releases <repo> --state-dir <dir>   # daily job
```

`auto publish-due` is what a plain daily job runs: with both switches on it calls
`release.publish` for the oldest auto draft the gate itself accepts (review record and merge
log), at most once per ET day. Not ready means skipped; the gate's refusals stop it.

### Releasing a post

`release publish` is the only engine path that makes a post live. A post is a
pull request in a private content repo (`releases/<post_id>/meta.json`,
`post.html`, `evidence.md`, plus `policy/denylist.txt`). It needs a verify
record, an independent review at the exact head commit and a gated merge. The
engine then reads the content only from `origin/main`, re-checks the evidence
and the content rules, publishes, checks the public page and can take it back.

```
rfd-blog-engine release publish <post_id> --releases <repo> --state-dir <dir>          # dry run
rfd-blog-engine release on                                                              # create the switch
rfd-blog-engine release publish <post_id> --releases <repo> --state-dir <dir> --apply
rfd-blog-engine release unpublish <post_id>        # back to draft; works with the switch off
rfd-blog-engine release status | off | check <releases dir>
```

`--releases` defaults to env `BLOG_RELEASES_REPO`, `--state-dir` to
`BLOG_AGENTFLOW_STATE`. Exit 3 means a gate refused; exit 4 means the post-check
failed and the post was withdrawn. Publishing is off unless
`data/releases/PUBLISH_ON` exists, and at most 1 post per calendar day
(America/New_York) and 7 per 7 days are allowed (scheduled posts count on their
date). The post id must match `[A-Za-z0-9_-]+`. `release unpublish` does not retract syndicated copies or
caches. The gate does not touch posts it did not create, scheduled or published in
WordPress.

Review brief for the reviewer subagent: read the rendered text of the exact head
commit; check every claim against `evidence.md`; work-adjacent writing stays true
but vague (no employer, client, coworker or internal detail, no identifying
numbers); no personal or financial details; no security weaknesses of live
systems; return CHANGES-NEEDED when unsure.

## Development

### Running tests

```bash
uv run pytest -q
```

### Project structure

```
rfd-blog-engine/
├── blog_engine/
│   ├── infra/          # Database, caching, model routing, logging
│   ├── api/            # WordPress and Dev.to handlers
│   ├── core/           # Inventory, drafts, generation, publishing
│   └── tools/          # MCP tools exposed to Claude
├── data/
│   ├── inventory.yaml  # Post inventory
│   └── drafts/         # JSON draft files
├── tests/              # Test suite
└── docs/               # SDD and ADRs
```

## Documentation

See `docs/rfd_blog_engine_SDD_v0_2.md` for the complete Software Design Document.

## License

RFD IT Services Ltd. — Private project.
