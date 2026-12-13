"""
tests/test_release_guard.py

Content rules for a release bundle. Each rule fails on a planted bundle, passes
on a clean one, and no reason echoes the planted text. Deny terms are invented.
"""

import copy

import pytest

from blog_engine.core.release_guard import check_bundle, parse_terms

TERMS = ["zorblax", "quuxcorp"]
CLEAN_META = {
    "title": "Fixing a flaky test",
    "slug": "fixing-a-flaky-test",
    "excerpt": "How a retry hid a real bug.",
    "categories": [4],
    "category_name": "Dev Notes",
    "tags": [1, 2, 3],
}
CLEAN_HTML = (
    '<h2>The bug</h2>\n<p>A retry hid it. See <a href="https://example.com/x">notes</a>.</p>\n'
    '<pre class="language-python"><code class="language-python">print(1)</code></pre>\n'
)
CLEAN_EVIDENCE = "Source: my own test run on a laptop."
NAMES = ["meta.json", "post.html", "evidence.md"]


def run(meta=None, html=CLEAN_HTML, evidence=CLEAN_EVIDENCE, terms=TERMS, names=NAMES):
    m = copy.deepcopy(CLEAN_META)
    m.update(meta or {})
    return check_bundle(m, html, evidence, terms, names)


def test_rules_clean_bundle_passes():
    assert run() == []


# (label, kwargs, planted text that must never appear in a reason)
PLANTED = [
    ("placeholder", {"html": "<p>[ROBERT: fill me]</p>"}, "fill me"),
    ("todo", {"html": "<p>[TODO later]</p>"}, "later"),
    ("verify", {"html": "<p>x [VERIFY: 5 users]</p>"}, "5 users"),
    ("empty excerpt", {"meta": {"excerpt": ""}}, None),
    ("deny term in title", {"meta": {"title": "Notes on Zorblax"}}, "zorblax"),
    ("deny term in slug", {"meta": {"slug": "zorblax-notes"}}, "zorblax"),
    ("deny term in category", {"meta": {"category_name": "QuuxCorp"}}, "quuxcorp"),
    ("deny term in html", {"html": "<p>we use zorblax daily</p>"}, "zorblax"),
    ("deny term via entity", {"html": "<p>zor&#98;lax</p>"}, "zor"),
    ("deny term split by tag", {"html": "<p>zor<em>blax</em></p>"}, "zor"),
    ("github token", {"html": "<p>ghp_abcdefghijklmnop1234</p>"}, "ghp_abcdef"),
    ("sk token", {"html": "<p>sk-abcdefghijklmnopqrstuv</p>"}, "sk-abcdef"),
    ("aws key", {"html": "<p>AKIAABCDEFGHIJKLMNOP</p>"}, "AKIAABC"),
    ("slack token", {"html": "<p>xoxb-12345678-abcdef</p>"}, "xoxb-1"),
    ("private key", {"html": "<p>-----BEGIN RSA PRIVATE KEY-----</p>"}, "BEGIN RSA"),
    ("password assign", {"html": "<p>password=hunter2hunter2</p>"}, "hunter2"),
    ("secret in evidence", {"evidence": "token ghp_abcdefghijklmnop1234"}, "ghp_abcdef"),
    ("email", {"html": "<p>mail jane.doe@example.org</p>"}, "jane.doe"),
    ("phone", {"html": "<p>call 555-867-5309</p>"}, "867-5309"),
    ("private ipv4 10/8", {"html": "<p>host 10.20.30.40</p>"}, "10.20.30.40"),
    ("private ipv4 172.16/12", {"html": "<p>host 172.31.4.5</p>"}, "172.31.4.5"),
    ("private ipv4 192.168", {"html": "<p>host 192.168.1.9</p>"}, "192.168.1.9"),
    ("cgnat ipv4", {"html": "<p>host 100.100.1.2</p>"}, "100.100.1.2"),
    ("tailnet", {"html": "<p>box.tail1234.ts.net</p>"}, "tail1234"),
    ("windows path", {"html": "<p>C:\\Users\\jdoe\\x</p>"}, "jdoe"),
    ("home path", {"html": "<p>/home/jdoe/src</p>"}, "jdoe"),
    ("script tag", {"html": "<script>alert('xss9')</script>"}, "xss9"),
    ("img tag", {"html": '<img src="https://e.com/a.png">'}, "a.png"),
    ("iframe", {"html": '<iframe src="https://e.com/frm1"></iframe>'}, "frm1"),
    ("form", {"html": "<form><p>x</p></form>"}, None),
    ("style tag", {"html": "<style>p{color:red}</style>"}, "color:red"),
    ("html comment", {"html": "<!-- secretnote77 --><p>x</p>"}, "secretnote77"),
    ("onclick attr", {"html": '<p onclick="evil88()">x</p>'}, "evil88"),
    ("http href", {"html": '<a href="http://example.com/plain">x</a>'}, "plain"),
    ("javascript href", {"html": '<a href="javascript:bad99()">x</a>'}, "bad99"),
    ("bad class", {"html": '<p class="language-python">x</p>'}, None),
    ("extra meta key", {"meta": {"author": "me"}}, None),
    ("bad slug", {"meta": {"slug": "Bad Slug!"}}, "Bad Slug"),
    ("no categories", {"meta": {"categories": []}}, None),
    ("string category", {"meta": {"categories": ["Dev"]}}, None),
    ("two tags", {"meta": {"tags": [1, 2]}}, None),
    ("extra file", {"names": NAMES + ["notes.txt"]}, "notes.txt"),
    ("missing file", {"names": ["meta.json", "post.html"]}, None),
]


@pytest.mark.parametrize("label,kwargs,planted", PLANTED, ids=[p[0] for p in PLANTED])
def test_rules(label, kwargs, planted):
    reasons = run(**kwargs)
    assert reasons, f"{label}: expected a refusal"
    if planted:
        joined = "\n".join(reasons).lower()
        assert planted.lower() not in joined, f"{label}: reason echoes planted text"


def test_rules_empty_denylist_fails_closed():
    assert any("denylist" in r for r in run(terms=[]))
    assert any("denylist" in r for r in run(terms=None))


def test_rules_reasons_name_file_and_line():
    reasons = run(html="<p>ok</p>\n<p>we use zorblax</p>")
    assert any(r.startswith("post.html line 2:") and "deny term" in r for r in reasons)


def test_rules_deny_term_is_whole_word_and_case_insensitive():
    assert run(html="<p>ZORBLAX here</p>")
    assert run(html="<p>zorblaxes everywhere</p>") == []


def test_rules_public_pattern_not_applied_to_evidence():
    # evidence is never published: an email there is fine, a token is not
    assert run(evidence="ask jane@example.org") == []


def test_parse_terms_skips_comments_and_blanks():
    assert parse_terms("# note\n\nZorblax\n  quuxcorp  \n") == ["Zorblax", "quuxcorp"]
    assert parse_terms("# only a comment\n") == []
    assert parse_terms(None) == []
