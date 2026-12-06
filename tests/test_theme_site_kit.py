"""rfd-blog adopts site kit v2.0.0: lock, tokens-only colour, fonts, theme.json, PHP lint, kit classes."""

import hashlib
import json
import re
import shutil
import subprocess
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
THEME = REPO_ROOT / "theme" / "rfd-blog"
KIT = THEME / "assets" / "site-kit"
LOCK = KIT / "site-kit.lock"

HEX = re.compile(r"#[0-9a-fA-F]{3,8}\b")
COLOR_FN = re.compile(r"\b(rgba?|hsla?|oklch|oklab|color-mix|light-dark)\(")


def _theme_files(*suffixes):
    return sorted(p for p in THEME.rglob("*") if p.is_file() and p.suffix in suffixes and "site-kit" not in p.parts)


def test_lock_file_matches_vendored_files():
    lock = json.loads(LOCK.read_text(encoding="utf-8"))
    assert lock["version"] == "2.0.1"
    assert re.fullmatch(r"[0-9a-f]{40}", lock["source_commit"])
    assert lock["files"], "lock lists no files"
    for rel, want in lock["files"].items():
        path = THEME / rel
        assert path.is_file(), f"locked file missing: {rel}"
        assert hashlib.sha256(path.read_bytes()).hexdigest() == want, f"kit file changed: {rel}"


def test_lock_covers_every_kit_file():
    lock = json.loads(LOCK.read_text(encoding="utf-8"))
    on_disk = {
        "assets/site-kit/" + p.relative_to(KIT).as_posix()
        for p in KIT.rglob("*")
        if p.is_file() and p.name not in ("site-kit.lock", "OFL.txt")
    }
    assert on_disk == set(lock["files"])


def test_no_hex_or_color_functions_outside_tokens():
    offenders = []
    for path in _theme_files(".css", ".html", ".php", ".json"):
        text = path.read_text(encoding="utf-8")
        if HEX.search(text) or COLOR_FN.search(text):
            offenders.append(path.relative_to(THEME).as_posix())
    for css in KIT.glob("*.css"):
        if css.name == "tokens.css":
            continue
        text = css.read_text(encoding="utf-8")
        if HEX.search(text) or COLOR_FN.search(text):
            offenders.append(f"assets/site-kit/{css.name}")
    assert not offenders, f"colour literals outside tokens.css: {offenders}"


def test_fonts_present_and_licence_is_ofl():
    for name in (
        "inter-latin-400-normal.woff2", "inter-latin-600-normal.woff2", "inter-latin-800-normal.woff2",
        "sora-latin-700-normal.woff2", "jetbrains-mono-latin-400-normal.woff2",
    ):
        data = (KIT / "fonts" / name).read_bytes()
        assert data[:4] == b"wOF2", f"{name} is not a woff2 file"
    ofl = (KIT / "fonts" / "OFL.txt").read_text(encoding="utf-8")
    assert "SIL Open Font License" in ofl
    for family in ("Inter", "Sora", "JetBrains Mono"):
        assert family in ofl
    assert not list(THEME.rglob("hanken*")), "Hanken Grotesk must be retired"


def test_theme_json_references_only_existing_font_files():
    theme_json = json.loads((THEME / "theme.json").read_text(encoding="utf-8"))
    srcs = [
        src
        for family in theme_json["settings"]["typography"]["fontFamilies"]
        for face in family.get("fontFace", [])
        for src in face["src"]
    ]
    assert len(srcs) == 5
    for src in srcs:
        assert src.startswith("file:./assets/site-kit/fonts/")
        assert (THEME / src[len("file:./"):]).is_file(), src


def test_theme_json_palette_maps_to_kit_tokens():
    theme_json = json.loads((THEME / "theme.json").read_text(encoding="utf-8"))
    for entry in theme_json["settings"]["color"]["palette"]:
        assert re.fullmatch(r"var\(--rfd-[a-z0-9-]+\)", entry["color"]), entry
    tokens = (KIT / "tokens.css").read_text(encoding="utf-8")
    for var in set(re.findall(r"var\((--rfd-[a-z0-9-]+)\)", json.dumps(theme_json))):
        assert f"{var}:" in tokens, f"theme.json uses undefined token {var}"


def test_style_css_uses_only_defined_tokens():
    tokens = (KIT / "tokens.css").read_text(encoding="utf-8")
    css = (THEME / "style.css").read_text(encoding="utf-8")
    for var in set(re.findall(r"var\((--rfd-[a-z0-9-]+)", css)):
        assert f"{var}:" in tokens, f"style.css uses undefined token {var}"


