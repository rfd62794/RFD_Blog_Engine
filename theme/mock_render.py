#!/usr/bin/env python3
"""Render a STATIC MOCK of the rfd-blog theme from its own templates, for screenshots.

WordPress is not available on this machine, so this is NOT a WordPress render. It parses the block
templates and parts in theme/rfd-blog/, expands the dynamic blocks (query loop, post fields, categories,
search, pagination, template parts) with sample content in the markup WordPress core produces, applies
the same class additions functions.php makes, and links the vendored kit CSS, the shared site-tokens.css
(https://rfditservices.com/site-tokens.css, or a local copy named by RFD_SITE_TOKENS) and style.css. What it
cannot show: WordPress global styles generated from theme.json, parent-theme CSS, core block CSS, real
featured images, plugins. Treat it as a layout and look check only.

Usage: python theme/mock_render.py OUT_DIR [dark|light ...]
Writes OUT_DIR/{home,single,archive,search,404}-{dark,light}.html, linked to the theme folder in place.
"""

import json
import os
import re
import sys
from pathlib import Path

THEME = Path(__file__).resolve().parent / "rfd-blog"
TOKEN = re.compile(r"<!--\s*(/)?wp:([a-z0-9/-]+)\s*(\{.*?\})?\s*(/)?-->", re.S)
BTN = "rfd-btn rfd-btn--secondary rfd-btn--sm"

POSTS = [
    ("9,778 Commits in 36 Days. Half of Them Were the Queue Talking to Itself.", "AI &amp; Automation", "agents-automation", "building",
     "My agent harness made 9,778 commits in 36 days. About half were the queue moving its own files.", "December 1, 2026"),
    ("Designing a Game With AI as the Builder and Me as the Captain", "Game Development", "games", "building",
     "I set the design for my fish game, an AI agent priced it against the code, and six days later the plan had changed.", "November 29, 2026", "noimg"),
    ("How to Enforce TCPA Calling Hours by State in Your Dialer", "Contact Center", "contact-center", "consulting",
     "Federal TCPA hours are 8 a.m. to 9 p.m. at the called party's location. Florida is 8 to 8 with a cap.", "November 24, 2026"),
]
CATEGORIES = ["AI &amp; Automation", "Contact Center", "Developer Life", "Game Development", "Uncategorized"]


def parse(text: str):
    root = {"name": None, "attrs": {}, "inner": []}
    stack, pos = [root], 0
    for m in TOKEN.finditer(text):
        if m.start() > pos:
            stack[-1]["inner"].append(text[pos:m.start()])
        pos = m.end()
        closing, name, attrs, selfclose = m.group(1), m.group(2), m.group(3), m.group(4)
        if closing:
            stack.pop()
            continue
        node = {"name": name, "attrs": json.loads(attrs) if attrs else {}, "inner": []}
        stack[-1]["inner"].append(node)
        if not selfclose:
            stack.append(node)
    if pos < len(text):
        stack[-1]["inner"].append(text[pos:])
    return root


def img_svg(title: str, w=1200, h=630) -> str:
    """Stand-in for the blog's tinted-top PNG featured images (1200x630, dark card with a top band)."""
    svg = (f"<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 {w} {h}'><rect width='{w}' height='{h}' fill='#0b1220'/>"
           f"<rect width='{w}' height='60' fill='#93b4ff' opacity='0.55'/><rect x='80' y='200' width='700' height='24' rx='6' fill='#a3aec6'/>"
           f"<rect x='80' y='250' width='560' height='24' rx='6' fill='#a3aec6'/></svg>")
    return "data:image/svg+xml;utf8," + svg.replace("#", "%23").replace("<", "%3C").replace(">", "%3E")


class Ctx:
    def __init__(self, kind, post=None, nav=None, lane=None):
        self.kind, self.post, self.nav, self.lane = kind, post, nav, lane


def cls(node, base=""):
    extra = node["attrs"].get("className", "")
    return " ".join(x for x in (base, extra) if x)


