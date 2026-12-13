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

### Scheduling

`schedule_post(post_id)` is the engine's only scheduling path. It takes a post that
is approved, already pushed to WordPress (pending) and has a `scheduled_date` in
inventory (set with `reschedule_post`), re-runs the content guard and metadata
gate, and asks WordPress to schedule it for that date. It never publishes
immediately: `publish=True` is still refused everywhere, the generic update path
still refuses a scheduling status, and the date must be at least an hour in the
future so WordPress cannot turn it into a live post. If WordPress answers with
anything other than a scheduled post, the call errors.

Scheduling needs a WordPress user with the **Author** role or above. With the
Contributor role WordPress rejects the call. The scheduling marker
(`# scheduling-gate`) may only appear in `api/wordpress.py`; a test enforces it.

Dev.to syndication (`publish_to_devto`, `devto_sync`) only follows a post that
is already live on WordPress; it verifies the post's status via the REST API
before creating anything on Dev.to.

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
