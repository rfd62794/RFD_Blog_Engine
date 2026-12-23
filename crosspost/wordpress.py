"""Read-only access to the public WordPress REST API. No credential, no writes."""
from __future__ import annotations

import html
import logging

from .errors import CrosspostError

log = logging.getLogger("crosspost")

_FIELDS = "id,date_gmt,link,slug,title,excerpt,content,tags,categories,status,featured_media"


class WordPress:
    def __init__(self, base_url: str, http):
        self.base = base_url.rstrip("/") + "/wp-json/wp/v2"
        self.http = http

    def _get(self, path: str, params: dict):
        r = self.http.request("GET", self.base + path, params=params)
        return r

    @staticmethod
    def _protected(raw: dict) -> bool:
        """Password-protected posts are 'publish' but their content is hidden: never copy."""
        return bool((raw.get("content") or {}).get("protected"))

    @staticmethod
    def _post(raw: dict) -> dict:
        return {
            "id": raw["id"],
            "date_gmt": raw["date_gmt"],
            "link": raw["link"],
            "title": html.unescape(raw["title"]["rendered"]).strip(),
            "content": raw["content"]["rendered"],
            "tag_ids": list(raw.get("tags") or []),
        }

    def new_posts(self, since: str) -> list[dict]:
        """Published posts with date_gmt >= since, newest first."""
        out: list[dict] = []
        page = 1
        while True:
            r = self._get(
                "/posts",
                {"per_page": 20, "page": page, "orderby": "date", "order": "desc",
                 "status": "publish", "_fields": _FIELDS},
            )
            if r.status_code == 400:  # past the last page
                break
            if r.status_code != 200:
                raise CrosspostError(f"WordPress posts read failed (HTTP {r.status_code})")
            rows = r.json()
            if not rows:
                break
            for raw in rows:
                if raw.get("status") != "publish":
                    continue
                if raw["date_gmt"] >= since and self._protected(raw):
                    log.info("skip post %s: password-protected", raw["id"])
                    continue
                if raw["date_gmt"] >= since:
                    out.append(self._post(raw))
            if rows[-1]["date_gmt"] < since:
                break
            page += 1
        return out

    def get_post(self, post_id: int) -> dict | None:
        """One post by id, or None if it is not publicly readable and published."""
        r = self._get(f"/posts/{post_id}", {"_fields": _FIELDS})
        if r.status_code in (401, 403, 404):
            return None
        if r.status_code != 200:
            raise CrosspostError(f"WordPress post read failed (HTTP {r.status_code})")
        raw = r.json()
        if raw.get("status") != "publish" or self._protected(raw):
            return None
        return self._post(raw)

    def tag_names(self, ids: list[int]) -> list[str]:
        if not ids:
            return []
        r = self._get(
            "/tags", {"include": ",".join(str(i) for i in ids), "per_page": 100,
                      "_fields": "id,name"}
        )
        if r.status_code != 200:
            raise CrosspostError(f"WordPress tags read failed (HTTP {r.status_code})")
        names = {t["id"]: html.unescape(t["name"]) for t in r.json()}
        return [names[i] for i in ids if i in names]
