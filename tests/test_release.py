"""
tests/test_release.py

The release gate: evidence, publish gates, post-check, unpublish, switch and
ledger. Evidence tests build real temporary git repos (a bare origin, a --no-ff
merge) and a temporary state dir. WordPress is faked; no network, no .env.
"""

import asyncio
import json
import os
import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import AsyncMock

import pytest

from blog_engine.core import release
from blog_engine.core.release import Refusal

NOW = datetime(2026, 12, 12, 12, 0, 0, tzinfo=timezone.utc)
META = {
    "title": "Fixing a flaky test", "slug": "fixing-a-flaky-test",
    "excerpt": "How a retry hid a real bug.", "categories": [4],
    "category_name": "Dev Notes", "tags": [1, 2, 3],
}
HTML = "<h2>The bug</h2>\n<p>It's a retry that hid it &amp; more.</p>\n"
ENV = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.com",
       "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.com"}


def git(cwd, *args):
    r = subprocess.run(["git", "-c", "commit.gpgsign=false", *args], cwd=cwd, env=ENV,
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    return r.stdout.strip()


class World:
    """A bare origin, a content clone, a state dir and a data dir."""

    def __init__(self, tmp):
        self.origin = tmp / "origin.git"
        self.repo = tmp / "content-repo"
        self.state = tmp / "state"
        self.data = tmp / "data" / "releases"
        (self.state / "reviews").mkdir(parents=True)
        subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(self.origin)], check=True)
        subprocess.run(["git", "clone", "-q", str(self.origin), str(self.repo)], check=True,
                       capture_output=True)
        git(self.repo, "checkout", "-q", "-b", "main")
        self.write("policy/denylist.txt", "# invented terms\nzorblax\n")
        self.write("README.md", "content repo\n")
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-q", "-m", "init")
        git(self.repo, "push", "-q", "origin", "main")

    def write(self, rel, text):
        p = self.repo / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8", newline="\n")

    def release(self, pid="rel-1", meta=META, html=HTML, evidence="my own test run",
                extra=None, merge="noff", review="MERGE", log=True):
        """Create the bundle on a branch and merge it. Returns the head H."""
        git(self.repo, "checkout", "-q", "-b", f"post-{pid}", "main")
        base = f"releases/{pid}"
        self.write(f"{base}/meta.json", json.dumps(meta))
        self.write(f"{base}/post.html", html)
        self.write(f"{base}/evidence.md", evidence)
        for rel, text in (extra or {}).items():
            self.write(rel, text)
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-q", "-m", f"add {pid}")
        head = git(self.repo, "rev-parse", "HEAD")
        git(self.repo, "checkout", "-q", "main")
        if merge == "noff":
            git(self.repo, "merge", "-q", "--no-ff", "-m", f"merge {pid}", f"post-{pid}")
        elif merge == "squash":
            git(self.repo, "merge", "-q", "--squash", f"post-{pid}")
            git(self.repo, "commit", "-q", "-m", f"squash {pid}")
        git(self.repo, "push", "-q", "origin", "main")
        if review:
            self.review(head, review)
        if log:
            self.merge_log(head)
        return head

    def review(self, head, verdict="MERGE", **over):
        rec = {"verdict": verdict, "sha": head, "repo": "content-repo", "branch": "b", "pr": 1,
               "reviewer": "subagent-sonnet", "recorded_by": "x", "source": "review-record",
               "reviewed_at": "2026-12-12T00:00:00+00:00"}
        rec.update(over)
        (self.state / "reviews" / f"content-repo--b@{head}.json").write_text(json.dumps(rec))

    def merge_log(self, head, repo="content-repo", result="merged"):
        with open(self.state / "merge_log.jsonl", "a", encoding="utf-8") as f:
            f.write(json.dumps({"result": result, "repo": repo, "head": head}) + "\n")

    def load(self, pid="rel-1"):
        return release.load_reviewed(str(self.repo), pid, str(self.state))


