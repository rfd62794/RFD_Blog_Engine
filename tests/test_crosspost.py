"""Tests for the Dev.to cross-post job. Fake HTTP only: no network."""
import json
import logging
import os
from datetime import datetime, timedelta, timezone

import httpx
import pytest

from crosspost import __main__ as cp
from crosspost.convert import html_to_markdown
from crosspost.devto import normalize_tags
from crosspost.errors import CrosspostError, LedgerConflict
from crosspost.ledger import FileLedger, GcsLedger

KEY = "SECRET-KEY-VALUE-123"
SINCE = "2026-11-29T00:00:00"
NOW = datetime(2026, 12, 10, tzinfo=timezone.utc)


def mk_post(pid, date, status="publish", content="<p>Hello</p>", tags=(1,)):
    return {
        "id": pid, "date_gmt": date, "status": status,
        "link": f"https://blog.example/{pid}/", "slug": f"p{pid}",
        "title": {"rendered": f"Post &#8217;{pid}&#8217; &amp; more"},
        "content": {"rendered": content}, "tags": list(tags),
    }


class FakeHttp:
    def __init__(self, posts=(), remote=(), tags=None, create_status=201, create_responses=None,
                 drafts=(), publish_status=200, publish_keeps_draft=False):
        self.posts = {p["id"]: p for p in posts}
        self.remote = list(remote)
        self.drafts = dict(drafts)  # canonical url -> unpublished Dev.to article id
        self.publish_status = publish_status
        self.publish_keeps_draft = publish_keeps_draft
        self.publishes = []
        self.tags = tags or {1: "Compliance", 2: "my-tag", 3: "a_b", 4: "d", 5: "e", 6: "f"}
        self.create_status = create_status
        self.create_responses = list(create_responses or [])
        self.creates = []
        self.calls = []

    def request(self, method, url, **kw):
        self.calls.append((method, url))
        params = kw.get("params") or {}
        if url.endswith("/wp/v2/posts"):
            rows = sorted(
                (p for p in self.posts.values() if p["status"] == "publish"),
                key=lambda p: p["date_gmt"], reverse=True,
            )
            per = params["per_page"]
            chunk = rows[(params["page"] - 1) * per: params["page"] * per]
            if params["page"] > 1 and not chunk:
                return httpx.Response(400, json={"code": "rest_post_invalid_page_number"})
            return httpx.Response(200, json=chunk)
        if "/wp/v2/posts/" in url:
            p = self.posts.get(int(url.rsplit("/", 1)[1]))
            if p is None:
                return httpx.Response(404, json={})
            if p["status"] != "publish":
                return httpx.Response(401, json={})
            return httpx.Response(200, json=p)
        if url.endswith("/wp/v2/tags"):
            ids = [int(i) for i in params["include"].split(",")]
            return httpx.Response(200, json=[{"id": i, "name": self.tags[i]} for i in ids])
        if url.endswith("/articles/me/all"):
            assert kw["headers"]["api-key"] == KEY
            page = params["page"]
            rows = [{"canonical_url": u} for u in self.remote]
            rows += [{"id": i, "canonical_url": u, "published": False}
                     for u, i in self.drafts.items()]
            return httpx.Response(200, json=rows if page == 1 else [])
        if method == "PUT" and "/api/articles/" in url:
            assert kw["headers"]["api-key"] == KEY
            aid = int(url.rsplit("/", 1)[1])
            assert kw["json"] == {"article": {"published": True}}
            self.publishes.append(aid)
            if self.publish_status != 200:
                return httpx.Response(self.publish_status, json={"error": "x"})
            if self.publish_keeps_draft:
                return httpx.Response(200, json={"id": aid, "url": "u", "published_at": None})
            return httpx.Response(200, json={"id": aid, "url": f"https://dev.to/x/{aid}",
                                             "published_at": "2026-12-28T14:05:00Z"})
        if method == "POST" and url.endswith("/api/articles"):
            self.creates.append(kw["json"]["article"])
            if self.create_responses:
                return self.create_responses.pop(0)
            if self.create_status not in (200, 201):
                return httpx.Response(self.create_status, json={"error": "x"})
            return httpx.Response(201, json={"id": 900 + len(self.creates),
                                              "url": "https://dev.to/x/y"})
        raise AssertionError(f"unexpected call {method} {url}")


