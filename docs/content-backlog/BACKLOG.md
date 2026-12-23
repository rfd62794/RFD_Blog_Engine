# Blog content backlog (2026-10-08)

Built for Robert Dugger, RFD IT Services. Mined read-only from the git logs and docs of AgentFlow, RFDGameStudio, RFD_YT_Engine, RFD_Memory_MCP, RFD_Model_Router, SyncBusMCP, Portfolio and PhantomArbiter, plus this repo's ROADMAP, DIRECTION, content-ladder proposal and daily-draft-loop spec. Nothing here is published; every item is `idea` until Robert approves a draft.

## How to read this

- **Lane.** `dev` = dev-identity (build-in-public, RFD Content Frame). `client` = client search-intent (how-to, answers a query an operations manager or small-business owner types). The two lanes have opposite structures; do not mix them in one post.
- **Evidence.** A commit hash or doc path inside the named repo. If the cell says `none in repos`, the post needs Robert's own experience and cannot be drafted from the repos.
- **Difficulty.** S = one sitting from the cited evidence. M = needs a re-check of live state. L = needs Robert's input or a new measurement.
- **Guardrails for every post.** No employer, client or employer-tool names. Run the NCA boundary check before any client-lane post that touches contact-center operations. No personal finances, keys, IPs or credentials. Claims trace to evidence or carry `[VERIFY]`.
- **Drafted already:** items 1, 2, 3, 5 and 13 to 20 have full first drafts in `drafts/` (see the end).

## Series: How I use AI to be maximally productive (8 posts)

| # | Working title | Lane | Target keyword | Search intent | Source repo / evidence | Diff | Status |
|---|---|---|---|---|---|---|---|
| 1 | How I run AI coding agents through a directive queue | dev | ai coding agent task queue | Informational: how do people organise several agents without babysitting them | AgentFlow `docs/QUEUE.md`, `Portfolio/STATUS.md` (2026-10-06 board), RFD_Memory_MCP queue log 2026-10-03 (`11a0ca7` to `c599fb4`) | S | idea |
| 2 | Free models first: how I route AI work by cost | dev | ai model routing by cost | Informational: how to cut LLM spend without losing quality | AgentFlow `docs/LANES.md`, `docs/free-agent.md`, commit `c69f15ba8`; RFD_Model_Router `docs/AUDIT.md` | S | idea |
| 3 | Letting a bot play my game before I do | dev | automated playtesting browser game | How-to: test a web game without a QA team | RFDGameStudio `docs/superpowers/specs/2026-10-04-automated-playtesting.md`, commits `99b15571`, `52d0ec40`, `686d6c6f` | M | idea |
| 4 | How I edit YouTube Shorts with FFmpeg and a YAML file | dev | ffmpeg automate youtube shorts | How-to: scripted vertical video assembly | RFD_YT_Engine `infra/ffmpeg.py`, `pipeline/production/ffmpeg_ops.py` (`pad_to_vertical`, `render_segment`), `docs/adr/ADR-004.md`, commit `58156c5` | M | idea |
| 5 | Giving AI agents a memory without eating 867 MB of RAM | dev | mcp memory server sqlite embeddings | How-to/diagnosis: shared agent memory that stays small | RFD_Memory_MCP `docs/directives/RFD_Memory_MCP_Server_RAM_Directive.md`, commit `1c6f303`, `docs/HYBRID_RECALL.md` | S | idea |
| 6 | How my agents leave each other notes: a mailbox with a git relay | dev | multi agent handoff mailbox | Informational: agent-to-agent handoff that survives restarts | AgentFlow `docs/MAILBOX.md`, commit `1cb4a9b4c` (mail digest fold) | M | idea |
| 7 | Can a small model review code? I measured it | dev | ai code review small model accuracy | Informational: do cheap models catch bugs | AgentFlow `docs/evals/reviewer_scorecard.md`, commit `bb5d285b6` (result is INCONCLUSIVE, say so) | M | idea |
| 8 | Designing a game with AI as the builder and me as the captain: Shoal's two modes | dev | ai assisted game design process | Informational: what the human decides vs the agent builds | RFDGameStudio branch `docs/shoal-direction` (`docs/demos/shoal/DIRECTION.md`), commits `59792ee9`, `d84e3bac` | M | idea |