def render_inner(node, ctx):
    return "".join(x if isinstance(x, str) else render(x, ctx) for x in node["inner"])


def render_file(path: Path, ctx):
    text = path.read_text(encoding="utf-8")
    text = re.sub(r"^<\?php.*?\?>\s*", "", text, flags=re.S)
    return render_inner(parse(text), ctx)


def mark_current(html: str, key):
    def sub(m):
        tag, k = m.group(0), m.group(1)
        tag = re.sub(r'\s*data-rfd-nav="[^"]*"', "", tag)
        if key and k == key:
            tag = tag.replace("<a ", '<a aria-current="page" ', 1)
        return tag
    return re.sub(r'<a [^>]*data-rfd-nav="([^"]*)"[^>]*>', sub, html)


def render(node, ctx):
    n, a, p = node["name"], node["attrs"], ctx.post
    if n == "template-part":
        tag = a.get("tagName", "div")
        inner = render_file(THEME / "parts" / f"{a['slug']}.html", ctx)
        if a["slug"] == "header":
            inner = mark_current(inner, ctx.nav)
        return f'<{tag} class="wp-block-template-part {a.get("className", "")}">{inner}</{tag}>'
    if n == "pattern":
        return render_file(THEME / "patterns" / (a["slug"].split("/")[1] + ".php"), ctx)
    if n == "post-template":
        items = POSTS if ctx.kind in ("home", "archive", "search", "lane") else []
        lis = "".join(f'<li class="wp-block-post post type-post lane-{ps[3]}">{render_inner(node, Ctx(ctx.kind, ps, ctx.nav))}</li>' for ps in items)
        return f'<ul class="wp-block-post-template {a.get("className", "")} is-layout-flow">{lis}</ul>'
    if n == "query-no-results":
        return ""
    if n == "query-pagination":
        return f'<nav class="wp-block-query-pagination is-layout-flex" aria-label="Pagination">{render_inner(node, ctx)}</nav>'
    if n == "query-pagination-previous":
        return f'<a href="#" rel="prev" class="wp-block-query-pagination-previous {BTN}">Previous Page</a>'
    if n == "query-pagination-next":
        return f'<a href="#" rel="next" class="wp-block-query-pagination-next {BTN}">Next Page</a>'
    if n == "query-pagination-numbers":
        return (f'<div class="wp-block-query-pagination-numbers"><span aria-current="page" class="page-numbers current {BTN}">1</span>'
                f'<a class="page-numbers {BTN}" href="#">2</a><a class="page-numbers {BTN}" href="#">3</a></div>')
    if n == "post-featured-image":
        if len(p) > 6 and p[6] == "noimg":
            return ""  # WordPress renders nothing for a post without a featured image
        ar = a.get("aspectRatio", "16/9")
        return (f'<figure class="wp-block-post-featured-image"><img src="{img_svg(p[0])}" alt="" '
                f'style="aspect-ratio:{ar};object-fit:cover;width:100%;"></figure>')
    if n == "post-terms":
        return f'<div class="taxonomy-category wp-block-post-terms"><a href="#" rel="tag" class="rfd-tag">{p[1]}</a></div>'
    if n == "post-title":
        lvl = a.get("level", 2)
        t = p[0] if p else "Post title"
        inner = f'<a href="#" target="_self">{t}</a>' if a.get("isLink") else t
        return f'<h{lvl} class="wp-block-post-title {a.get("className", "")}">{inner}</h{lvl}>'
    if n == "post-excerpt":
        return f'<div class="wp-block-post-excerpt {a.get("className", "")}"><p class="wp-block-post-excerpt__excerpt">{p[4]}</p></div>'
    if n == "post-date":
        return f'<div class="wp-block-post-date"><time datetime="2026-12-01">{p[5]}</time></div>'
    if n == "post-time-to-read":
        return '<div class="wp-block-post-time-to-read">6 minutes</div>'
    if n == "avatar":
        s = a.get("size", 40)
        return f'<div class="wp-block-avatar {a.get("className", "")}"><img width="{s}" height="{s}" alt="" src="{img_svg("a", 96, 96)}"></div>'
    if n == "post-author-name":
        lvl = a.get("level")
        return f'<{"h%d" % lvl if lvl else "p"} class="wp-block-post-author-name">Robert Dugger</{"h%d" % lvl if lvl else "p"}>'
    if n == "post-author-biography":
        return '<div class="wp-block-post-author-biography">Contact-center automation engineer. Builds games and agents on the side.</div>'
    if n == "post-content":
        return f'<div class="entry-content wp-block-post-content {a.get("className", "")}">{SAMPLE_BODY}</div>'
    if n == "comments":
        return f'<div class="wp-block-comments {a.get("className", "")}">{render_inner(node, ctx)}</div>'
    if n == "comments-title":
        return '<h2 class="wp-block-comments-title">2 responses</h2>'
    if n == "comment-template":
        return '<ol class="wp-block-comment-template">' + "".join(f'<li class="comment">{render_inner(node, ctx)}</li>' for _ in range(2)) + "</ol>"
    if n == "comment-author-name":
        return '<div class="wp-block-comment-author-name">Sam Reader</div>'
    if n == "comment-date":
        return '<div class="wp-block-comment-date"><time>November 25, 2026</time></div>'
    if n == "comment-content":
        return '<div class="wp-block-comment-content"><p>Useful table. Does it cover the cell-phone area code mismatch?</p></div>'
    if n == "comment-reply-link":
        return '<div class="reply wp-block-comment-reply-link"><a rel="nofollow" class="comment-reply-link" href="#">Reply</a></div>'
    if n == "comments-pagination":
        return f'<nav class="wp-block-comments-pagination is-layout-flex">{render_inner(node, ctx)}</nav>'
    if n in ("comments-pagination-previous", "comments-pagination-next"):
        return f'<a href="#" class="wp-block-comments-pagination-{n.split("-")[-1]} {BTN}">{"Older" if "previous" in n else "Newer"} comments</a>'
    if n == "comments-pagination-numbers":
        return f'<div class="wp-block-comments-pagination-numbers"><span aria-current="page" class="page-numbers current">1</span><a class="page-numbers {BTN}" href="#">2</a></div>'
    if n == "post-comments-form":
        return ('<div class="comment-respond wp-block-post-comments-form"><h3 class="comment-reply-title">Leave a Reply</h3><form class="comment-form">'
                '<p class="comment-form-comment"><label class="rfd-label" for="c">Comment</label><textarea class="rfd-textarea" id="c" rows="4"></textarea></p>'
                '<p class="comment-form-author"><label class="rfd-label" for="a">Name</label><input class="rfd-input" id="a" type="text"></p>'
                '<p class="comment-form-email"><label class="rfd-label" for="e">Email</label><input class="rfd-input" id="e" type="email"></p>'
                '<p class="form-submit"><input class="submit rfd-btn rfd-btn--primary" type="submit" value="Post Comment"></p></form></div>')
    if n == "query-title":
        t = {"archive": "Contact Center", "search": "Search results for: dialer"}.get(a.get("type"), "Archive")
        return f'<h1 class="wp-block-query-title">{t}</h1>'
    if n == "term-description":
        return f'<div class="wp-block-term-description {a.get("className", "")}"><p>Notes on running dialers, lists and compliance.</p></div>'
    if n == "categories":
        lis = ""
        if ctx.kind == "home":
            lis += '<li class="cat-item cat-item-all"><a class="rfd-tag rfd-tag--accent" href="#">All</a></li>'
        lis += "".join(f'<li class="cat-item"><a href="#" class="rfd-tag">{c}</a></li>' for c in CATEGORIES)
        return f'<ul class="wp-block-categories-list wp-block-categories {a.get("className", "")}">{lis}</ul>'
    if n == "search":
        return ('<form role="search" method="get" class="wp-block-search__button-outside wp-block-search"><div class="wp-block-search__inside-wrapper">'
                '<input class="wp-block-search__input rfd-input" placeholder="Search the notes" value="" type="search" name="s" required aria-label="Search">'
                '<button class="wp-block-search__button wp-element-button rfd-btn rfd-btn--primary" type="submit">Search</button></div></form>')
    return render_inner(node, ctx)


