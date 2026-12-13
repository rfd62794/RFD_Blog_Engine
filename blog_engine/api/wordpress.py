"""
blog_engine/api/wordpress.py

WordPress REST API handler for rfd-blog-engine.
"""

from datetime import datetime, timedelta, timezone
from pathlib import Path
import httpx

from blog_engine.infra.base_api_handler import BaseAPIHandler, BlogEngineHTTPError
from blog_engine.infra.db_manager import DBManager
from blog_engine.infra.logger import get_logger

# The engine's WordPress user has the Contributor role: it can create drafts
# and submit them for review, but only Robert ever publishes or schedules.
ROBERT_ONLY_PUBLISH_MESSAGE = (
    "publishing is Robert's: the engine only creates WordPress drafts; "
    "publish or schedule it in WordPress"
)

# Statuses the engine is allowed to set on a WordPress post.
WRITABLE_WP_STATUSES = {"draft", "pending"}


def validate_writable_status(status: str) -> None:
    """
    Raise ValueError unless status is one the engine may send to WordPress.
    "publish" and "future" get the Robert-only refusal; anything else is
    a plain invalid status.
    """
    if status in ("publish", "future"):
        raise ValueError(ROBERT_ONLY_PUBLISH_MESSAGE)
    if status not in WRITABLE_WP_STATUSES:
        raise ValueError(f"Invalid status: {status}. Must be one of {WRITABLE_WP_STATUSES}")


# The generic paths never send "future" or "publish". Only the two gate-tagged payload lines are
# allowed to: core/release.py (publish) and core/release_schedule.py (schedule), behind the gates.
SCHEDULING_DISABLED_MESSAGE = (
    "Scheduling is disabled: WordPress would publish a future post on its own, "
    "bypassing the release gate. Use `rfd-blog-engine release schedule` instead."
)
MIN_SCHEDULE_LEAD = timedelta(hours=1)


def validate_schedule_date(date_str: str, now: datetime = None) -> datetime:
    """
    Raise ValueError unless date_str is an ISO 8601 date at least
    MIN_SCHEDULE_LEAD in the future. Returns the parsed (naive) datetime.

    Compared against UTC now, the latest clock the site could be running on,
    so a timezone mismatch can only make the check stricter. Naive input is
    treated as UTC (the stricter reading); aware input is converted to UTC.
    """
    try:
        when = datetime.fromisoformat(str(date_str))
    except (TypeError, ValueError):
        raise ValueError(
            f"Invalid scheduled date: {date_str!r}. Use ISO 8601, e.g. 2026-11-10T09:00:00"
        )
    if when.tzinfo is not None:
        when = when.astimezone(timezone.utc).replace(tzinfo=None)
    if now is None:
        now = datetime.now(timezone.utc).replace(tzinfo=None)
    if when < now + MIN_SCHEDULE_LEAD:
        raise ValueError(
            f"Refusing to schedule {date_str}: it must be at least "
            f"{int(MIN_SCHEDULE_LEAD.total_seconds() // 60)} minutes in the future, "
            f"otherwise WordPress would publish it immediately"
        )
    return when


