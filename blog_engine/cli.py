"""
blog_engine/cli.py

Click CLI entry point for rfd-blog-engine.
"""

import click
import subprocess
import sys

@click.group()
def cli():
    """rfd-blog-engine — Blog post generation and publishing MCP server."""
    pass

@cli.command()
def serve():
    """Start the MCP server (stdio transport)."""
    from blog_engine.server import mcp
    mcp.run()

@cli.command()
def version():
    """Print version."""
    from blog_engine import __version__
    click.echo(f"rfd-blog-engine {__version__}")

@cli.command()
@click.option("--dry-run", is_flag=True, default=False)
@click.option("--apply", "do_apply", is_flag=True, default=False)
@click.option("--mapping", default="data/backfill_mapping.yaml")
def backfill(dry_run, do_apply, mapping):
    """Backfill lane/category/tags/featured-image/excerpt onto existing posts."""
    if dry_run == do_apply:
        raise click.UsageError("pass exactly one of --dry-run or --apply")
    import asyncio
    from blog_engine.core.backfill import walk
    results = asyncio.run(walk(mapping, dry_run=dry_run))
    for r in results:
        click.echo(r)
    updated = sum(1 for r in results if r.get("action") == "updated")
    skipped = len(results) - updated
    if do_apply:
        all_403 = (
            updated == 0
            and skipped > 0
            and all("403" in str(r.get("error", "")) for r in results)
        )
        if all_403:
            click.echo(
                f"apply: {updated} updated, {skipped} skipped (403) - "
                "credential lacks edit_published_posts"
            )
        else:
            click.echo(f"apply: {updated} updated, {skipped} skipped")
    else:
        click.echo(f"dry-run: {len(results)} posts")

@cli.command()
@click.option("--since-days", default=2, show_default=True, type=int)
@click.option("--dry-run", is_flag=True, default=False)
def generate_daily(since_days, dry_run):
    """Scan recent repo activity, register candidates, generate drafts (free lane)."""
    import asyncio

    from blog_engine.core.source_scan import register_candidates, scan_recent_activity

    candidates = scan_recent_activity(since_days=since_days)
    if not candidates:
        # Exact string — an AgentFlow [specialists.jobs] skip_if matches on it.
        click.echo("NO_CANDIDATES")
        return

    if dry_run:
        for c in candidates:
            click.echo(f"candidate: {c['post_id']} {c['title']} ({c['source_repo']}@{c['source_ref']})")
        return

    from blog_engine.core.draft_manager import DraftManager
    from blog_engine.core.generator import PostGenerator
    from blog_engine.core.inventory import InventoryManager
    from blog_engine.infra.db_manager import DBManager

    db = DBManager()
    inventory = InventoryManager()
    generator = PostGenerator(db, inventory, DraftManager(db))

    for post_id in register_candidates(candidates, inventory):
        result = asyncio.run(generator.generate(post_id))
        click.echo(f"generated: {result['post_id']} {result['title']}")

@cli.command()
@click.argument("post_id")
def approve(post_id):
    """Approve a draft so it can be pushed to WordPress as pending. Does not publish anything."""
    from blog_engine.core.draft_manager import DraftManager
    from blog_engine.infra.db_manager import DBManager

    db = DBManager()
    draft_manager = DraftManager(db=db)
    try:
        draft = draft_manager.approve_draft(post_id, approved_by="robert")
    except ValueError as e:
        raise click.UsageError(str(e))
    click.echo(f"{draft['post_id']}: status={draft['status']} approved_at={draft['approved_at']}")


@cli.group()
def release():
    """Gated publish of a reviewed release (the only command that makes a post live)."""


_releases_opt = click.option("--releases", "releases_repo", envvar="BLOG_RELEASES_REPO",
                             required=True, help="Content repo root (env BLOG_RELEASES_REPO).")
_state_opt = click.option("--state-dir", envvar="BLOG_AGENTFLOW_STATE", required=True,
                          help="AgentFlow state dir (env BLOG_AGENTFLOW_STATE).")
_data_opt = click.option("--data-dir", default="data/releases", show_default=True)


def _release_clients():
    import os

    from blog_engine.api.wordpress import WordPressHandler
    from blog_engine.core.release_public import PublicWP
    from blog_engine.infra.db_manager import DBManager

    url = os.getenv("WORDPRESS_URL", "").rstrip("/")
    wp = WordPressHandler(DBManager(), url, os.getenv("WORDPRESS_USER", ""),
                          os.getenv("WORDPRESS_APP_PASSWORD", ""))
    return wp, PublicWP(url)


def _run_release(coro_factory):
    import asyncio

    from blog_engine.core.release import Refusal

    try:
        for line in asyncio.run(coro_factory()):
            click.echo(line)
    except Refusal as e:
        click.echo(f"REFUSED: {e}")
        sys.exit(e.code)
    except Exception as e:
        click.echo(f"REFUSED: {type(e).__name__}: {e}")
        sys.exit(3)