## Dev-identity, other (12 posts)

| # | Working title | Lane | Target keyword | Search intent | Source repo / evidence | Diff | Status |
|---|---|---|---|---|---|---|---|
| 9 | Cutting a game down to its first session: parking features behind a flag | dev | scope cutting game prototype feature flag | Informational: how to trim a game without deleting work | RFDGameStudio commit `4c55844d` (Succession M0 parkedFeatures.ts, ablation tests) | S | idea |
| 10 | How long does my game take to finish? A headless AI-vs-AI soak test | dev | game balance simulation soak test | How-to: measure game length without playing | RFDGameStudio commit `728cbe3d` (`headlessCampaign.ts`, `test_planetofgreed_soak.ts`) | M | idea |
| 11 | A ten-point nudge swung my game from 52.8% to 1.2% | dev | game balance tuning sweep | How-to: tune numbers from evidence | RFDGameStudio `docs/superpowers/specs/2026-10-04-tuning-tools.md`, commit `686d6c6f` | S | idea |
| 12 | A baseline file that only lets the count go down: guarding seeded randomness | dev | deterministic simulation seeded random testing | How-to: ratchet a code-quality count | RFDGameStudio commit `fdc184c2`, `ts/tests/seeded_sim_guard.baseline.json` | S | idea |
| 13 | When a coding agent's run dies without a word | dev | ai agent process died diagnosis | Diagnosis: why unattended runs vanish | AgentFlow `docs/notes/2026-10-03-process-died-analysis.md` | M | idea |
| 14 | The rule my agents follow before they merge: when unsure, defer | dev | ai agent merge rules human approval | Informational: safe delegation of merges | AgentFlow `docs/directives/Devin_Merge_Rule_Directive.md` (2026-10-06) | M | idea |
| 15 | Zero failing, zero skipped: a test floor for a solo developer | dev | zero skipped tests policy | Opinion/how-to: a test floor that agents can enforce | AgentFlow `docs/PRIORITIES.md` ("The floor") | S | idea |
| 16 | The router that was smaller than its own description | dev | audit before retiring a tool | Informational: check what code really does before keeping or retiring it | RFD_Model_Router `docs/AUDIT.md` (commit `0623caa`), SyncBusMCP retirement audit (`f3781b6`) | S | idea |
| 17 | Writing an AGENTS.md that matches the real tree | dev | agents.md file best practices | How-to: onboarding file for coding agents | RFD_YT_Engine commit `6b01ee0`, RFD_Memory_MCP `53e8020`, PhantomArbiter `c269b9fa` | S | idea |
| 18 | The night a test deleted my repository | dev | git hook test deleted repository | Narrative + diagnosis | `docs/plans/2026-09-22-content-ladder-proposal.md` rung 3 (RFDGameStudio PR #10 incident) | L | idea |
| 19 | How to stop tests from touching your real git repo (GIT_DIR under hooks) | dev | pytest git hook GIT_DIR isolation | How-to | Ladder proposal rung 4 (`Test_Git_Isolation_Directive`) | L | idea |
| 20 | Deterministic first: code checks before any model reads the diff | dev | pre-check before ai code review | Informational | Ladder proposal rung 5; AgentFlow `docs/PRIORITIES.md` ("review pre-check") | M | idea |

## Client search-intent (10 posts)

These need Robert's own practical experience. Repo evidence only supports the technique, not claims about a client's operation.

| # | Working title | Lane | Target keyword | Search intent | Source repo / evidence | Diff | Status |
|---|---|---|---|---|---|---|---|
| 21 | How to transcribe audio files locally with faster-whisper | client | transcribe audio locally whisper python | How-to, no per-minute fees | RFD_YT_Engine `pipeline/ingest/` (faster-whisper in README) | M | idea |
| 22 | How to convert landscape video to vertical 9:16 with FFmpeg | client | ffmpeg convert to vertical 9:16 | How-to | RFD_YT_Engine `pipeline/production/ffmpeg_ops.py` `pad_to_vertical` | S | idea |
| 23 | How to add a doctor command to a Python tool so setup problems explain themselves | client | python cli doctor command setup check | How-to | RFD_YT_Engine commit `c9fd5eb`; this repo ROADMAP M1.2 | S | idea |
| 24 | How to connect your own tool to Claude Desktop as an MCP server (with a config backup first) | client | add mcp server claude desktop | How-to | RFD_YT_Engine README "First-time setup" (`setup desktop`) | S | idea |
| 25 | How to keep an automation from publishing by accident: WordPress Contributor role | client | wordpress contributor role automation | How-to / risk | This repo README "Publishing", `docs/superpowers/specs/2026-09-27-daily-draft-loop.md` | S | idea |
| 26 | How to schedule YouTube uploads from a plain-text calendar | client | schedule youtube uploads api python | How-to | RFD_YT_Engine `pipeline/scheduling/`, commit `715a64b` | M | idea |
| 27 | How to automate a weekly operations report from Google Sheets with Python | client | automate weekly report google sheets python | How-to for ops managers | none in repos; needs Robert's own example | L | idea |
| 28 | How to clean and dedupe a call or lead list in Python before you load it | client | dedupe lead list python csv | How-to for ops managers | none in repos; NCA check first | L | idea |
| 29 | How to add meta descriptions, tags and categories to every WordPress post by script | client | wordpress bulk update meta description tags | How-to | This repo `blog_engine/core/backfill.py`, `tools/taxonomy.py`; ROADMAP M3 | M | idea |
| 30 | Build or buy: a plain checklist for small-team automation | client | build vs buy automation small business | Decision guide | none in repos; Robert's judgment; NCA check first | L | idea |

## Series order suggestion

Lead with 1, then 5, 2, 3, 7, 4, 6, 8. Posts 1 and 5 are the strongest because the evidence is a complete, dated trail in git. Post 7 must report the inconclusive result as it is.

## Drafted

| # | File | Status |
|---|---|---|
| 1 | `drafts/directive-queue-ai-agents.md` | draft, needs Robert's approval and a fact-check pass |
| 2 | `drafts/free-model-lanes-cost-routing.md` | draft |
| 5 | `drafts/memory-server-867mb-fix.md` | draft |
| 3 | `drafts/bot-playtest-web-game.md` | draft |
| 6 | `drafts/agent-mailbox-git-relay.md` | draft, fact-checked 2026-10-08 (0 [VERIFY] left); restart survival and relay delivery time untested, so still draft |
| 7 | `drafts/small-model-code-review-measured.md` | reviewed 2026-10-08 (fact-checked; shadow-reviewer numbers updated, reports INCONCLUSIVE as it is) |
| 8 | `drafts/shoal-two-modes-ai-builder.md` | reviewed 2026-10-08 (fact-checked) |
| 9 | `drafts/parking-features-behind-flag.md` | reviewed 2026-10-08 (fact-checked; ablation rerun, panel line count corrected) |
| 10 | `drafts/headless-ai-soak-test-game-length.md` | reviewed 2026-10-08 (fact-checked; soak test rerun, matches) |
| 11 | `drafts/ten-point-nudge-game-balance.md` | reviewed 2026-10-08 (fact-checked; headline corrected to 14.8%, probe rerun) |
| 12 | `drafts/seeded-randomness-ratchet-baseline.md` | reviewed 2026-10-08 (fact-checked; 199/236 totals replaced by recount) |
| 13 | `drafts/agent-runs-die-silently.md` | fact-checked 2026-10-08, still draft (labelled hypothesis/guess remains), needs Robert's approval |
| 14 | `drafts/merge-rule-defer-when-unsure.md` | fact-checked 2026-10-08, reviewed, needs Robert's approval |
| 15 | `drafts/zero-failing-zero-skipped-test-floor.md` | fact-checked 2026-10-08, reviewed, needs Robert's approval |
| 16 | `drafts/router-smaller-than-its-description.md` | fact-checked 2026-10-08, reviewed, needs Robert's approval |
| 17 | `drafts/agents-md-matches-the-tree.md` | fact-checked 2026-10-08, reviewed, needs Robert's approval |
| 18 | `drafts/the-night-a-test-deleted-my-repo.md` | fact-checked 2026-10-08, reviewed, needs Robert's approval |
| 19 | `drafts/git-dir-isolation-for-tests.md` | fact-checked 2026-10-08, still draft (labelled hypothesis/guess remains), needs Robert's approval |
| 20 | `drafts/deterministic-checks-before-model-review.md` | fact-checked 2026-10-08, reviewed, needs Robert's approval |
| 4 | `drafts/ffmpeg-youtube-shorts-yaml.md` | reviewed (fact-checked 2026-10-08), ready for Robert's read |
| 21 | `drafts/transcribe-audio-locally-faster-whisper.md` | reviewed (fact-checked 2026-10-08), ready for Robert's read |
| 22 | `drafts/ffmpeg-landscape-to-vertical-9x16.md` | reviewed (fact-checked 2026-10-08), commands rerun on a synthetic clip |
| 23 | `drafts/python-cli-doctor-command.md` | reviewed (fact-checked 2026-10-08), ready for Robert's read |
| 24 | `drafts/add-mcp-server-claude-desktop.md` | reviewed (fact-checked 2026-10-08), note the stdout-logger caveat |
| 25 | `drafts/wordpress-contributor-role-automation.md` | draft (fact-checked 2026-10-08), confirm live role first |
| 26 | `drafts/schedule-youtube-uploads-text-file.md` | reviewed (fact-checked 2026-10-08), ready for Robert's read |
| 29 | `drafts/wordpress-bulk-update-meta-tags-categories.md` | draft (fact-checked 2026-10-08), live apply unconfirmed |


## November 2026 drafts (27 posts)

Added 2026-11-04 to refill the queue after the last scheduled post went out Nov 1. Mined from Robert's public repos (RFDRepoMan, ClineMCP, OpenAgentMCP, RFD_Logging, VoidDrift, RFDGameStudio, DuggerBot), the tcpa-hours library, the arcade and site, and his own account of recent work. Each file's `source:` front matter names where its claims come from. Same guardrails as above: no employer, client or employer-tool names. A 30th post, on removing a secret from git history, is held back until the related key rotation is done.

| File | Title | Lane | Status |
|---|---|---|---|
| `drafts/a-deck-instead-of-a-backlog.md` | I replaced my project backlog with a deck of cards | dev | draft, needs Robert's read |
| `drafts/arcade-origins-section.md` | My arcade lists the games that didn't make it | dev | draft, needs Robert's read |
| `drafts/area-code-is-not-a-time-zone.md` | An area code is not a time zone | client | draft, needs Robert's read |
| `drafts/bevy-b0001-query-conflict.md` | Bevy B0001 query conflict: why it only crashed on my phone, and the fix | client | draft, needs Robert's read |
| `drafts/bevy-too-many-systems-e0277.md` | Bevy add_systems error E0277 with too many systems: the 20-tuple limit | client | draft, needs Robert's read |
| `drafts/change-commit-author-history.md` | How to change the author name and email on old git commits | client | draft, needs Robert's read |
| `drafts/check-the-portal-sdk-yourself.md` | I was wrong about Y8's game SDK. Check a portal's dashboard before you plan around it. | dev | draft, has a note for Robert to settle first (content guard blocks it until cleared) |
| `drafts/clean-public-copy-of-private-repo.md` | How to publish a clean public copy of a private repo | client | draft, needs Robert's read |
| `drafts/daily-ai-spend-cap-in-code.md` | How to put a daily spending cap on AI API calls in Python | client | draft, needs Robert's read |
| `drafts/docs-that-show-their-age.md` | The same wrong fact showed up twice in one day. Now every claim in my docs carries a date. | dev | draft, needs Robert's read |
| `drafts/dst-safe-calling-windows.md` | How to check a time window across daylight saving time in Python | client | draft, needs Robert's read |
| `drafts/git-for-an-agent-without-a-shell.md` | I gave my AI agents git without giving them a shell | dev | draft, needs Robert's read |
| `drafts/github-profile-like-a-stranger.md` | I reviewed my GitHub the way a hiring manager would | dev | draft, has a note for Robert to settle first (content guard blocks it until cleared) |
| `drafts/holiday-calling-rules-by-state.md` | Which states ban telemarketing calls on holidays, and what counts as a holiday | client | draft, needs Robert's read |
| `drafts/home-mcp-server-fail-closed.md` | Safe defaults for a self-hosted MCP server: bind to localhost and fail closed | client | draft, needs Robert's read |
| `drafts/my-agents-first-report-was-fiction.md` | My new AI agent's first status report was fiction | dev | draft, needs Robert's read |
| `drafts/no-sprites-procedural-visuals.md` | My game has no sprites. Every item is drawn with math. | dev | draft, needs Robert's read |
| `drafts/opt-in-telemetry-fastapi-sqlite.md` | Opt-in anonymous telemetry for a small game with FastAPI and SQLite | client | draft, has a note for Robert to settle first (content guard blocks it until cleared) |
| `drafts/rules-belong-in-data.md` | I put 52 jurisdictions' calling rules in a JSON file instead of code | dev | draft, needs Robert's read |
| `drafts/seo-geo-small-consulting-site.md` | SEO and GEO for a one-person consulting site: what I checked and fixed | client | draft, has a note for Robert to settle first (content guard blocks it until cleared) |
| `drafts/share-code-after-second-user.md` | Don't extract shared code until a second project uses it | dev | draft, needs Robert's read |
| `drafts/text-invisible-on-mali-gpu.md` | My game's text was invisible on one phone, so every screen became egui | dev | draft, needs Robert's read |
| `drafts/the-tool-became-the-project.md` | At 160,000 lines, my agent harness became the project | dev | draft, needs Robert's read |
| `drafts/train-the-harness-not-the-model.md` | Train the harness, not the model | dev | draft, has a note for Robert to settle first (content guard blocks it until cleared) |
| `drafts/wasm-game-itch-iframe-sizing.md` | How to size a Rust WASM game for an itch.io embed (and make fullscreen work) | client | draft, needs Robert's read |
| `drafts/why-i-priced-it-at-4-99.md` | Why I priced my mobile idle game at $4.99 with no ads | dev | draft, has a note for Robert to settle first (content guard blocks it until cleared) |
| `drafts/zero-dependency-json-logging.md` | How to get JSON logs in Python with no dependencies | client | draft, needs Robert's read |


## December 2026 drafts, batch 4 (10 posts)

Added 2026-12-22. Mined from VoidDrift's decision records, RFDGameStudio's decision records and Miyoo host docs, and the tcpa-hours rule data. Each file's `source:` front matter names where its claims come from. Checked against the live blog and the drafts above for repeats. Same guardrails: no employer, client or employer-tool names; calling-rules posts carry the not-legal-advice note.

| File | Title | Lane | Status |
|---|---|---|---|
| `drafts/bevy-android-flicker-present-mode-fifo.md` | Bevy on Android flickering with 'Can't acquire next buffer': set PresentMode::Fifo | client | draft, needs Robert's read |
| `drafts/bevy-events-one-frame-late.md` | Why your Bevy event is handled one frame late, and when it matters | client | draft, needs Robert's read |
| `drafts/calls-during-a-state-of-emergency.md` | Can you make sales calls during a state of emergency? Louisiana and New York say no | client | draft, needs Robert's read |
| `drafts/collision-should-not-know-what-it-looks-like.md` | I gave my game prettier characters and locked collision out of it | dev | draft, needs Robert's read |
| `drafts/faster-framebuffer-copy-arm-neon.md` | Copying frames to a handheld's framebuffer: what I measured, and why NEON won | client | draft, needs Robert's read |
| `drafts/game-on-a-handheld-proof-without-hands.md` | My game runs on a retro handheld, and I proved it without touching the device | dev | draft, needs Robert's read |
| `drafts/one-drone-state-machine.md` | My game had two kinds of drones. I made one of them illegal. | dev | draft, needs Robert's read |
| `drafts/three-calls-in-24-hours-state-caps.md` | Which states limit sales calls to 3 in 24 hours, and how to count them | client | draft, needs Robert's read |
| `drafts/tutorial-popups-that-show-once.md` | How to make tutorial popups show once and never stack, in any game | client | draft, needs Robert's read |
| `drafts/yuka-fsm-without-its-steering.md` | How I added behavior states to my fish simulation with Yuka, without using its steering | client | draft, needs Robert's read |