@pytest.fixture
def w(tmp_path):
    return World(tmp_path)


# --- evidence -------------------------------------------------------------------------

def test_evidence_happy_path_reads_origin_main(w):
    head = w.release()
    r = w.load()
    assert r.head == head and len(r.tree) == 40
    assert r.meta["slug"] == "fixing-a-flaky-test" and r.terms == ["zorblax"]
    # working tree edits after the merge are never read
    w.write("releases/rel-1/post.html", "<p>tampered locally</p>")
    assert "tampered" not in w.load().html


def test_evidence_step1_fetch_failure_refuses(w):
    w.release()
    git(w.repo, "remote", "set-url", "origin", str(w.origin) + "-gone")
    with pytest.raises(Refusal, match="evidence 1"):
        w.load()


def test_evidence_step2_direct_push_refused(w):
    w.release(merge="none", review=None, log=False)  # branch only; now push straight to main
    git(w.repo, "checkout", "-q", "main")
    git(w.repo, "checkout", "-q", "post-rel-1", "--", "releases")
    git(w.repo, "add", "-A")
    git(w.repo, "commit", "-q", "-m", "direct")
    git(w.repo, "push", "-q", "origin", "main")
    w.review(git(w.repo, "rev-parse", "HEAD"))
    with pytest.raises(Refusal, match="evidence 2"):
        w.load()


def test_evidence_step2_squash_refused(w):
    w.release(merge="squash")
    with pytest.raises(Refusal, match="evidence 2"):
        w.load()


def test_evidence_step2_unknown_post_refused(w):
    with pytest.raises(Refusal, match="evidence 2"):
        w.load("rel-404")


def test_evidence_step3_merge_touching_other_paths_refused(w):
    w.release(extra={"README.md": "changed in the same PR\n"})
    with pytest.raises(Refusal, match="evidence 3"):
        w.load()


def test_evidence_step4_evil_merge_changing_content_refused(w):
    git(w.repo, "checkout", "-q", "-b", "post-rel-1", "main")
    w.write("releases/rel-1/meta.json", json.dumps(META))
    w.write("releases/rel-1/post.html", HTML)
    w.write("releases/rel-1/evidence.md", "e")
    git(w.repo, "add", "-A")
    git(w.repo, "commit", "-q", "-m", "add")
    head = git(w.repo, "rev-parse", "HEAD")
    git(w.repo, "checkout", "-q", "main")
    git(w.repo, "merge", "-q", "--no-ff", "--no-commit", "post-rel-1")
    w.write("releases/rel-1/post.html", "<p>swapped in the merge commit</p>")
    git(w.repo, "add", "-A")
    git(w.repo, "commit", "-q", "-m", "evil merge")
    git(w.repo, "push", "-q", "origin", "main")
    w.review(head)
    w.merge_log(head)
    with pytest.raises(Refusal, match="evidence 4"):
        w.load()


def test_evidence_step5_review_rules(w):
    head = w.release(review=None)
    with pytest.raises(Refusal, match="evidence 5"):  # no record at all
        w.load()
    w.review(head, "NEEDS_CHANGES")
    with pytest.raises(Refusal, match="evidence 5"):
        w.load()
    w.review(head, "MERGE", reviewer="human-robert")  # overwrites the file
    with pytest.raises(Refusal, match="evidence 5"):
        w.load()
    w.review(head, "MERGE", source="manual")
    with pytest.raises(Refusal, match="evidence 5"):
        w.load()
    w.review(head, "MERGE", sha="0" * 40)
    with pytest.raises(Refusal, match="evidence 5"):
        w.load()
    w.review(head, "MERGE_WITH_NITS")
    assert w.load().head == head