class WordPressHandler(BaseAPIHandler):
    CACHE_PREFIX = "wordpress"
    
    def __init__(self, db: DBManager, base_url: str, user: str, app_password: str):
        super().__init__()
        self.db = db
        self.base_url = base_url.rstrip("/")
        self.auth = (user, app_password)
        self.logger = get_logger(__name__)
    
    async def create_post(
        self,
        post_id: str,
        title: str,
        content: str,
        excerpt: str = "",
        tags: list[str] = None,
        categories: list[str] = None,
        status: str = "draft",
        featured_media: int = None
    ) -> dict:
        """
        Create a WordPress post.

        Returns: {"wp_post_id": int, "wp_url": str, "status": str}
        Idempotency: checks publish_log first. If success record exists,
        returns existing URL without calling API.
        status: "draft" or "pending" only — the engine never publishes or
        schedules; Robert does that in WordPress.
        """
        if tags is None:
            tags = []
        if categories is None:
            categories = []

        validate_writable_status(status)

        # Check idempotency first
        existing = self._check_idempotency(post_id, "wordpress")
        if existing:
            return {
                "wp_post_id": int(existing["platform_id"]),
                "wp_url": existing["platform_url"],
                "status": status
            }

        # Prepare request
        url = f"{self.base_url}/wp-json/wp/v2/posts"
        payload = {
            "title": title,
            "content": content,
            "excerpt": excerpt,
            "status": status,
            "tags": tags,
            "categories": categories
        }
        if featured_media is not None:
            payload["featured_media"] = featured_media

        try:
            response = await self._make_request(
                method="POST",
                url=url,
                auth=self.auth,
                json=payload
            )
            
            data = response.json()
            wp_post_id = data["id"]
            wp_url = data["link"]
            
            # Write success to publish_log
            self._write_publish_log(
                post_id=post_id,
                platform="wordpress",
                status="success",
                platform_id=str(wp_post_id),
                platform_url=wp_url
            )
            
            self.logger.info("wp_post_created", post_id=post_id, wp_post_id=wp_post_id)
            
            return {
                "wp_post_id": wp_post_id,
                "wp_url": wp_url,
                "status": status
            }
        
        except BlogEngineHTTPError as e:
            # Write failure to publish_log
            self._write_publish_log(
                post_id=post_id,
                platform="wordpress",
                status="failed",
                error_message=e.message
            )
            raise
    
    async def schedule_post(self, post_id: str, wp_post_id: int, date: str) -> dict:
        """
        Disabled. WordPress cron publishes a `future` post on its own, which would
        bypass the release gate (review record, switch, ledger, rate limit). The
        only future sender is `schedule_release`, called by the gated flow.
        """
        raise ValueError(SCHEDULING_DISABLED_MESSAGE)

    async def publish_release(
        self,
        post_id: str,
        title: str,
        content: str,
        excerpt: str,
        slug: str,
        categories: list,
        tags: list,
        featured_media: int,
    ) -> dict:
        """
        Create a LIVE post. Only blog_engine.core.release calls this, after the
        evidence, content and switch gates. One request, never retried
        (max_attempts=1): a retried create could make two posts. After any error
        the caller looks the slug up publicly instead of sending this again.

        Raises RuntimeError unless WordPress answers with status 'publish'.
        """
        url = f"{self.base_url}/wp-json/wp/v2/posts"
        payload = {"title": title, "content": content, "excerpt": excerpt, "slug": slug, "categories": categories, "tags": tags, "featured_media": featured_media, "status": "publish"}  # release-gate:publish

        try:
            response = await self._make_request(
                method="POST", url=url, auth=self.auth, json=payload, max_attempts=1
            )
        except BlogEngineHTTPError as e:
            self.logger.error("wp_release_publish_failed", post_id=post_id, error=e.message)
            raise

        data = response.json()
        if data.get("status") != "publish":
            raise RuntimeError(
                f"WordPress returned status '{data.get('status')}' for release {post_id} "
                f"after a publish request; check the post in WordPress now"
            )
        self.logger.info("wp_release_published", post_id=post_id, wp_post_id=data.get("id"))
        return {
            "wp_post_id": data["id"],
            "wp_url": data.get("link", ""),
            "status": data["status"],
            "date_gmt": data.get("date_gmt", ""),
        }

    async def schedule_release(
        self,
        post_id: str,
        title: str,
        content: str,
        excerpt: str,
        slug: str,
        categories: list,
        tags: list,
        featured_media: int,
        date: str,
    ) -> dict:
        """
        Create a SCHEDULED (`future`) post. Only blog_engine.core.release_schedule calls
        this, after the same evidence, content, switch and rate-limit gates as publish.
        WordPress cron makes it live at `date` (UTC, at least MIN_SCHEDULE_LEAD ahead).
        One request, never retried (max_attempts=1).

        Raises RuntimeError unless WordPress answers 'future' with that date.
        """
        when = validate_schedule_date(date)
        stamp = when.replace(microsecond=0).isoformat()
        url = f"{self.base_url}/wp-json/wp/v2/posts"
        payload = {"title": title, "content": content, "excerpt": excerpt, "slug": slug, "categories": categories, "tags": tags, "featured_media": featured_media, "date_gmt": stamp, "status": "future"}  # release-gate:schedule

        try:
            response = await self._make_request(
                method="POST", url=url, auth=self.auth, json=payload, max_attempts=1
            )
        except BlogEngineHTTPError as e:
            self.logger.error("wp_release_schedule_failed", post_id=post_id, error=e.message)
            raise

        data = response.json()
        if data.get("status") != "future" or str(data.get("date_gmt", ""))[:19] != stamp:
            raise RuntimeError(
                f"WordPress returned status '{data.get('status')}' date '{data.get('date_gmt')}' for "
                f"release {post_id} after a schedule request for {stamp}; check the post in WordPress now"
            )
        self.logger.info("wp_release_scheduled", post_id=post_id, wp_post_id=data.get("id"))
        return {
            "wp_post_id": data["id"],
            "wp_url": data.get("link", ""),
            "status": data["status"],
            "date_gmt": data.get("date_gmt", ""),
        }

    async def list_future_posts(self) -> list[dict]:
        """
        Every scheduled (`future`) post, read with the engine's credentials: the public
        API cannot list them. Read-only; raises on any error (callers refuse on that).
        """
        out = []
        for page in range(1, 11):
            response = await self._make_request(
                method="GET", url=f"{self.base_url}/wp-json/wp/v2/posts", auth=self.auth,
                params={"status": "future", "per_page": 100, "page": page,  # read-only filter
                        "_fields": "id,slug,status,date_gmt,link"},
            )
            batch = response.json()
            if not isinstance(batch, list):
                raise ValueError("unexpected WordPress answer for future posts")
            out += batch
            if len(batch) < 100:
                return out
        raise ValueError("more than 1000 future posts; refusing")

    async def upload_media(self, path: str, alt: str) -> int:
        """
        Upload an image file to the WordPress media library and set its alt
        text. Returns the media ID.

        The media endpoint is multipart, which _make_request does not
        support, so the upload POST is built with httpx.AsyncClient
        directly; the alt_text update is an ordinary JSON call that reuses
        _make_request's retry/backoff path.
        """
        data = Path(path).read_bytes()
        url = f"{self.base_url}/wp-json/wp/v2/media"

        async with httpx.AsyncClient() as client:
            response = await client.post(
                url,
                auth=self.auth,
                files={"file": (Path(path).name, data, "image/png")}
            )

        media_id = response.json()["id"]

        await self._make_request(
            "POST",
            f"{self.base_url}/wp-json/wp/v2/media/{media_id}",
            auth=self.auth,
            json={"alt_text": alt}
        )

        self.logger.info("wp_media_uploaded", media_id=media_id)
        return int(media_id)

    async def update_post(
        self,
        post_id: str,
        wp_post_id: int,
        fields: dict
    ) -> dict:
        """
        Update an existing WordPress post by wp_post_id.

        If fields contains a "status" key it must be "draft" or "pending" —
        the engine never publishes or schedules; Robert does that in WordPress.

        Returns: {"wp_post_id": int, "wp_url": str}
        """
        status = fields.get("status")
        if status is not None:
            validate_writable_status(status)

        url = f"{self.base_url}/wp-json/wp/v2/posts/{wp_post_id}"
        
        try:
            response = await self._make_request(
                method="POST",
                url=url,
                auth=self.auth,
                json=fields
            )
            
            data = response.json()
            wp_url = data["link"]
            
            self.logger.info("wp_post_updated", post_id=post_id, wp_post_id=wp_post_id)
            
            return {
                "wp_post_id": wp_post_id,
                "wp_url": wp_url
            }
        
        except BlogEngineHTTPError as e:
            self.logger.error("wp_post_update_failed", post_id=post_id, wp_post_id=wp_post_id, error=e.message)
            raise
    
    async def get_post(self, wp_post_id: int) -> dict:
        """
        Fetch a WordPress post by ID.
        Returns raw WP API response dict.
        """
        url = f"{self.base_url}/wp-json/wp/v2/posts/{wp_post_id}"

        try:
            response = await self._make_request(
                method="GET",
                url=url,
                auth=self.auth
            )

            return response.json()

        except BlogEngineHTTPError as e:
            self.logger.error("wp_post_get_failed", wp_post_id=wp_post_id, error=e.message)
            raise

    async def get_posts(
        self,
        status: str = "any",
        per_page: int = 20,
        page: int = 1,
        search: str = None
    ) -> list[dict]:
        """
        List WordPress posts.
        status: "publish" | "draft" | "any"
        Returns list of {id, title, status, link, date, modified, excerpt}
        """
        url = f"{self.base_url}/wp-json/wp/v2/posts"
        params = {
            "status": status,
            "per_page": per_page,
            "page": page
        }
        if search:
            params["search"] = search

        try:
            response = await self._make_request(
                method="GET",
                url=url,
                auth=self.auth,
                params=params
            )

            return response.json()

        except BlogEngineHTTPError as e:
            self.logger.error("wp_posts_get_failed", error=e.message)
            raise

    async def get_categories(self) -> list[dict]:
        """
        List all WordPress categories.
        Returns list of {id, name, slug, count}
        """
        url = f"{self.base_url}/wp-json/wp/v2/categories"
        params = {"per_page": 100}

        try:
            response = await self._make_request(
                method="GET",
                url=url,
                auth=self.auth,
                params=params
            )

            return response.json()

        except BlogEngineHTTPError as e:
            self.logger.error("wp_categories_get_failed", error=e.message)
            raise
    
    def _check_idempotency(self, post_id: str, platform: str) -> dict | None:
        """
        Query publish_log for existing success record.
        Returns {"platform_id": str, "platform_url": str} if found, else None.
        """
        row = self.db.exec(
            "SELECT platform_id, platform_url FROM publish_log "
            "WHERE post_id = ? AND platform = ? AND status = 'success'",
            (post_id, platform)
        ).fetchone()
        
        if row:
            self.logger.info(
                "idempotency.hit",
                post_id=post_id,
                platform=platform,
                existing_url=row[1]
            )
            return {"platform_id": row[0], "platform_url": row[1]}
        
        return None
    
    def _write_publish_log(
        self,
        post_id: str,
        platform: str,
        status: str,
        platform_id: str = None,
        platform_url: str = None,
        error_message: str = None
    ) -> None:
        """
        Write result to publish_log table.
        ON CONFLICT IGNORE handles duplicate success entries at DB level.
        """
        self.db.exec(
            """
            INSERT INTO publish_log (post_id, platform, status, platform_id, platform_url, error_message)
            VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(post_id, platform, status) DO NOTHING
            """,
            (post_id, platform, status, platform_id, platform_url, error_message),
            commit=True
        )
