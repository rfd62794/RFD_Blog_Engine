#!/usr/bin/env python3
"""Build the rfd-blog WordPress child theme into theme/dist/rfd-blog.zip.

Stdlib only. Verifies theme.json parses, that every file the theme references
(including the vendored site kit and its fonts) exists, that the kit still matches
its lock, and zips the theme directory. The zip is deterministic (sorted entries,
fixed timestamps), so the same tree always gives the same sha256, which is printed.

The zip lives in the untracked theme/dist/ folder: never commit it.

Exits 0 when the zip is written. Exits non-zero on a real defect: invalid
theme.json, a missing referenced file or font, or a kit file that differs from
site-kit.lock.
"""

import hashlib
import json
import sys
import zipfile
from pathlib import Path

THEME_ROOT = Path(__file__).resolve().parent
THEME_DIR = THEME_ROOT / "rfd-blog"
DIST_DIR = THEME_ROOT / "dist"
ZIP_PATH = DIST_DIR / "rfd-blog.zip"

# Every file the theme's style.css header, functions.php enqueue calls, and
# block templates reference. Missing any of these is a build defect.
REQUIRED_FILES = [
    "style.css",
    "theme.json",
    "functions.php",
    "templates/home.html",
    "templates/single.html",
    "templates/archive.html",
    "parts/header.html",
    "parts/footer.html",
    "templates/search.html",
    "templates/404.html",
    "templates/page.html",
    "templates/index.html",
    "patterns/lane-cta-consulting.php",
    "patterns/lane-cta-building.php",
    "assets/site-kit/tokens.css",
    "assets/site-kit/fonts.css",
    "assets/site-kit/components.css",
    "assets/site-kit/doors.css",
    "assets/site-kit/theme-toggle.js",
    "assets/site-kit/site-kit.lock",
    "assets/site-kit/fonts/OFL.txt",
]

FONT_SRC_PREFIX = "file:./"


def fail(message: str) -> "SystemExit":
    print(f"BUILD FAILED: {message}", file=sys.stderr)
    return SystemExit(1)


def main() -> int:
    if not THEME_DIR.is_dir():
        raise fail(f"theme directory missing: {THEME_DIR}")

    # 1. theme.json must be valid JSON.
    theme_json_path = THEME_DIR / "theme.json"
    try:
        theme_json = json.loads(theme_json_path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError) as exc:
        raise fail(f"theme.json is not valid JSON: {exc}")

    # 2. Every non-font file the theme references must exist on disk.
    missing = [f for f in REQUIRED_FILES if not (THEME_DIR / f).is_file()]
    if missing:
        raise fail("missing theme files: " + ", ".join(missing))

    style_css = (THEME_DIR / "style.css").read_text(encoding="utf-8")
    if "Theme Name:" not in style_css or "Template:" not in style_css:
        raise fail("style.css is missing its child-theme header block")
    functions_php = (THEME_DIR / "functions.php").read_text(encoding="utf-8")
    if "wp_enqueue_style" not in functions_php:
        raise fail("functions.php does not enqueue the stylesheet")

    # 3. Every font file in theme.json fontFace entries must exist (they are committed now).
    font_srcs = []
    for family in theme_json.get("settings", {}).get("typography", {}).get("fontFamilies", []):
        for face in family.get("fontFace", []):
            for src in face.get("src", []):
                if isinstance(src, str) and src.startswith(FONT_SRC_PREFIX):
                    font_srcs.append(src[len(FONT_SRC_PREFIX):])
    missing_fonts = [s for s in font_srcs if not (THEME_DIR / s).is_file()]
    if missing_fonts:
        raise fail("missing font files: " + ", ".join(missing_fonts))
    print("All font files present.")

    # 3b. The vendored kit must match its lock.
    sys.path.insert(0, str(THEME_ROOT))
    import site_kit_lock

    problems = site_kit_lock.check_lock()
    if problems:
        raise fail("site kit differs from site-kit.lock: " + "; ".join(problems))
    print("Site kit matches site-kit.lock.")

    # 4. Zip the theme directory (deterministic: sorted, fixed timestamps).
    DIST_DIR.mkdir(parents=True, exist_ok=True)
    files = sorted(p for p in THEME_DIR.rglob("*") if p.is_file() and "__pycache__" not in p.parts)
    with zipfile.ZipFile(ZIP_PATH, "w", zipfile.ZIP_DEFLATED) as zf:
        for path in files:
            info = zipfile.ZipInfo(f"rfd-blog/{path.relative_to(THEME_DIR).as_posix()}", date_time=(2026, 12, 2, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            zf.writestr(info, path.read_bytes())
    digest = hashlib.sha256(ZIP_PATH.read_bytes()).hexdigest()
    print(f"Wrote {ZIP_PATH} ({len(files)} files)")
    print(f"sha256 {digest}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
