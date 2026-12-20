"""
tests/release_support.py

Shared helpers for the tests/test_release_*.py files: a temporary content repo
(World), fake WordPress/public clients and the publish helper. No network, no .env.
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
        self.future = []        # scheduled posts WordPress "has"
        self.stored = {}        # wp id -> authenticated post dict (for get_post)
        self.schedule_release = AsyncMock(side_effect=self._schedule)
        self.list_future_posts = AsyncMock(side_effect=self._list_future)
        self.get_post = AsyncMock(side_effect=self._get)

    async def _list_future(self):
        return list(self.future)

    async def _get(self, wp_id):
        return self.stored[wp_id]

    async def _schedule(self, **kw):
        post = dict(self.post_template or rendered(), status="future", date_gmt=kw["date"])
        self.stored[77] = post
        self.future.append({"id": 77, "slug": kw["slug"], "status": "future", "date_gmt": kw["date"]})
        return {"wp_post_id": 77, "wp_url": "https://blog.example.com/x/", "status": "future"}

    post_template = None

    async def _publish(self, **kw):
        if self.public is not None and self.post is not None:
            self.public.live[77] = self.post
        return {"wp_post_id": 77, "wp_url": "https://blog.example.com/x/", "status": "publish"}

    async def _update(self, post_id, wp_post_id, fields):
        assert fields == {"status": "draft"}
        if self.public is not None:
            self.public.live.pop(wp_post_id, None)
        if wp_post_id in self.stored:
            self.stored[wp_post_id] = dict(self.stored[wp_post_id], status="draft")
        self.future = [p for p in self.future if p["id"] != wp_post_id]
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