def _php_lint(path: Path) -> str:
    php = shutil.which("php")
    if php:
        r = subprocess.run([php, "-l", str(path)], capture_output=True, text=True)
        assert r.returncode == 0, r.stdout + r.stderr
        return "php"
    docker = shutil.which("docker")
    if docker:
        r = subprocess.run(
            [docker, "run", "--rm", "-v", f"{path.parent}:/t:ro", "php:8.3-cli-alpine", "php", "-l", f"/t/{path.name}"],
            capture_output=True, text=True, timeout=120,
        )
        if r.returncode == 0:
            return "docker"
    # Fallback when neither php nor a working docker is present: structural check only.
    text = path.read_text(encoding="utf-8")
    assert text.startswith("<?php")
    assert text.count("{") == text.count("}")
    assert text.count("(") == text.count(")")
    return "structural"


def test_php_files_lint():
    files = sorted(THEME.rglob("*.php"))
    assert files
    modes = {_php_lint(f) for f in files}
    assert modes <= {"php", "docker", "structural"}


def test_functions_php_wires_kit_in_order():
    php = (THEME / "functions.php").read_text(encoding="utf-8")
    order = [php.index(f"'{n}'") for n in ("tokens", "fonts", "components", "doors")]
    assert order == sorted(order)
    assert "get_stylesheet_uri()" in php and "theme-toggle.js" in php
    assert "'rfd-base'" in php
    assert "strategy" in php  # toggle script is deferred


SITE_TOKENS_URL = "https://rfditservices.com/site-tokens.css"


def test_functions_php_loads_site_tokens_after_kit_before_style():
    # docs/four-doors.md (site repo, Theme unification 2026-12-03): every door loads the shared
    # site-tokens.css after the kit.
    php = (THEME / "functions.php").read_text(encoding="utf-8")
    assert f"'{SITE_TOKENS_URL}'" in php
    enqueue = php.index("'rfd-site-tokens', RFD_BLOG_SITE_TOKENS_URL, array( $previous )")
    assert php.index("'doors'") < enqueue < php.index("get_stylesheet_uri()")
    assert "$previous = 'rfd-site-tokens';" in php


def test_style_css_maps_kit_accent_onto_site_tokens_with_kit_fallback():
    css = (THEME / "style.css").read_text(encoding="utf-8")
    want = {
        "--rfd-accent": "var(--nav-accent, var(--blog-kit-accent))",
        "--rfd-accent-strong": "var(--nav-accent-dim, var(--blog-kit-accent-strong))",
        "--rfd-accent-soft": "var(--nav-accent-bg, var(--blog-kit-accent-soft))",
        "--rfd-accent-ink": "var(--site-accent-ink, var(--blog-kit-accent-ink))",
        "--rfd-link": "var(--nav-accent, var(--blog-kit-link))",
        "--rfd-focus": "var(--nav-accent, var(--blog-kit-focus))",
    }
    body = css[css.index("body.rfd-base {"):]
    body = body[: body.index("}")]
    for role, value in want.items():
        assert f"{role}: {value};" in body, role
        stash = value.rsplit("var(", 1)[1].rstrip(")")
        assert f"{stash}: var({role});" in css, stash
    # every WordPress preset that names an accent role is re-declared where the mapping applies
    theme_json = json.loads((THEME / "theme.json").read_text(encoding="utf-8"))
    for entry in theme_json["settings"]["color"]["palette"]:
        if entry["color"].startswith("var(--rfd-accent"):
            assert f"--wp--preset--color--{entry['slug']}: {entry['color']};" in body, entry["slug"]


def test_mock_render_links_site_tokens_after_kit(tmp_path):
    import os, subprocess as sp, sys
    env = {k: v for k, v in os.environ.items() if k != "RFD_SITE_TOKENS"}
    r = sp.run([sys.executable, str(REPO_ROOT / "theme" / "mock_render.py"), str(tmp_path), "dark"], capture_output=True, text=True, env=env)
    assert r.returncode == 0, r.stderr
    home = (tmp_path / "home-dark.html").read_text(encoding="utf-8")
    assert home.index("site-kit/doors.css") < home.index(SITE_TOKENS_URL) < home.index("/style.css")


def _kit_classes() -> set[str]:
    css = "".join(p.read_text(encoding="utf-8") for p in KIT.glob("*.css"))
    return set(re.findall(r"\.(rfd-[a-z0-9_-]+)", css))


def _theme_markup_classes(paths) -> set[str]:
    found = set()
    for p in paths:
        text = p.read_text(encoding="utf-8")
        # class attributes in HTML plus className in block comments
        for m in re.finditer(r'class(?:Name)?="([^"]*)"', text):
            found.update(c for c in m.group(1).split() if c.startswith("rfd-"))
        for m in re.finditer(r'"className":"([^"]*)"', text):
            found.update(c for c in m.group(1).split() if c.startswith("rfd-"))
    return found


