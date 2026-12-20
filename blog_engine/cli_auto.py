"""
blog_engine/cli_auto.py

`auto` command group (registered by blog_engine.cli): drafts only, plus the autopilot step
that hands the oldest approved draft to the release gate. No command here talks to WordPress
except through `release.publish`.
"""

import sys

import click

_auto_dir = click.option("--auto-dir", default="data/auto", show_default=True)
_releases = click.option("--releases", "releases_repo", envvar="BLOG_RELEASES_REPO", required=True,
                         help="Content repo root (env BLOG_RELEASES_REPO).")


@click.group()
def auto():
    """Auto draft collector (default OFF) and the daily gated publish step."""


@auto.command("run")
@_releases
@_auto_dir
@click.option("--content-repo", envvar="BLOG_CONTENT_REPO", default=None,
              help="owner/name that origin must be (env BLOG_CONTENT_REPO); required with --apply.")
@click.option("--apply", "do_apply", is_flag=True, default=False,
              help="Push the draft PR and consume the shas (needs the switch on). Default: dry run.")
@click.option("--schedule", "do_schedule", is_flag=True, default=False,
              help="First schedule merged, reviewed drafts through the gated `release schedule` path.")
@click.option("--state-dir", envvar="BLOG_AGENTFLOW_STATE", default=None)
@click.option("--data-dir", default="data/releases", show_default=True)
def auto_run_cmd(releases_repo, auto_dir, content_repo, do_apply, do_schedule, state_dir, data_dir):
    """Collect merged personal-repo changes and open at most one DRAFT PR per ET day."""
    from blog_engine.core import auto_collect, auto_run
    from blog_engine.core.release import Refusal, _now

    if do_schedule:
        if not state_dir:
            raise click.UsageError("--schedule needs --state-dir (env BLOG_AGENTFLOW_STATE)")
        from blog_engine.cli import _release_clients, _run_release
        from blog_engine.core import auto_schedule

        wp, public = _release_clients()
        slots = auto_run.load_policy(releases_repo)[0].get("slots")
        _run_release(lambda: auto_schedule.schedule_due(
            releases_repo=releases_repo, state_dir=state_dir, data_dir=data_dir, auto_dir=auto_dir,
            wp=wp, public=public, now=_now(), slots=slots))
    try:
        for line in auto_run.run(releases_repo=releases_repo, auto_dir=auto_dir, gh=auto_collect.run_gh,
                                 now=_now(), apply=do_apply, content_repo=content_repo):
            click.echo(line)
    except Refusal as e:
        click.echo(f"REFUSED: {e}")
        sys.exit(e.code)


@auto.command("status")
@_auto_dir
def auto_status(auto_dir):
    """Print the switch state and the last ten auto ledger lines."""
    from blog_engine.core import auto_run

    for line in auto_run.status_lines(auto_dir):
        click.echo(line)


@auto.command("on")
@_auto_dir
def auto_on(auto_dir):
    """Turn auto on (creates the switch file)."""
    from blog_engine.core import auto_run

    auto_run.switch_on(auto_dir)
    click.echo("switch: on")


@auto.command("off")
@_auto_dir
def auto_off(auto_dir):
    """Turn auto off (removes the switch file)."""
    from blog_engine.core import auto_run

    auto_run.switch_off(auto_dir)
    click.echo("switch: off")


@auto.command("publish-due")
@_releases
@click.option("--state-dir", envvar="BLOG_AGENTFLOW_STATE", required=True)
@click.option("--data-dir", default="data/releases", show_default=True)
@_auto_dir
def auto_publish_due(releases_repo, state_dir, data_dir, auto_dir):
    """Daily job: release.publish for the OLDEST approved auto draft, once per ET day."""
    from blog_engine.cli import _release_clients, _run_release
    from blog_engine.core import auto_run
    from blog_engine.core.release import _now

    wp, public = _release_clients()
    _run_release(lambda: auto_run.publish_due(
        releases_repo=releases_repo, state_dir=state_dir, data_dir=data_dir, auto_dir=auto_dir,
        wp=wp, public=public, now=_now()))