def test_evidence_step5_any_needs_changes_blocks(w):
    head = w.release()
    other = w.state / "reviews" / f"content-repo--other@{head}.json"
    other.write_text(json.dumps({"verdict": "NEEDS_CHANGES", "sha": head, "reviewer": "subagent-x",
                                 "source": "review-record"}))
    with pytest.raises(Refusal, match="evidence 5"):
        w.load()


def test_evidence_step5_corrupt_record_refuses(w):
    head = w.release()
    (w.state / "reviews" / f"content-repo--bad@{head}.json").write_text("{not json")
    with pytest.raises(Refusal, match="evidence 5"):
        w.load()


def test_evidence_step6_merge_log_rules(w):
    head = w.release(log=False)
    with pytest.raises(Refusal, match="evidence 6"):  # no log file
        w.load()
    w.merge_log(head, result="refused")
    with pytest.raises(Refusal, match="evidence 6"):
        w.load()
    w.merge_log(head, repo="other-repo")
    with pytest.raises(Refusal, match="evidence 6"):
        w.load()
    w.merge_log(head)
    assert w.load().head == head


def test_evidence_missing_state_dir_refuses(w):
    w.release()
    with pytest.raises(Refusal, match="state"):
        release.load_reviewed(str(w.repo), "rel-1", None)


# --- publish gates --------------------------------------------------------------------

class FakePublic:
    def __init__(self, recent=(), slugs=(), fail=False):
        self.recent, self.slugs, self.fail = list(recent), set(slugs), fail
        self.live = {}      # wp id -> post dict
        self.link_code = 200

    async def posts(self, params):
        if self.fail:
            raise RuntimeError("api down")
        if "slug" in params:
            return [{"id": 1}] if params["slug"] in self.slugs else []
        return list(self.recent)

    async def post(self, wp_id):
        return self.live.get(wp_id)

    async def status(self, url):
        return self.link_code


def rendered(meta=META, html=HTML, status="publish", link="https://blog.example.com/x/"):
    return {"id": 77, "status": status, "link": link,
            "title": {"rendered": meta["title"]},
            "excerpt": {"rendered": f"<p>{meta['excerpt']}</p>"},
            "content": {"rendered": html.replace("It's", "It&#8217;s")}}


class FakeWP:
    def __init__(self, public=None):
        self.public = public
        self.publish_release = AsyncMock(side_effect=self._publish)
        self.upload_media = AsyncMock(return_value=55)
        self.update_post = AsyncMock(side_effect=self._update)
        self.post = None

    async def _publish(self, **kw):
        if self.public is not None and self.post is not None:
            self.public.live[77] = self.post
        return {"wp_post_id": 77, "wp_url": "https://blog.example.com/x/", "status": "publish"}

    async def _update(self, post_id, wp_post_id, fields):
        assert fields == {"status": "draft"}
        self.public.live.pop(wp_post_id, None)
        return {"wp_post_id": wp_post_id, "wp_url": ""}


def fake_render(title, category, lane, out_path, font_path=None):
    Path(out_path).write_bytes(b"png")


async def _noop_sleep(_):
    return None


def do_publish(w, wp, public, apply=True, pid="rel-1"):
    return asyncio.run(release.publish(
        pid, releases_repo=str(w.repo), state_dir=str(w.state), data_dir=str(w.data),
        wp=wp, public=public, apply=apply, now=NOW, sleep=_noop_sleep, render=fake_render))


def ago(**kw):
    return {"id": 9, "slug": "older", "date_gmt": (NOW - timedelta(**kw)).replace(tzinfo=None).isoformat()}


def ready(w):
    w.release()
    public = FakePublic()
    wp = FakeWP(public)
    wp.post = rendered()
    release.switch_on(str(w.data))
    return wp, public


def test_publish_gates_dry_run_writes_nothing(w):
    w.release()
    public, wp = FakePublic(), FakeWP()
    lines = do_publish(w, wp, public, apply=False)
    text = "\n".join(lines)
    assert "dry run: nothing written" in text and "fixing-a-flaky-test" in text
    assert "switch: off" in text
    wp.publish_release.assert_not_called()
    wp.upload_media.assert_not_called()
    assert not w.data.exists()


