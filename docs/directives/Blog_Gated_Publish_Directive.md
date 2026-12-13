# Gated publish: one reviewed release goes live, and one command takes it back

## 1. Why this exists

Owner, 2026-12-12: "I approve blog publishing. Find a way that it can be handled safely by the
harness. Or by the engine I built specifically for it or both."

This replaces the 2026-09-23 rule that only the owner publishes
(`Robert_Only_Publish_Directive.md`), for one path only: the gated `release publish` command
built here. Every other engine path keeps refusing `publish` and `future`.

The split:

- **The harness gates.** A post is a pull request in a private content repo. It needs a verify
  record, an independent review verdict at the exact head commit and a gated merge
  (`agentflow review-record`, `agentflow merge`). No harness code changes.
- **The engine publishes.** It takes the content only from the merged commit, re-checks the
  evidence and the content, publishes, checks the public page, and can take it back.

Facts on `origin/main` at `a767b1f` (measured 2026-12-12):

- `blog_engine/api/wordpress.py`: `WRITABLE_WP_STATUSES = {"draft", "pending"}`; `update_post`
  and `create_post` refuse `publish` and `future`. `upload_media(path, alt)` returns a media id.
- `blog_engine/core/content_guard.py`: `check(draft) -> list[str]` reads `title`, `content`,
  `excerpt`, `categories`.
- `blog_engine/core/featured_image.py`: `render(title, category, lane, out_path)` writes a PNG.
  `blog_engine/core/lanes.py`: `lane_for(categories)`.
- `BaseAPIHandler._make_request` retries timeouts and 5xx (`max_attempts=4`). A retried create
  can make two posts.
- `tests/test_robert_only_publish.py::test_no_engine_path_sets_publish_or_future_status` greps
  `blog_engine/**/*.py` for `status="publish"` and `"status": "publish"` literals.
- `uv run pytest -q -p no:cacheprovider` -> 308 passed, Python 3.12.12.

## 2. Scope

- New `blog_engine/core/release_guard.py` (content rules, pure functions)
- New `blog_engine/core/release.py` (evidence, rate limit, switch, publish, post-check,
  unpublish, ledger)
- `blog_engine/cli.py`: command group `release`
- `blog_engine/api/wordpress.py`: one new method, `publish_release`
- `tests/test_release_guard.py`, `tests/test_release.py` (new);
  `tests/test_robert_only_publish.py` (one narrow exception)
- `README.md`, `docs/DIRECTION.md`, `.gitignore`

## 3. The work

### 3.1 Release bundle

In the content repo (path given by `--releases <repo root>`, default env `BLOG_RELEASES_REPO`):

```
releases/<post_id>/meta.json     title, slug, excerpt, categories [int], category_name, tags [int]
releases/<post_id>/post.html
releases/<post_id>/evidence.md   sources for the reviewer; never published
policy/denylist.txt              one term per line, # comments
```

### 3.2 Content rules (`release_guard.check_bundle(meta, html, evidence, terms) -> list[str]`)

Each reason names the file, rule and line. **Never print the matched text.**

- Everything `content_guard.check()` returns (call it), plus `[VERIFY`.
- `meta.json` has exactly the six keys above; `slug` matches `[a-z0-9-]+`; at least one integer
  category and three integer tags. The folder holds only the three files.
- HTML allow-list, using stdlib `html.parser`: `p h2 h3 h4 ul ol li a em strong code pre
  blockquote br hr table thead tbody tr th td`. Only attributes: `href` on `a` (must start
  `https://`) and `class="language-..."` on `code`/`pre`. Anything else is refused, including
  `img`, `script`, `iframe`, `form`, `style` and HTML comments.
- Deny terms, case-insensitive, whole word, over the title, excerpt, slug, category name, raw
  HTML, entity-unescaped HTML and tag-stripped text. **A missing file or a file with no terms is
  a failure**, not a pass.
- Built-in patterns over the same text and over `evidence.md`: access tokens (`ghp_`,
  `github_pat_`, `sk-`, `AKIA`, `AIza`, `xox`), private key blocks, `password=` / `api_key=`
  values.