@pytest.fixture
def env(tmp_path):
    bf = tmp_path / "backfill.json"
    bf.write_text(json.dumps({"ids": [], "every_days": 3}))
    return {
        "CROSSPOST_SINCE": SINCE, "CROSSPOST_LIVE": "1", "DEVTO_API_KEY": KEY,
        "LEDGER_URI": f"file:{tmp_path / 'ledger.json'}", "WP_BASE_URL": "https://blog.example",
        "BACKFILL_FILE": str(bf),
    }


def set_backfill(env, ids, every_days=3):
    with open(env["BACKFILL_FILE"], "w") as fh:
        json.dump({"ids": ids, "every_days": every_days}, fh)


def ledger_of(env):
    return FileLedger(env["LEDGER_URI"][5:]).load()[0]["entries"]


def go(env, http, now=NOW):
    return cp.run(env, http, now=now, sleep=lambda s: None)


# ---- new posts
def test_cutoff_date(env):
    http = FakeHttp([mk_post(1, "2026-11-28T23:59:59"), mk_post(2, "2026-11-29T00:00:00")])
    go(env, http)
    assert [a["canonical_url"] for a in http.creates] == ["https://blog.example/2/"]


def test_only_old_posts_creates_nothing(env):
    http = FakeHttp([mk_post(1, "2026-11-20T00:00:00")])
    assert go(env, http) == "nothing to copy"
    assert http.creates == []


def test_ledger_skip(env):
    FileLedger(env["LEDGER_URI"][5:]).save(
        {"entries": [{"wp_id": 2, "link": "https://blog.example/2/", "status": "done",
                      "kind": "new", "created_at": NOW.isoformat()}]}, "0")
    http = FakeHttp([mk_post(2, "2026-12-01T00:00:00")])
    go(env, http)
    assert http.creates == []


def test_canonical_url_skip(env):
    http = FakeHttp([mk_post(2, "2026-12-01T00:00:00")], remote=["https://blog.example/2/"])
    go(env, http)
    assert http.creates == []


def test_dry_run_writes_nothing(env, caplog):
    env["CROSSPOST_LIVE"] = "0"
    http = FakeHttp([mk_post(2, "2026-12-01T00:00:00")])
    with caplog.at_level(logging.INFO, logger="crosspost"):
        assert "dry run" in go(env, http)
    assert http.creates == []
    assert not os.path.exists(env["LEDGER_URI"][5:])
    assert "DRY RUN" in caplog.text


def test_one_article_per_run_newest_first(env):
    http = FakeHttp([mk_post(2, "2026-12-01T00:00:00"), mk_post(3, "2026-12-02T00:00:00")])
    go(env, http)
    assert len(http.creates) == 1
    assert http.creates[0]["canonical_url"] == "https://blog.example/3/"
    go(env, http)  # next run takes the other one
    assert [a["canonical_url"] for a in http.creates][1] == "https://blog.example/2/"
    entries = ledger_of(env)
    assert [e["status"] for e in entries] == ["done", "done"]
    assert entries[0]["devto_id"] == 901


def test_title_unescaped_and_published(env):
    http = FakeHttp([mk_post(2, "2026-12-01T00:00:00")])
    go(env, http)
    assert http.creates[0]["title"] == "Post ’2’ & more"
    assert http.creates[0]["published"] is True


def test_four_tag_limit_and_normalisation(env):
    http = FakeHttp([mk_post(2, "2026-12-01T00:00:00", tags=(1, 2, 3, 4, 5, 6))])
    go(env, http)
    assert http.creates[0]["tags"] == ["compliance", "mytag", "ab", "d"]
    assert normalize_tags(["a-b", "c_d", "!!", "e", "f", "g"]) == ["ab", "cd", "e", "f"]


def test_failed_create_leaves_no_ledger_entry(env):
    http = FakeHttp([mk_post(2, "2026-12-01T00:00:00")], create_status=500)
    with pytest.raises(CrosspostError, match="HTTP 500"):
        go(env, http)
    assert ledger_of(env) == []


def test_ledger_conflict_creates_nothing(env, monkeypatch):
    real_save = FileLedger.save

    def racing_save(self, data, generation):
        # another run wrote the ledger between our read and our claim
        real_save(self, {"entries": [{"wp_id": 99, "link": "x", "status": "done"}]}, generation)
        return real_save(self, data, generation)

    monkeypatch.setattr(FileLedger, "save", racing_save)
    http = FakeHttp([mk_post(2, "2026-12-01T00:00:00")])
    with pytest.raises(LedgerConflict):
        go(env, http)
    assert http.creates == []