def test_publish_gates_switch_off_refuses(w):
    w.release()
    wp = FakeWP()
    with pytest.raises(Refusal, match="switch"):
        do_publish(w, wp, FakePublic())
    wp.publish_release.assert_not_called()
    assert not (w.data / "ledger.jsonl").exists()


def test_publish_gates_content_failure_refuses(w):
    w.release(html="<p>we use zorblax</p>")
    release.switch_on(str(w.data))
    wp = FakeWP()
    with pytest.raises(Refusal, match="content") as exc:
        do_publish(w, wp, FakePublic())
    assert "zorblax" not in str(exc.value).lower()
    wp.publish_release.assert_not_called()


def test_publish_gates_slug_already_public_refuses(w):
    wp, _ = ready(w)
    with pytest.raises(Refusal, match="slug"):
        do_publish(w, wp, FakePublic(slugs={"fixing-a-flaky-test"}))
    wp.publish_release.assert_not_called()


def test_publish_gates_rate_limit_24h(w):
    wp, _ = ready(w)
    with pytest.raises(Refusal, match="rate limit"):
        do_publish(w, wp, FakePublic(recent=[ago(hours=3)]))
    wp.publish_release.assert_not_called()


def test_publish_gates_rate_limit_7d(w):
    wp, _ = ready(w)
    recent = [ago(days=2), ago(days=4), ago(days=6)]
    with pytest.raises(Refusal, match="rate limit"):
        do_publish(w, wp, FakePublic(recent=recent))
    wp.publish_release.assert_not_called()


def test_publish_gates_two_in_a_week_still_allowed(w):
    wp, public = ready(w)
    public.recent = [ago(days=2), ago(days=4)]
    do_publish(w, wp, public)
    wp.publish_release.assert_awaited_once()


def test_publish_gates_unreadable_public_api_refuses(w):
    wp, _ = ready(w)
    with pytest.raises(Refusal, match="public API"):
        do_publish(w, wp, FakePublic(fail=True))
    wp.publish_release.assert_not_called()


def test_publish_gates_happy_path_writes_ledger_and_sends_bundle(w):
    wp, public = ready(w)
    lines = do_publish(w, wp, public)
    kw = wp.publish_release.call_args.kwargs
    assert kw["slug"] == "fixing-a-flaky-test" and kw["featured_media"] == 55
    assert kw["content"] == HTML and kw["categories"] == [4] and kw["tags"] == [1, 2, 3]
    events = [e["event"] for e in release.read_ledger(str(w.data))]
    assert events == ["attempt", "published"]
    assert any("published" in ln for ln in lines)


def test_publish_gates_second_release_of_same_post_refused(w):
    wp, public = ready(w)
    do_publish(w, wp, public)
    with pytest.raises(Refusal, match="ledger"):
        do_publish(w, wp, FakePublic())


def test_publish_gates_unpublished_post_needs_new_merge(w):
    wp, public = ready(w)
    do_publish(w, wp, public)
    asyncio.run(release.unpublish("rel-1", data_dir=str(w.data), wp=wp, public=public))
    wp2 = FakeWP(public)
    with pytest.raises(Refusal, match="ledger"):  # same merge H: still refused
        do_publish(w, wp2, FakePublic())
    # a new reviewed merge of the same post id is allowed again
    git(w.repo, "checkout", "-q", "-b", "fix", "main")
    w.write("releases/rel-1/post.html", "<p>fixed it again</p>\n")
    git(w.repo, "add", "-A")
    git(w.repo, "commit", "-q", "-m", "fix")
    head = git(w.repo, "rev-parse", "HEAD")
    git(w.repo, "checkout", "-q", "main")
    git(w.repo, "merge", "-q", "--no-ff", "-m", "merge fix", "fix")
    git(w.repo, "push", "-q", "origin", "main")
    w.review(head)
    w.merge_log(head)
    wp2.post = rendered(html="<p>fixed it again</p>\n")
    do_publish(w, wp2, public)
    wp2.publish_release.assert_awaited_once()