- Built-in patterns over the published fields only: email addresses, US phone numbers, private
  and carrier-grade-NAT IPv4 addresses (10/8, 172.16/12, 192.168/16, 100.64/10), `*.ts.net`,
  `C:\Users\`, `/home/<name>/`.

### 3.3 Evidence (`release.load_reviewed(releases_repo, post_id, state_dir)`)

All of these, else refuse and name the one that failed. Any lookup error is a refusal.

1. `git fetch origin main` in the content repo. All bundle and policy bytes are read with
   `git show origin/main:<path>`, never from the working tree.
2. `M` = newest commit from `git log origin/main --first-parent -- releases/<post_id>`. `M` has
   exactly two parents `P1 H` (a direct push or a squash is refused).
3. `git diff --name-only P1 M` is non-empty and every path is under `releases/<post_id>/`.
4. `git rev-parse H:releases/<post_id>` equals the same tree at `origin/main`.
5. Review verdict: files `<state_dir>/reviews/<content repo folder name>--*@<H>.json`. At least
   one has `verdict` `MERGE` or `MERGE_WITH_NITS`, `source` `review-record`, `sha` = `H` and a
   `reviewer` starting `subagent-`; none has `NEEDS_CHANGES`. Shape, from a real record:

```json
{"verdict": "MERGE_WITH_NITS", "sha": "<40 hex>", "repo": "<name>", "branch": "<branch>",
 "pr": 905, "reviewer": "subagent-sonnet", "recorded_by": "<actor>", "source": "review-record",
 "reviewed_at": "2026-12-12T23:47:01+00:00"}
```

6. `<state_dir>/merge_log.jsonl` has a line with `"result": "merged"`, `"repo": "<name>"`,
   `"head": "<H>"`.

`state_dir` comes from `--state-dir`, default env `BLOG_AGENTFLOW_STATE`. No default path.

The content hash printed and logged is the git tree id from step 4 plus `H`.

### 3.4 `release publish <post_id>` (dry run unless `--apply`)

Order; the first failure stops with exit code 3:

1. Evidence (3.3), then content rules (3.2).
2. Public WordPress API, no auth (`/wp-json/wp/v2/posts`): the slug is not already public; rate
   limit of **1 post in any 24 hours and 7 in any 7 days**, counted over every public post by
   `date_gmt`, however it was published. If the API cannot be read, refuse.
3. The post id has no `published` or `attempt` line in the ledger (an unpublished one may be
   released again only from a new reviewed merge `H`).
4. Dry run: print post id, title, slug, `H`, tree id, switch state and `dry run: nothing
   written`. **No file, ledger, media or WordPress write.** Stop here.
5. `--apply` only: the switch file `data/releases/PUBLISH_ON` must exist. **Absent means off.**
6. Write an `attempt` ledger line. Render the featured image, `upload_media`, then
   `publish_release`.
7. Post-check (3.5). Write `published`, or unpublish and write `failed_check`.

`publish_release` is the only new code that sends the publish status. It posts title, content,
excerpt, slug, categories, tags and featured_media to `/wp-json/wp/v2/posts` with
`max_attempts=1`, on one payload line ending `# release-gate`. It raises unless WordPress answers
with status `publish`. After any error from it, look the slug up publicly: if the post is there,
run the post-check on it; never send the create again.

Update the grep test to allow exactly one line carrying `# release-gate`, in
`api/wordpress.py` only, and assert that only `core/release.py` calls `publish_release`.

### 3.5 Post-check

Fetch without auth, up to 3 tries 10 s apart: the public API returns the post by id with status
`publish`; the post's `link` returns 200; the normalised visible text of the title and of
`content.rendered` equals that of the bundle (unescape entities, straighten curly quotes and
dashes, collapse whitespace); and the deny terms and patterns find nothing in the rendered
title, excerpt and content. Any failure unpublishes at once and exits 4.

### 3.6 `release unpublish <post_id>`

One command, no dry run, works with the switch off. Acts only on posts in this ledger: set the
post to `draft` through the existing `update_post`, then confirm the public API no longer
returns it. Nothing is deleted. Exit non-zero and print the post's admin id and URL if it is
still public. Print one line saying syndicated copies and caches are not retracted.

### 3.7 The rest

- `release on` / `release off` create and remove the switch file. `release status` prints the
  switch state and the last ten ledger lines.
- `release check <releases dir>`: content rules on every bundle, taking `policy/denylist.txt`
  from the directory's parent. Prints `N passed, M failed`; exit 0 only when M is 0 and N is at
  least 1. This is the content repo's verify command.