def test_main_exit_codes(env, caplog):
    http = FakeHttp([mk_post(2, "2026-12-01T00:00:00")], create_status=500)
    assert cp.main(env, http) == 1
    assert "FAILED: Dev.to create failed (HTTP 500)" in caplog.text
    assert KEY not in caplog.text
    del env["CROSSPOST_SINCE"]
    assert cp.main(env, FakeHttp()) == 1


def test_key_never_in_logs(env, caplog, capsys):
    http = FakeHttp([mk_post(2, "2026-12-01T00:00:00")])
    with caplog.at_level(logging.DEBUG):
        cp.main(env, http)
    http2 = FakeHttp([mk_post(3, "2026-12-02T00:00:00")], create_status=403)
    with caplog.at_level(logging.DEBUG):
        cp.main(env, http2)
    out = capsys.readouterr()
    assert KEY not in caplog.text and KEY not in out.err and KEY not in out.out


def test_retry_after_respected(env):
    waits = []
    http = FakeHttp(
        [mk_post(2, "2026-12-01T00:00:00")],
        create_responses=[httpx.Response(429, headers={"Retry-After": "7"}, json={}),
                          httpx.Response(201, json={"id": 5, "url": "u"})],
    )
    cp.run(env, http, now=NOW, sleep=waits.append)
    assert waits == [7.0] and len(http.creates) == 2
    assert ledger_of(env)[0]["devto_id"] == 5


def test_unfinished_claim_blocks(env):
    FileLedger(env["LEDGER_URI"][5:]).save(
        {"entries": [{"wp_id": 2, "link": "l", "status": "pending",
                      "created_at": (NOW - timedelta(seconds=60)).isoformat()}]}, "0")
    with pytest.raises(CrosspostError, match="unfinished"):
        go(env, FakeHttp())


def test_stale_claim_found_on_devto_is_marked_done(env):
    link = "https://blog.example/2/"
    FileLedger(env["LEDGER_URI"][5:]).save(
        {"entries": [{"wp_id": 2, "link": link, "status": "pending", "kind": "new",
                      "created_at": (NOW - timedelta(hours=1)).isoformat()}]}, "0")
    http = FakeHttp([mk_post(2, "2026-12-01T00:00:00")], remote=[link])
    assert "cleaned up 1" in go(env, http)
    assert ledger_of(env)[0]["status"] == "done"
    go(env, http)
    assert http.creates == []


def test_stale_claim_not_on_devto_is_dropped(env):
    FileLedger(env["LEDGER_URI"][5:]).save(
        {"entries": [{"wp_id": 2, "link": "https://blog.example/2/", "status": "pending",
                      "kind": "new", "created_at": (NOW - timedelta(hours=1)).isoformat()}]}, "0")
    http = FakeHttp([mk_post(2, "2026-12-01T00:00:00")])
    go(env, http)
    assert ledger_of(env) == [] and http.creates == []
    go(env, http)  # next run copies it normally
    assert len(http.creates) == 1


def test_since_format_normalised(env):
    env["CROSSPOST_SINCE"] = "2026-12-01T00:00:00Z"
    http = FakeHttp([mk_post(2, "2026-11-30T23:00:00"), mk_post(3, "2026-12-01T00:00:00")])
    go(env, http)
    assert [a["canonical_url"] for a in http.creates] == ["https://blog.example/3/"]
    env["CROSSPOST_SINCE"] = "Dec 1"
    with pytest.raises(CrosspostError, match="CROSSPOST_SINCE"):
        go(env, http)


def test_password_protected_post_never_copied(env):
    p = mk_post(2, "2026-12-01T00:00:00", content="")
    p["content"]["protected"] = True
    http = FakeHttp([p])
    assert go(env, http) == "nothing to copy"


def test_long_title_and_tags_trimmed(env):
    p = mk_post(2, "2026-12-01T00:00:00", tags=(7,))
    p["title"]["rendered"] = "T" * 200
    http = FakeHttp([p], tags={7: "x" * 40})
    go(env, http)
    assert len(http.creates[0]["title"]) == 128
    assert http.creates[0]["tags"] == ["x" * 30]


def test_draft_kept_unpublished_by_front_matter_is_an_error(env):
    link = "https://blog.example/2/"
    http = FakeHttp([mk_post(2, "2026-12-01T00:00:00")], drafts={link: 77},
                    publish_keeps_draft=True)
    with pytest.raises(CrosspostError, match="kept article 77 unpublished"):
        go(env, http)
    assert ledger_of(env) == []