SAMPLE_BODY = """<p>Federal TCPA hours are 8 a.m. to 9 p.m. at the called party's location. Some states are tighter, so the dialer needs a table, not a guess.</p>
<h2 class="wp-block-heading">The rule your dialer has to enforce</h2>
<p>Look up the called number's area code, map it to a state, then compare the local time against that state's window. See the <a href="#">state table</a>.</p>
<ul class="wp-block-list"><li>Florida: 8 a.m. to 8 p.m., with a three-calls-in-24-hours cap.</li><li>Oklahoma: 8 a.m. to 8 p.m.</li><li>Everywhere else: 8 a.m. to 9 p.m.</li></ul>
<blockquote class="wp-block-quote"><p>Check the called party's time, not yours.</p></blockquote>
<pre class="wp-block-code"><code>if not within_window(state, now_local):
    skip(lead)</code></pre>
<p><a class="rfd-btn rfd-btn--primary" href="#">Download the state table</a> <a class="rfd-tag" href="#">tcpa</a></p>
<p>Inline <code>within_window</code> is the whole function, and <kbd>Ctrl</kbd> + <kbd>F</kbd> finds it.</p>
<figure class="wp-block-table"><table><thead><tr><th>State</th><th>From</th><th>To</th></tr></thead><tbody><tr><td>Florida</td><td>8 a.m.</td><td>8 p.m.</td></tr><tr><td>Texas</td><td>9 a.m. (Sun noon)</td><td>9 p.m.</td></tr></tbody></table></figure>"""