def test_publish_gates_publish_error_looks_up_slug_and_never_resends(w):
    wp, public = ready(w)
    posted = []

    async def boom(**kw):
        posted.append(kw)
        public.live[77] = wp.post          # WordPress did create it
        public.slugs.add(META["slug"])
        raise RuntimeError("timeout")

    wp.publish_release = AsyncMock(side_effect=boom)

    async def posts(params):
        if "slug" in params:
            return [{"id": 77, "slug": META["slug"], "link": "https://blog.example.com/x/"}] \
                if public.slugs else []
        return []
    first = {"calls": 0}

    async def posts_once(params):
        if "slug" in params:
            first["calls"] += 1
            if first["calls"] == 1:        # the pre-flight slug check, before the create
                return []
        return await posts(params)
    public.posts = posts_once
    do_publish(w, wp, public)
    assert len(posted) == 1
    assert [e["event"] for e in release.read_ledger(str(w.data))] == ["attempt", "published"]


# --- post-check -----------------------------------------------------------------------

def test_publish_gates_failed_post_check_unpublishes_and_exits_4(w):
    wp, public = ready(w)
    public.link_code = 500
    with pytest.raises(Refusal) as exc:
        do_publish(w, wp, public)
    assert exc.value.code == 4
    wp.update_post.assert_awaited_once()
    assert 77 not in public.live
    assert [e["event"] for e in release.read_ledger(str(w.data))] == ["attempt", "failed_check"]


def test_post_check_text_mismatch_unpublishes(w):
    wp, public = ready(w)
    wp.post = rendered(html="<p>different words</p>")
    with pytest.raises(Refusal) as exc:
        do_publish(w, wp, public)
    assert exc.value.code == 4
    wp.update_post.assert_awaited_once()


def test_post_check_deny_term_in_rendered_page_unpublishes(w):
    wp, public = ready(w)
    wp.post = rendered()
    wp.post["content"]["rendered"] += "<p>footer by zorblax</p>"
    with pytest.raises(Refusal) as exc:
        do_publish(w, wp, public)
    assert exc.value.code == 4
    assert "zorblax" not in str(exc.value).lower()
    wp.update_post.assert_awaited_once()


def test_post_check_not_public_or_not_publish_status_unpublishes(w):
    wp, public = ready(w)
    wp.post = rendered(status="draft")
    with pytest.raises(Refusal) as exc:
        do_publish(w, wp, public)
    assert exc.value.code == 4


def test_post_check_retries_three_times_then_passes(w):
    wp, public = ready(w)
    sleeps = []

    async def sleep(s):
        sleeps.append(s)
    codes = iter([500, 500, 200])

    async def status(url):
        return next(codes)
    public.status = status
    asyncio.run(release.publish(
        "rel-1", releases_repo=str(w.repo), state_dir=str(w.state), data_dir=str(w.data),
        wp=wp, public=public, apply=True, now=NOW, sleep=sleep, render=fake_render))
    assert sleeps == [10, 10]
    wp.update_post.assert_not_called()


# --- unpublish ------------------------------------------------------------------------

def test_unpublish_works_with_switch_off(w):
    wp, public = ready(w)
    do_publish(w, wp, public)
    release.switch_off(str(w.data))
    assert not release.switch_state(str(w.data))
    lines = asyncio.run(release.unpublish("rel-1", data_dir=str(w.data), wp=wp, public=public))
    wp.update_post.assert_awaited_once_with("rel-1", 77, {"status": "draft"})
    assert any("not retracted" in ln for ln in lines)
    assert release.read_ledger(str(w.data))[-1]["event"] == "unpublished"