# ---- conversion
def test_convert_elements():
    src = (
        "<h2>Title &amp; more</h2><p>A <strong>bold</strong> and <em>it</em> with "
        "<code>x_y</code> and <a href=\"https://a.b/c\">link</a>.</p>"
        "<ul><li>one</li><li>two</li></ul><ol><li>first</li><li>second</li></ol>"
        "<pre><code class=\"language-python\">print(1 &lt; 2)\n</code></pre>"
        "<p><img src=\"https://a.b/i.png\" alt=\"pic\"/></p>"
        "<table><tr><th>H</th></tr><tr><td>c &amp; d</td></tr></table>"
        "<blockquote><p>quoted</p></blockquote>"
    )
    md = html_to_markdown(src)
    assert "## Title & more" in md
    assert "**bold**" in md and "*it*" in md
    assert "`x_y`" in md
    assert "[link](https://a.b/c)" in md
    assert "- one\n- two" in md
    assert "1. first\n2. second" in md
    assert "```python\nprint(1 < 2)\n```" in md
    assert "![pic](https://a.b/i.png)" in md
    assert "<table><tr><th>H</th></tr><tr><td>c &amp; d</td></tr></table>" in md
    assert "> quoted" in md


def test_convert_liquid_escaping():
    md = html_to_markdown("<p>use {{ name }} and {% if x %}</p><pre>{{ a }}</pre>")
    assert "{% raw %}use {{ name }} and {% if x %}{% endraw %}" in md
    assert "```\n{{ a }}\n```" in md and "{% raw %}```" not in md  # Dev.to escapes code


def test_convert_lists_nested_and_paragraph_items():
    assert html_to_markdown("<ul><li>A<ul><li>B</li></ul></li><li>C</li></ul>") == (
        "- A\n    - B\n- C\n")
    assert html_to_markdown("<ul><li><p>one</p></li><li><p>two</p></li></ul>") == (
        "- one\n- two\n")
    assert html_to_markdown("<ol><li>x</li><li>y<ol><li>z</li></ol></li></ol>") == (
        "1. x\n2. y\n    1. z\n")


def test_convert_angle_brackets_in_prose_and_inline_code():
    md = html_to_markdown("<p>the &lt;div&gt; tag and <code>a&lt;b {{ c }}</code></p>")
    assert "the &lt;div&gt; tag" in md
    assert "`a<b {{ c }}`" in md


# ---- backfill
OLD = "2026-10-01T00:00:00"


def test_empty_backfill_copies_nothing(env):
    http = FakeHttp([mk_post(10, OLD)])
    assert go(env, http) == "nothing to copy"
    assert http.creates == []


def test_backfill_order_and_opening_line(env):
    set_backfill(env, [11, 10])
    http = FakeHttp([mk_post(10, OLD), mk_post(11, "2026-10-05T00:00:00")])
    go(env, http)
    assert http.creates[0]["canonical_url"] == "https://blog.example/11/"
    assert http.creates[0]["body_markdown"].startswith(
        "Originally published on 2026-10-05 on my blog.\n\n")
    assert ledger_of(env)[0]["kind"] == "backfill"


def test_backfill_spacing(env):
    set_backfill(env, [10, 11], every_days=3)
    http = FakeHttp([mk_post(10, OLD), mk_post(11, "2026-10-05T00:00:00")])
    go(env, http, now=NOW)
    assert len(http.creates) == 1
    assert go(env, http, now=NOW + timedelta(days=2)) == "nothing to copy"
    assert len(http.creates) == 1
    go(env, http, now=NOW + timedelta(days=3))
    assert len(http.creates) == 2
    assert http.creates[1]["canonical_url"] == "https://blog.example/11/"


def test_new_post_takes_priority_over_backfill(env):
    set_backfill(env, [10])
    http = FakeHttp([mk_post(10, OLD), mk_post(2, "2026-12-01T00:00:00")])
    go(env, http)
    assert http.creates[0]["canonical_url"] == "https://blog.example/2/"
    assert not http.creates[0]["body_markdown"].startswith("Originally")
    # a new post does not consume the backfill spacing
    assert all(e["kind"] == "new" for e in ledger_of(env))


