"""Dev.to client. The key is only ever placed in a request header, never logged."""
from __future__ import annotations

import re
import time

from .errors import CrosspostError

_BASE = "https://dev.to/api"
MAX_TAGS = 4
MAX_RETRIES = 3


def normalize_tags(tags: list[str]) -> list[str]:
    """Dev.to tags are alphanumeric: strip everything else, keep four (as DevToHandler does)."""
    out: list[str] = []
    for t in tags:
        t = re.sub(r"[^0-9a-zA-Z]", "", t).lower()
        if t and t not in out:
            out.append(t)
    return out[:MAX_TAGS]


class DevTo:
    def __init__(self, api_key: str, http, sleep=time.sleep):
        self._key = api_key
        self.http = http
        self.sleep = sleep

    def _headers(self) -> dict:
        return {"api-key": self._key, "Accept": "application/vnd.forem.api-v1+json"}

    def own_canonical_urls(self) -> set[str]:
        urls: set[str] = set()
        page = 1
        while True:
            r = self.http.request(
                "GET", f"{_BASE}/articles/me/all", headers=self._headers(),
                params={"page": page, "per_page": 1000},
            )
            if r.status_code != 200:
                raise CrosspostError(f"Dev.to article list failed (HTTP {r.status_code})")
            rows = r.json()
            if not rows:
                return urls
            for a in rows:
                if a.get("canonical_url"):
                    urls.add(a["canonical_url"])
            page += 1

    def create(self, title: str, body_markdown: str, tags: list[str], canonical_url: str) -> dict:
        payload = {"article": {
            "title": title, "body_markdown": body_markdown, "published": True,
            "canonical_url": canonical_url, "tags": normalize_tags(tags),
        }}
        for attempt in range(MAX_RETRIES + 1):
            r = self.http.request(
                "POST", f"{_BASE}/articles", headers=self._headers(), json=payload
            )
            if r.status_code == 429 and attempt < MAX_RETRIES:
                try:
                    wait = float(r.headers.get("Retry-After", "30"))
                except ValueError:
                    wait = 30.0
                self.sleep(min(max(wait, 1.0), 120.0))
                continue
            if r.status_code not in (200, 201):
                raise CrosspostError(f"Dev.to create failed (HTTP {r.status_code})")
            data = r.json()
            if "id" not in data:
                raise CrosspostError("Dev.to create returned no article id")
            return {"id": data["id"], "url": data.get("url", "")}
        raise CrosspostError("Dev.to create failed (HTTP 429)")