def test_unpublish_refuses_post_not_in_ledger(w):
    wp = FakeWP(FakePublic())
    with pytest.raises(Refusal, match="not in the release ledger"):
        asyncio.run(release.unpublish("rel-9", data_dir=str(w.data), wp=wp, public=FakePublic()))
    wp.update_post.assert_not_called()


def test_unpublish_still_public_reports_admin_id_and_url(w):
    wp, public = ready(w)
    do_publish(w, wp, public)
    wp.update_post = AsyncMock(return_value={})   # WordPress ignored the request
    with pytest.raises(Refusal) as exc:
        asyncio.run(release.unpublish("rel-1", data_dir=str(w.data), wp=wp, public=public))
    assert "77" in str(exc.value) and "https://blog.example.com/x/" in str(exc.value)


# --- switch, status, check ------------------------------------------------------------

def test_switch_default_off_and_toggle(tmp_path):
    d = str(tmp_path / "rel")
    assert release.switch_state(d) is False
    release.switch_on(d)
    assert release.switch_state(d) is True
    release.switch_off(d)
    assert release.switch_state(d) is False
    release.switch_off(d)  # idempotent


def test_status_lines_show_switch_and_last_ten(tmp_path):
    d = str(tmp_path / "rel")
    for i in range(12):
        release.append_ledger(d, {"event": "attempt", "post_id": f"p{i}"})
    lines = release.status_lines(d)
    assert lines[0] == "switch: off" and len(lines) == 11
    assert "p11" in lines[-1] and "p1\"" not in "".join(lines)


def test_check_dir_counts_passed_and_failed(tmp_path):
    root = tmp_path / "content"
    (root / "policy").mkdir(parents=True)
    (root / "policy" / "denylist.txt").write_text("zorblax\n")
    for pid, html in (("a", "<p>fine</p>"), ("b", "<p>zorblax</p>")):
        d = root / "releases" / pid
        d.mkdir(parents=True)
        (d / "meta.json").write_text(json.dumps(META))
        (d / "post.html").write_text(html)
        (d / "evidence.md").write_text("e")
    n_pass, n_fail, lines = release.check_dir(str(root / "releases"))
    assert (n_pass, n_fail) == (1, 1)
    assert "zorblax" not in "\n".join(lines).lower()


def test_check_dir_empty_is_not_a_pass(tmp_path):
    root = tmp_path / "content"
    (root / "releases").mkdir(parents=True)
    n_pass, n_fail, _ = release.check_dir(str(root / "releases"))
    assert n_pass == 0


def test_cli_release_check_exit_codes(tmp_path):
    from click.testing import CliRunner
    from blog_engine.cli import cli
    root = tmp_path / "content"
    (root / "policy").mkdir(parents=True)
    (root / "policy" / "denylist.txt").write_text("zorblax\n")
    d = root / "releases" / "a"
    d.mkdir(parents=True)
    (d / "meta.json").write_text(json.dumps(META))
    (d / "post.html").write_text("<p>fine</p>")
    (d / "evidence.md").write_text("e")
    ok = CliRunner().invoke(cli, ["release", "check", str(root / "releases")])
    assert ok.exit_code == 0 and "1 passed, 0 failed" in ok.output
    (d / "post.html").write_text("<p>zorblax</p>")
    bad = CliRunner().invoke(cli, ["release", "check", str(root / "releases")])
    assert bad.exit_code == 1 and "0 passed, 1 failed" in bad.output


def test_cli_release_publish_requires_state_dir_and_repo(tmp_path, monkeypatch):
    from click.testing import CliRunner
    from blog_engine.cli import cli
    monkeypatch.delenv("BLOG_RELEASES_REPO", raising=False)
    monkeypatch.delenv("BLOG_AGENTFLOW_STATE", raising=False)
    res = CliRunner().invoke(cli, ["release", "publish", "rel-1"])
    assert res.exit_code != 0
