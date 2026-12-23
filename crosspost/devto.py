"""Dev.to client. The key is only ever placed in a request header, never logged."""
from __future__ import annotations

import re
import time

from .errors import CrosspostError

_BASE = "https://dev.to/api"
MAX_TAGS = 4
MAX_TAG_LEN = 30
MAX_TITLE_LEN = 128
MAX_RETRIES = 3


def normalize_url(url: str) -> str:
    """Compare canonical URLs without caring about a trailing slash or the host's case."""
    url = url.strip()
    scheme, sep, rest = url.partition("://")
    if sep:
        host, slash, path = rest.partition("/")
        url = f"{scheme.lower()}://{host.lower()}{slash}{path}"
    return url.rstrip("/")


def normalize_tags(tags: list[str]) -> list[str]:
    """Dev.to tags are alphanumeric: strip everything else, keep four (as DevToHandler does)."""
    out: list[str] = []
    for t in tags:
        t = re.sub(r"[^0-9a-zA-Z]", "", t).lower()[:MAX_TAG_LEN]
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
        """Canonical URLs (normalised) of the account's own articles, drafts included."""
        return set(self.own_articles())

    def own_articles(self) -> dict[str, dict]:
        """Map normalised canonical URL -> {"id", "published"} for the account's own articles.

        `articles/me/all` lists published and unpublished articles. When one URL has several
        articles, a published one wins, so a live copy always counts as "already on Dev.to".
        A row without a `published` field is treated as published (the safe reading).
        """
        found: dict[str, dict] = {}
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
                return found
            for a in rows:
                url = a.get("canonical_url")
                if not url:
                    continue
                key = normalize_url(url)
                row = {"id": a.get("id"), "published": a.get("published", True) is not False}
                if key not in found or (row["published"] and not found[key]["published"]):
                    found[key] = row
            page += 1

    def create(self, title: str, body_markdown: str, tags: list[str], canonical_url: str) -> dict:
        if len(title) > MAX_TITLE_LEN:
            title = title[: MAX_TITLE_LEN - 3].rstrip() + "..."
        payload = {"article": {
            "title": title, "body_markdown": body_markdown, "published": True,
            "canonical_url": canonical_url, "tags": normalize_tags(tags),
        }}
        return self._send("POST", f"{_BASE}/articles", payload, "create")

    def publish_draft(self, article_id: int) -> dict:
        """Publish one of the account's own unpublished articles, leaving its content as is."""
        payload = {"article": {"published": True}}
        data = self._send("PUT", f"{_BASE}/articles/{int(article_id)}", payload, "publish")
        # Front matter `published: false` in the draft's body wins over the field: Dev.to then
        # answers 200 and keeps the draft. Never count that as published.
        if data.get("published") is False or (
            "published" not in data and not data.get("published_at")
        ):
            raise CrosspostError(
                f"Dev.to kept article {int(article_id)} unpublished; check its front matter"
            )
        return data

    def _send(self, method: str, url: str, payload: dict, what: str) -> dict:
        for attempt in range(MAX_RETRIES + 1):
            r = self.http.request(method, url, headers=self._headers(), json=payload)
            if r.status_code == 429 and attempt < MAX_RETRIES:
                try:
                    wait = float(r.headers.get("Retry-After", "30"))
                except ValueError:
                    wait = 30.0
                self.sleep(min(max(wait, 1.0), 120.0))
                continue
            if r.status_code not in (200, 201):
                raise CrosspostError(f"Dev.to {what} failed (HTTP {r.status_code})")
            data = r.json()
            if "id" not in data:
                raise CrosspostError(f"Dev.to {what} returned no article id")
            out = {"id": data["id"], "url": data.get("url", "")}
            out.update({k: data[k] for k in ("published", "published_at") if k in data})
            return out
        raise CrosspostError(f"Dev.to {what} failed (HTTP 429)")