- Ledger: `data/releases/ledger.jsonl`, append only. Add `data/releases/` to `.gitignore`.
- `README.md`: a short "Releasing a post" section. `docs/DIRECTION.md`: replace "never publish a
  draft Robert has not approved" with "publish only through `release publish`", and note that
  `release unpublish` may withdraw a post that gate published; all other removals stay the
  owner's.
- The review brief, in the README, for the reviewer subagent: read the rendered text of the exact
  head; check every claim against `evidence.md`; work-adjacent writing stays true but vague (no
  employer, client, coworker or internal detail, no identifying numbers); no personal or
  financial details; no security weaknesses of live systems; return CHANGES-NEEDED when unsure.

## 4. What NOT to do

- No call to real WordPress or Dev.to, in tests or by hand. Never publish, schedule or post.
- Never read or print `.env` or any credential. Tests must not load the repo `.env`.
- No scheduling, no editing of already-published posts, no images in the body, no Dev.to, no
  MCP tool for `release` in this release. Do not touch `schedule_post` or scheduling code.
- Do not loosen `validate_writable_status`, the content guard or any existing gate.
- Do not change the harness. Do not add dependencies.
- Put no real deny terms in this repo: it is public. Tests use invented names.

## 5. Verification

<!-- check: uv run pytest -q -p no:cacheprovider tests/test_release_guard.py tests/test_release.py tests/test_robert_only_publish.py -->

```
uv run python --version
uv run pytest -q -p no:cacheprovider tests/test_release_guard.py tests/test_release.py tests/test_robert_only_publish.py
uv run pytest -q -p no:cacheprovider
```

Expected: Python 3.12; 0 failed, no new skips; the full count is above 308. WordPress is mocked
with `AsyncMock`; evidence tests build temporary git repos (a bare `origin`, a `--no-ff` merge)
and a temporary state dir.

Tests must show: each content rule fails on a planted bundle and passes on a clean one, and no
reason contains the planted text; empty denylist fails; each of the six evidence steps refuses on
its own; a dry run makes no WordPress write and creates no file; switch off refuses; rate limit
refuses at the second post in 24 h and the eighth in 7 days; unreadable public API refuses;
`publish_release` sends one request on a timeout; a failed post-check calls unpublish; unpublish
works with the switch off and refuses a post id not in the ledger.

## 6. Rules

- Non-interactive run: no installs, downloads or network; read nothing outside the worktree; no
  search or memory tools. If something expected is missing, stop and write why in the Status row.
- `uv run` only, never bare `python`, never `python -c`. One command per call.
- Work only on your `directive/<slug>` branch and push that branch. Never main, never merge.
- Scratch goes under `.devin-scratch/` and stays. Keep new modules under 300 lines each.

## 7. Completion criteria

- [ ] Content rules fail closed and never echo matched text <!-- test: tests/test_release_guard.py::test_rules -->
- [ ] Only a reviewed, merged, unchanged bundle passes the evidence step <!-- test: tests/test_release.py::test_evidence -->
- [ ] Dry run is the default and writes nothing; switch off and rate limit refuse <!-- test: tests/test_release.py::test_publish_gates -->
- [ ] Failed post-check unpublishes; `unpublish` is one command <!-- test: tests/test_release.py::test_unpublish -->
- [ ] No other engine path can publish or schedule more than before
- [ ] Full suite green; branch pushed

## 8. Report

Findings first. Test counts before and after, files changed, the exact refusal messages, and
anything in section 3 that could not be built as written.

## Controller steps after merge (not part of this run)

1. In the content repo: add `releases/` and `policy/denylist.txt` (the owner supplies the names;
   vendor names are allowed in posts and do not go in it).
2. Add a verify recipe for the content repo to the live `agentflow.toml` (back it up first):
   `uv run --project <engine checkout> --no-sync rfd-blog-engine release check releases`.
3. Confirm the engine's WordPress user may publish (Author role). A 403 means stop.
4. Run one dry run, read it, then `release on`. Publish one post and check it by eye.

## Required from User

Only the list of names for `policy/denylist.txt`, after merge (controller step 1). The build run
needs nothing.

## Sandbox needs

- Exec(uv run python --version)
- Exec(uv run pytest)

Follow-ups (not in this directive): gated scheduling; updates to live posts; Dev.to copy and
retraction; images in posts.
