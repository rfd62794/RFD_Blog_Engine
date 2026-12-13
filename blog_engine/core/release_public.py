"""
blog_engine/core/release_public.py

Unauthenticated, read-only client for the PUBLIC WordPress REST API, used by the
release gate for the slug check, the rate limit, the post-check and the
"is it really unpublished" confirmation. No credentials are ever sent.
"""

import httpx


class PublicWP:
    def __init__(self, base_url: str, timeout: float = 20.0):
        self.base = base_url.rstrip("/")
        self.timeout = timeout

    async def posts(self, params: dict) -> list:
        """GET /wp-json/wp/v2/posts. Raises on any error (callers refuse on that)."""
        async with httpx.AsyncClient(timeout=self.timeout) as client:
            r = await client.get(f"{self.base}/wp-json/wp/v2/posts", params=params)
        r.raise_for_status()
        data = r.json()
        if not isinstance(data, list):
            raise ValueError("unexpected public API answer")
        return data

    async def post(self, wp_id: int):
        """The public post, or None when it is not public (401/403/404)."""
        async with httpx.AsyncClient(timeout=self.timeout) as client:
            r = await client.get(f"{self.base}/wp-json/wp/v2/posts/{wp_id}")
        if r.status_code in (401, 403, 404):
            return None
        r.raise_for_status()
        return r.json()

    async def status(self, url: str) -> int:
        async with httpx.AsyncClient(timeout=self.timeout, follow_redirects=True) as client:
            return (await client.get(url)).status_code