@release.command("publish")
@click.argument("post_id")
@_releases_opt
@_state_opt
@_data_opt
@click.option("--apply", "do_apply", is_flag=True, default=False,
              help="Actually publish (needs the switch on). Without it: a dry run.")
def release_publish(post_id, releases_repo, state_dir, data_dir, do_apply):
    """Publish one reviewed, merged release. Dry run unless --apply."""
    from blog_engine.core import release as rel

    wp, public = _release_clients() if do_apply else (None, _public_only())   # dry run: no scheduled-post read
    _run_release(lambda: rel.publish(post_id, releases_repo=releases_repo, state_dir=state_dir,
                                     data_dir=data_dir, wp=wp, public=public, apply=do_apply))


def _public_only():
    import os

    from blog_engine.core.release_public import PublicWP

    return PublicWP(os.getenv("WORDPRESS_URL", "").rstrip("/"))


@release.command("unpublish")
@click.argument("post_id")
@_data_opt
def release_unpublish(post_id, data_dir):
    """Set a post this gate published back to draft. Works with the switch off."""
    from blog_engine.core import release as rel

    wp, public = _release_clients()
    _run_release(lambda: rel.unpublish(post_id, data_dir=data_dir, wp=wp, public=public))


@release.command("schedule")
@click.argument("post_id")
@_releases_opt
@_state_opt
@_data_opt
@click.option("--at", "date", default=None, help="ISO 8601 UTC datetime (naive = UTC). Default: the "
              "next free policy slot (slots in policy/sources.toml).")
@click.option("--apply", "do_apply", is_flag=True, default=False,
              help="Actually schedule (needs the switch on). Without it: a dry run.")
def release_schedule_cmd(post_id, releases_repo, state_dir, data_dir, date, do_apply):
    """Schedule one reviewed, merged release into a free ET day. Same gate as publish."""
    from blog_engine.core import auto_run, release_schedule as rs

    wp, public = _release_clients()
    slots = None
    if date is None:
        slots = auto_run.load_policy(releases_repo)[0].get("slots")
    _run_release(lambda: rs.schedule(post_id, releases_repo=releases_repo, state_dir=state_dir,
                                     data_dir=data_dir, wp=wp, public=public, apply=do_apply,
                                     date=date, slots=slots))


@release.command("unschedule")
@click.argument("post_id", required=False)
@click.option("--all", "all_posts", is_flag=True, default=False, help="Every scheduled post of the ledger.")
@_data_opt
def release_unschedule(post_id, all_posts, data_dir):
    """Return a scheduled post to draft. Works with the switch off."""
    from blog_engine.core import release_schedule as rs

    if bool(post_id) == all_posts:
        raise click.UsageError("pass a post id or --all")
    wp, _ = _release_clients()
    _run_release(lambda: rs.unschedule(post_id, data_dir=data_dir, wp=wp, all_posts=all_posts))


@release.command("check-scheduled")
@_releases_opt
@_state_opt
@_data_opt
def release_check_scheduled(releases_repo, state_dir, data_dir):
    """After the scheduled time: verify published scheduled posts against the ledger; withdraw failures."""
    from blog_engine.core import release_schedule as rs

    wp, public = _release_clients()
    lines = []

    async def go():
        lines.extend(await rs.check_scheduled(releases_repo=releases_repo, state_dir=state_dir,
                                              data_dir=data_dir, wp=wp, public=public))
        return lines

    _run_release(go)
    if not lines[-1].endswith("withdrawn=0"):
        sys.exit(4)


@release.command("on")
@_data_opt
def release_on(data_dir):
    """Turn publishing on (creates the switch file)."""
    from blog_engine.core import release as rel

    rel.switch_on(data_dir)
    click.echo("switch: on")


@release.command("off")
@_data_opt
def release_off(data_dir):
    """Turn publishing off (removes the switch file)."""
    from blog_engine.core import release as rel

    rel.switch_off(data_dir)
    click.echo("switch: off")


@release.command("status")
@_data_opt
def release_status(data_dir):
    """Print the switch state and the last ten ledger lines."""
    from blog_engine.core import release as rel

    for line in rel.status_lines(data_dir):
        click.echo(line)


@release.command("check")
@click.argument("releases_dir", type=click.Path(file_okay=False))
def release_check(releases_dir):
    """Content rules on every bundle (the content repo's verify command)."""
    from blog_engine.core import release as rel

    passed, failed, lines = rel.check_dir(releases_dir)
    for line in lines:
        click.echo(line)
    click.echo(f"{passed} passed, {failed} failed")
    sys.exit(0 if failed == 0 and passed >= 1 else 1)


from blog_engine.cli_auto import auto  # noqa: E402

cli.add_command(auto)


if __name__ == "__main__":
    cli()
