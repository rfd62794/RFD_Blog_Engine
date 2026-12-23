# RFD Blog child theme (site kit v2.0.1)

`rfd-blog` is a Twenty Twenty-Five child theme on the RFD site kit v2.0.1: one look across all four doors.
Dark by default, light supported (kit toggle, `data-theme` on `<html>`), one accent, Inter / Sora /
JetBrains Mono. The kit is vendored (copied, not linked) in `rfd-blog/assets/site-kit/` with
`site-kit.lock` (sha256 per file, kit version, source commit in rfd62794/RFDGameStudio).

The accent is Emerald, as on the other doors (theme unification approved 2026-12-03; see
`docs/four-doors.md` in rfd62794/RFD_IT_Services_Site). `functions.php` loads the shared
`https://rfditservices.com/site-tokens.css` after the kit, and the top of `style.css` points the kit's accent
roles at its `--nav-*` / `--site-*` tokens. If that file does not load, the kit blue shows instead. When the
kit v3.0.0 (Emerald) is vendored here, delete that block in `style.css`.

- Build the zip: `uv run python theme/build.py` writes `theme/dist/rfd-blog.zip` (untracked, never commit it)
  and prints its sha256. The zip is deterministic.
- Check or regenerate the lock: `uv run python theme/site_kit_lock.py` (verify) or `--write --version X --commit SHA`.
- Static mock for screenshots (NOT a WordPress render): `uv run python theme/mock_render.py OUT_DIR`. It links the
  live site-tokens.css; set `RFD_SITE_TOKENS=/path/to/site-tokens.css` to use a local copy offline.
- Tests: `uv run pytest tests/test_theme_build.py tests/test_theme_site_kit.py`.

Theme version 2.0.2 (style.css header): bumped so WordPress treats the upload as a new version of the same slug.
The kit itself is still v2.0.1.

## Requirements and cautions

- WordPress 6.4 or newer (WP_HTML_Tag_Processor 6.2, script `strategy` 6.3, post-time-to-read 6.4); PHP 8.0 or newer.
- Do NOT edit or save the header or footer template parts in the Site Editor. A saved copy lives in the database and
  overrides the theme file; users without `unfiltered_html` get the inline svg and button stripped by kses; the
  door-nav `aria-current` marker would be lost. If it happens: Appearance > Editor > Patterns/Template parts >
  "Clear customizations" restores the theme file.
- theme.json re-declares the parent's (Twenty Twenty-Five) palette slugs (base, base-2, contrast, accent-1..6) and font
  slugs (manrope, fira-code) as aliases of kit tokens and stacks, so parent styles follow the kit. Do not remove them.

## Install checklist (Robert)

Before: export or back up the site (Tools > Export, host backup), and note the currently active theme so you
can switch back.

1. Build or download `rfd-blog.zip`, compare its sha256 with the PR.
2. WordPress admin > Appearance > Themes > Add New > Upload Theme > the zip (replace the existing RFD Blog).
3. Activate "RFD Blog" (Twenty Twenty-Five must be installed as the parent).
   Then remove the live overrides from 2026-11-29 (header and footer template-part overrides, the Contact
   button rule in Additional CSS), which this theme now covers; the saved header/footer would otherwise hide the
   theme's own: Appearance > Editor > Patterns/Template parts > "Clear customizations", and Appearance > Editor >
   Styles > Additional CSS.
4. Check home, a post, a category page, search, a 404 and the Consulting / Building lane pages, in dark and light
   (toggle in the header), at desktop and phone width.
5. Check the cross-links (Consulting, Arcade, Play, Contact, and the footer's Case studies, Studio, LinkedIn and
   Dev.to) and that Site Kit analytics still reports. Buttons, links and the nav underline should be Emerald.

Rollback: keep the previous theme zip (re-upload it) or the old theme folder: uploading the same slug replaces the folder. Or activate Twenty Twenty-Five.
Posts, URLs and plugins are untouched by a theme switch.