PAGES = {
    "home": ("home.html", Ctx("home", nav="latest")),
    "single": ("single.html", Ctx("single", post=POSTS[2], nav="consulting")),
    "archive": ("archive.html", Ctx("archive", nav="consulting")),
    "search": ("search.html", Ctx("search", nav=None)),
    "404": ("404.html", Ctx("404", nav=None)),
}


SITE_TOKENS_URL = "https://rfditservices.com/site-tokens.css"


def site_tokens_href() -> str:
    """The shared site-tokens.css, after the kit as functions.php enqueues it. RFD_SITE_TOKENS may name a local
    copy (for example the site repo's static/site-tokens.css) so an offline mock shows the Emerald accent too."""
    local = os.environ.get("RFD_SITE_TOKENS")
    return f"file:///{Path(local).resolve().as_posix().lstrip('/')}" if local else SITE_TOKENS_URL


def page(name, theme, out: Path):
    tpl, ctx = PAGES[name]
    body_cls = "rfd-base wp-singular" + (f" lane-{ctx.post[3]}" if ctx.post else "")
    body = render_file(THEME / "templates" / tpl, ctx)
    rel = Path(THEME).resolve().as_posix()
    css = "".join(f'<link rel="stylesheet" href="file:///{rel}/assets/site-kit/{c}.css">' for c in ("tokens", "fonts", "components", "doors"))
    css += f'<link rel="stylesheet" href="{site_tokens_href()}">'
    html = (f'<!doctype html><html lang="en" data-theme="{theme}"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">'
            f'<meta name="color-scheme" content="dark light"><title>MOCK {name}</title>{css}<link rel="stylesheet" href="file:///{rel}/style.css"></head>'
            f'<body class="{body_cls}"><div class="wp-site-blocks">{body}</div>'
            f'<script src="file:///{rel}/assets/site-kit/theme-toggle.js"></script></body></html>')
    f = out / f"{name}-{theme}.html"
    f.write_text(html, encoding="utf-8")
    return f


def main(argv):
    out = Path(argv[1])
    out.mkdir(parents=True, exist_ok=True)
    themes = argv[2:] or ["dark", "light"]
    for name in PAGES:
        for t in themes:
            print(page(name, t, out))


if __name__ == "__main__":
    main(sys.argv)
