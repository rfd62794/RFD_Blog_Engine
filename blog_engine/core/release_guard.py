"""
blog_engine/core/release_guard.py

Content rules for a release bundle (docs/directives/Blog_Gated_Publish_Directive.md
section 3.2). Pure functions: no I/O, no network.

check_bundle() returns reasons; an empty list means the bundle may be released.
Each reason names the file, the rule and the line. A reason NEVER contains the
text that matched.
"""

import html as html_lib
import ipaddress
import re
from html.parser import HTMLParser

from blog_engine.core import content_guard

META_KEYS = {"title", "slug", "excerpt", "categories", "category_name", "tags"}
BUNDLE_FILES = {"meta.json", "post.html", "evidence.md"}
ALLOWED_TAGS = {
    "p", "h2", "h3", "h4", "ul", "ol", "li", "a", "em", "strong", "code", "pre",
    "blockquote", "br", "hr", "table", "thead", "tbody", "tr", "th", "td",
}
_SLUG = re.compile(r"[a-z0-9-]+")
_CODE_CLASS = re.compile(r"language-[A-Za-z0-9_+#.-]+")
_VERIFY = re.compile(r"\[VERIFY", re.IGNORECASE)

_SECRET_PATTERNS = [
    ("access token", re.compile(
        r"\bghp_[A-Za-z0-9]{10,}|\bgithub_pat_[A-Za-z0-9_]{10,}|\bsk-[A-Za-z0-9_-]{16,}"
        r"|\bAKIA[0-9A-Z]{12,}|\bAIza[0-9A-Za-z_-]{20,}|\bxox[abprs]-[A-Za-z0-9-]{8,}")),
    ("private key block", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
    ("credential assignment", re.compile(r"\b(?:password|api_key)\s*=\s*\S+", re.IGNORECASE)),
]
_IPV4 = re.compile(r"(?<![\d.])(?:\d{1,3}\.){3}\d{1,3}(?![\d.])")
_PRIVATE_NETS = [ipaddress.ip_network(n) for n in
                 ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "100.64.0.0/10")]
_PUBLISHED_PATTERNS = [
    ("email address", re.compile(r"[A-Za-z0-9._%+-]{1,64}@[A-Za-z0-9-]{1,63}(?:\.[A-Za-z0-9-]{1,63}){1,8}")),
    ("phone number", re.compile(r"(?<!\d)(?:\+?1[\s.-]?)?\(?\d{3}\)?[\s.-]\d{3}[\s.-]\d{4}(?!\d)")),
    ("tailnet hostname", re.compile(r"\.ts\.net\b", re.IGNORECASE)),
    ("windows user path", re.compile(r"C:\\Users\\", re.IGNORECASE)),
    ("home directory path", re.compile(r"/home/[A-Za-z0-9_.-]+/")),
]