def test_backfill_skips_hidden_and_copied(env, caplog):
    set_backfill(env, [10, 11, 12, 13])
    http = FakeHttp(
        [mk_post(10, OLD, status="draft"), mk_post(11, OLD), mk_post(12, OLD),
         mk_post(13, OLD)],
        remote=["https://blog.example/11/"],
    )
    # 12 is already in the ledger; 99-style missing id is covered by 404 below
    FileLedger(env["LEDGER_URI"][5:]).save(
        {"entries": [{"wp_id": 12, "link": "https://blog.example/12/", "status": "done",
                      "kind": "new", "created_at": NOW.isoformat()}]}, "0")
    set_backfill(env, [404, 10, 11, 12, 13])
    with caplog.at_level(logging.INFO, logger="crosspost"):
        go(env, http)
    assert [a["canonical_url"] for a in http.creates] == ["https://blog.example/13/"]
    assert "not publicly readable" in caplog.text


def test_backfill_list_without_old_posts_never_copies_unlisted(env):
    set_backfill(env, [10])
    http = FakeHttp([mk_post(10, OLD), mk_post(11, OLD)])
    go(env, http)
    go(env, http, now=NOW + timedelta(days=30))
    assert [a["canonical_url"] for a in http.creates] == ["https://blog.example/10/"]


# ---- GCS backend (fake client)
class FakeGcs:
    def __init__(self):
        self.gen = None
        self.body = b""

    def request(self, method, url, **kw):
        if "metadata.google.internal" in url:
            return httpx.Response(200, json={"access_token": "tok"})
        if method == "GET" and "alt" not in (kw.get("params") or {}):
            if self.gen is None:
                return httpx.Response(404, json={})
            return httpx.Response(200, json={"generation": str(self.gen)})
        if method == "GET":
            return httpx.Response(200, content=self.body)
        want = kw["params"]["ifGenerationMatch"]
        if want != str(self.gen or 0):
            return httpx.Response(412, json={})
        self.gen = (self.gen or 0) + 1
        self.body = kw["content"]
        return httpx.Response(200, json={"generation": str(self.gen)})


def test_gcs_ledger_precondition():
    led = GcsLedger("b", "ledger.json", FakeGcs())
    data, gen = led.load()
    assert data == {"entries": []} and gen == "0"
    gen2 = led.save({"entries": [1]}, gen)
    with pytest.raises(LedgerConflict):
        led.save({"entries": [2]}, gen)  # stale generation
    assert led.load() == ({"entries": [1]}, gen2)


# ---- an unpublished Dev.to draft already points at the post
def test_existing_draft_is_published_not_duplicated(env):
    link = "https://blog.example/2/"
    http = FakeHttp([mk_post(2, "2026-12-01T00:00:00")], drafts={link: 5343597})
    assert "published existing Dev.to draft" in go(env, http)
    assert http.creates == []
    assert http.publishes == [5343597]
    entries = ledger_of(env)
    assert entries[0]["status"] == "done" and entries[0]["devto_draft"] is True
    assert entries[0]["devto_id"] == 5343597
    go(env, http)  # the ledger now covers it: nothing more is sent
    assert http.publishes == [5343597] and http.creates == []


def test_existing_draft_matches_without_trailing_slash(env):
    http = FakeHttp([mk_post(2, "2026-12-01T00:00:00")],
                    drafts={"https://BLOG.example/2": 77})
    go(env, http)
    assert http.publishes == [77] and http.creates == []


def test_existing_draft_dry_run_sends_nothing(env, caplog):
    env["CROSSPOST_LIVE"] = "0"
    http = FakeHttp([mk_post(2, "2026-12-01T00:00:00")], drafts={"https://blog.example/2/": 77})
    with caplog.at_level(logging.INFO, logger="crosspost"):
        go(env, http)
    assert http.publishes == [] and http.creates == []
    assert "would publish existing Dev.to draft 77" in caplog.text


def test_failed_draft_publish_leaves_no_ledger_entry(env):
    http = FakeHttp([mk_post(2, "2026-12-01T00:00:00")],
                    drafts={"https://blog.example/2/": 77}, publish_status=500)
    with pytest.raises(CrosspostError):
        go(env, http)
    assert ledger_of(env) == []
    assert http.creates == []


def test_published_copy_wins_over_draft(env):
    link = "https://blog.example/2/"
    http = FakeHttp([mk_post(2, "2026-12-01T00:00:00")], remote=[link], drafts={link: 77})
    go(env, http)
    assert http.publishes == [] and http.creates == []


def test_backfill_never_publishes_a_draft(env):
    set_backfill(env, [5])
    http = FakeHttp([mk_post(5, "2026-10-01T00:00:00")], drafts={"https://blog.example/5/": 77})
    assert go(env, http) == "nothing to copy"
    assert http.publishes == [] and http.creates == []