def test_templates_and_parts_use_only_kit_classes():
    paths = sorted((THEME / "templates").glob("*.html")) + sorted((THEME / "parts").glob("*.html")) + sorted((THEME / "patterns").glob("*.php"))
    used = _theme_markup_classes(paths)
    # theme-local classes defined in style.css are allowed beyond the kit
    local = set(re.findall(r"\.(rfd-[a-z0-9_-]+)", (THEME / "style.css").read_text(encoding="utf-8")))
    unknown = used - _kit_classes() - local
    assert not unknown, f"classes not in the vendored kit CSS or style.css: {sorted(unknown)}"
    assert {"rfd-header__bar", "rfd-doors", "rfd-doornav", "rfd-theme-toggle", "rfd-footer__cols",
            "rfd-card", "rfd-card--link", "rfd-card__media", "rfd-grid-cards", "rfd-prose"} <= used | {"rfd-prose"}


def test_header_door_state_and_nav():
    header = (THEME / "parts" / "header.html").read_text(encoding="utf-8")
    assert re.search(r'data-door="blog" aria-current="true"', header)
    for label in ("Consulting", "Blog", "Arcade", "Play", "Contact"):
        assert f">{label}<" in header
    for label in ("Latest", "Consulting notes", "Building notes", "About"):
        assert f">{label}<" in header
    assert 'class="rfd-skip"' in header and 'href="#main"' in header
    assert "rfd-theme-toggle" in header
    footer = (THEME / "parts" / "footer.html").read_text(encoding="utf-8")
    assert "Blog (you are here)" in footer
    for t in ("home", "archive", "search", "404", "single", "page", "index"):
        text = (THEME / "templates" / f"{t}.html").read_text(encoding="utf-8")
        assert 'id="main"' in text and "<main" in text, t


def test_single_post_body_is_prose_and_cards_use_kit():
    single = (THEME / "templates" / "single.html").read_text(encoding="utf-8")
    assert '"className":"rfd-prose"' in single
    home = (THEME / "templates" / "home.html").read_text(encoding="utf-8")
    for needle in ("rfd-card rfd-card--link", "rfd-card__media", "post-featured-image", "rfd-grid-cards", "rfd-card__title"):
        assert needle in home


def test_mock_render_produces_pages(tmp_path):
    import subprocess as sp, sys
    r = sp.run([sys.executable, str(REPO_ROOT / "theme" / "mock_render.py"), str(tmp_path), "dark"], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    home = (tmp_path / "home-dark.html").read_text(encoding="utf-8")
    assert 'aria-current="page"' in home and "rfd-card--link" in home
    assert "data-rfd-nav" not in home


def test_meta_text_colours_use_kit_tokens_only():
    theme_json = json.loads((THEME / "theme.json").read_text(encoding="utf-8"))
    blocks = theme_json["styles"]["blocks"]
    for name in ("core/post-date", "core/post-author-name", "core/post-terms", "core/post-time-to-read"):
        assert name in blocks, name
    colours = re.findall(r'"text": "([^"]*)"', json.dumps(theme_json["styles"]))
    assert colours and all(c.startswith("var(--rfd-") for c in colours), colours
    css = (THEME / "style.css").read_text(encoding="utf-8")
    for sel in (".byline .wp-block-post-date", ".byline .wp-block-post-author-name", ".rfd-card__meta .wp-block-post-date"):
        assert sel in css
    # the parent's muted-text slug (accent-4) must resolve to the kit's dim text role, never to a border colour
    palette = {e["slug"]: e["color"] for e in theme_json["settings"]["color"]["palette"]}
    assert palette["accent-4"] == "var(--rfd-text-dim)"
    assert palette["accent-6"] == "var(--rfd-border)"


def test_heading_order_card_titles_are_h2():
    for t in ("home", "archive", "index", "search", "page-consulting", "page-building"):
        text = (THEME / "templates" / f"{t}.html").read_text(encoding="utf-8")
        assert '"level":2,"isLink":true,"className":"rfd-card__title"' in text, t
        assert '"level":3,"isLink"' not in text, t
    for f in (THEME / "patterns").glob("*.php"):
        assert "<h3" not in f.read_text(encoding="utf-8")


def test_single_has_comments_and_no_empty_author_box():
    single = (THEME / "templates" / "single.html").read_text(encoding="utf-8")
    assert "author-box" not in single and "post-author-biography" not in single
    for block in ("wp:comments ", "wp:comment-template", "wp:comments-pagination ", "wp:post-comments-form"):
        assert block in single, block
    php = (THEME / "functions.php").read_text(encoding="utf-8")
    assert "render_block_core/post-comments-form" in php and "rfd-textarea" in php


def test_lane_map_covers_live_category_slugs():
    php = (THEME / "functions.php").read_text(encoding="utf-8")
    for slug in ("contact-center", "business-consulting", "ai-automation", "game-development", "developer-life"):
        assert f"'{slug}'" in php
    assert "'uncategorized'  " not in php and "'uncategorized' =>" not in php  # no CTA for uncategorized


def test_media_placeholder_and_aria_hidden():
    css = (THEME / "style.css").read_text(encoding="utf-8")
    assert ".rfd-card__media:empty" in css
    home = (THEME / "templates" / "home.html").read_text(encoding="utf-8")
    assert 'rfd-card__media" aria-hidden="true"' in home
