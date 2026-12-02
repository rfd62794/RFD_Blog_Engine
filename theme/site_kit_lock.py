#!/usr/bin/env python3
"""Write or check theme/rfd-blog/assets/site-kit/site-kit.lock (sha256 per vendored kit file).

The kit's source of truth is shared/site-kit in rfd62794/RFDGameStudio. This theme carries a copy,
not a link. To update: copy the new kit files into assets/site-kit/, run `uv run python
theme/site_kit_lock.py --write --version X.Y.Z --commit <sha>`, and commit files and lock together.

  --write   regenerate the lock from the files on disk
  (default) verify the files match the lock, exit 1 on any difference
"""

import argparse
import hashlib
import json
import sys
from pathlib import Path

THEME_DIR = Path(__file__).resolve().parent / "rfd-blog"
KIT_DIR = THEME_DIR / "assets" / "site-kit"
LOCK_PATH = KIT_DIR / "site-kit.lock"
# Hashed files. fonts/OFL.txt is the licence text and is deliberately not hashed.
KIT_FILES = [
    "tokens.css", "fonts.css", "components.css", "doors.css", "theme-toggle.js", "mark.svg",
]
FONT_GLOB = "fonts/*.woff2"
NOTE = (
    "Copied, not linked. To update: copy the new kit files, regenerate this lock with "
    "theme/site_kit_lock.py --write, bump the version and commit together. fonts/*.woff2 are "
    "the kit's referenced font files (OFL, see fonts/OFL.txt, which is not hashed)."
)


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def current_hashes() -> dict[str, str]:
    names = list(KIT_FILES) + sorted(p.relative_to(KIT_DIR).as_posix() for p in KIT_DIR.glob(FONT_GLOB))
    return {f"assets/site-kit/{n}": sha256(KIT_DIR / n) for n in names}


def write_lock(version: str, commit: str) -> None:
    lock = {
        "kit": "RFD site kit",
        "version": version,
        "source_repo": "rfd62794/RFDGameStudio",
        "source_path": "shared/site-kit/",
        "source_commit": commit,
        "note": NOTE,
        "files": current_hashes(),
    }
    LOCK_PATH.write_text(json.dumps(lock, indent=2) + "\n", encoding="utf-8", newline="\n")


def check_lock() -> list[str]:
    lock = json.loads(LOCK_PATH.read_text(encoding="utf-8"))
    problems = []
    now = current_hashes()
    for name, want in lock["files"].items():
        if name not in now:
            problems.append(f"missing: {name}")
        elif now[name] != want:
            problems.append(f"changed: {name}")
    for name in now:
        if name not in lock["files"]:
            problems.append(f"not in lock: {name}")
    return problems


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--write", action="store_true")
    ap.add_argument("--version", default="2.0.1")
    ap.add_argument("--commit", default="3251558fe1edaa41d18c4871f57974bcb5cee6a0")
    args = ap.parse_args()
    if args.write:
        write_lock(args.version, args.commit)
        print(f"wrote {LOCK_PATH}")
        return 0
    problems = check_lock()
    for p in problems:
        print(p, file=sys.stderr)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