class _Allowlist(HTMLParser):
    """Collects (line, rule) problems and the text nodes of the document."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.problems = []
        self.nodes = []

    def _bad(self, rule):
        self.problems.append((self.getpos()[0], rule))

    def handle_starttag(self, tag, attrs):
        if tag not in ALLOWED_TAGS:
            self._bad("tag not in allow-list")
            return
        for name, value in attrs:
            if tag == "a" and name == "href" and (value or "").startswith("https://"):
                continue
            if tag in ("code", "pre") and name == "class" and _CODE_CLASS.fullmatch(value or ""):
                continue
            self._bad("attribute not in allow-list")

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)

    def handle_endtag(self, tag):
        if tag not in ALLOWED_TAGS:
            self._bad("tag not in allow-list")

    def handle_comment(self, data):
        self._bad("HTML comment")

    def handle_decl(self, decl):
        self._bad("declaration")

    def unknown_decl(self, data):
        self._bad("declaration")

    def handle_pi(self, data):
        self._bad("processing instruction")

    def handle_data(self, data):
        self.nodes.append(data)


def _scan(label, text, rule, pattern, out):
    for n, line in enumerate(text.splitlines() or [""], 1):
        if pattern.search(line):
            out.append(f"{label} line {n}: {rule}")


def _has_private_ip(line):
    for m in _IPV4.finditer(line):
        try:
            ip = ipaddress.ip_address(m.group(0))
        except ValueError:
            continue
        if any(ip in net for net in _PRIVATE_NETS):
            return True
    return False


def _is_int(v):
    return isinstance(v, int) and not isinstance(v, bool)


def _check_meta(meta, names, out):
    if not isinstance(meta, dict) or set(meta) != META_KEYS:
        out.append("meta.json line 1: keys are not exactly the six required keys")
        return False
    if not isinstance(meta["slug"], str) or not _SLUG.fullmatch(meta["slug"]):
        out.append("meta.json line 1: slug is not [a-z0-9-]+")
    cats, tags = meta["categories"], meta["tags"]
    if not isinstance(cats, list) or not cats or not all(_is_int(c) for c in cats):
        out.append("meta.json line 1: categories must be a list of at least one integer")
    if not isinstance(tags, list) or len(tags) < 3 or not all(_is_int(t) for t in tags):
        out.append("meta.json line 1: tags must be a list of at least three integers")
    for field in ("title", "excerpt", "category_name"):
        if not isinstance(meta[field], str):
            out.append(f"meta.json line 1: {field} must be a string")
    if names is not None and set(names) != BUNDLE_FILES:
        out.append("release folder line 1: must hold exactly meta.json, post.html and evidence.md")
    return True


def check_bundle(meta, html_text, evidence, terms, names=None) -> list[str]:
    """Return the reasons this bundle must not be released (empty = clean)."""
    out = []
    if not _check_meta(meta, names, out):
        return out
    html_text = html_text or ""
    evidence = evidence or ""
    title = meta["title"] if isinstance(meta["title"], str) else ""
    excerpt = meta["excerpt"] if isinstance(meta["excerpt"], str) else ""
    cat_name = meta["category_name"] if isinstance(meta["category_name"], str) else ""
    slug = meta["slug"] if isinstance(meta["slug"], str) else ""

    # The existing content guard quotes what it matched; keep the rule, drop the quote.
    draft = {"title": title, "content": html_text, "excerpt": excerpt,
             "categories": meta["categories"]}
    for reason in content_guard.check(draft):
        out.append("content_guard: " + re.sub(r"'[^']*'", "'...'", reason))
    for label, text in (("meta.json title", title), ("meta.json excerpt", excerpt),
                        ("post.html", html_text)):
        _scan(label, text, "[VERIFY marker", _VERIFY, out)

    parser = _Allowlist()
    parser.feed(html_text)
    parser.close()
    for line, rule in parser.problems:
        out.append(f"post.html line {line}: {rule}")

    published = [
        ("meta.json title", title),
        ("meta.json excerpt", excerpt),
        ("meta.json slug", slug),
        ("meta.json category_name", cat_name),
        ("post.html", html_text),
        ("post.html (unescaped)", html_lib.unescape(html_text)),
        ("post.html (text)", "".join(parser.nodes)),
        ("post.html (text, spaced)", " ".join(parser.nodes)),
    ]

    out.extend(scan_sources(published, terms, extra_secret_sources=[("evidence.md", evidence)],
                            extra_deny_sources=[("evidence.md", evidence)]))
    return list(dict.fromkeys(out))


def scan_sources(sources, terms, extra_secret_sources=(), extra_deny_sources=()) -> list[str]:
    """
    Deny terms, secret patterns and published-field patterns over (label, text)
    sources. An empty term list is itself a failure. Also used on the rendered
    public page by the post-check.
    """
    out = []
    clean_terms = [t for t in (terms or []) if t]
    if not clean_terms:
        out.append("policy/denylist.txt line 1: missing or has no terms (fails closed)")
    for term in clean_terms:
        pat = re.compile(r"(?<!\w)" + re.escape(term) + r"(?!\w)", re.IGNORECASE)
        for label, text in list(sources) + list(extra_deny_sources):
            _scan(label, text, "deny term matched", pat, out)
    for rule, pat in _SECRET_PATTERNS:
        for label, text in list(sources) + list(extra_secret_sources):
            _scan(label, text, rule, pat, out)
    for rule, pat in _PUBLISHED_PATTERNS:
        for label, text in sources:
            _scan(label, text, rule, pat, out)
    for label, text in sources:
        for n, line in enumerate(text.splitlines() or [""], 1):
            if _has_private_ip(line):
                out.append(f"{label} line {n}: private or carrier-grade-NAT IPv4 address")
    return out


def parse_terms(text) -> list[str]:
    """One term per line; blank lines and # comments are ignored."""
    terms = []
    for line in (text or "").splitlines():
        line = line.strip()
        if line and not line.startswith("#"):
            terms.append(line)
    return terms
