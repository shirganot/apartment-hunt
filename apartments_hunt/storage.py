import hashlib
from datetime import datetime, timezone

from supabase import Client, create_client

from .config import settings
from .logger import get_logger

log = get_logger()


def get_supabase_client() -> Client:
    return create_client(settings.supabase_url, settings.supabase_service_role_key)


def normalize_apify_post(apify_post: dict, group_url: str) -> dict:
    user = apify_post.get("user") or {}
    if not isinstance(user, dict):
        user = {}

    post_url = apify_post.get("url") or apify_post.get("postUrl")
    if not post_url:
        text = apify_post.get("text") or ""
        posted_at = str(apify_post.get("time") or "")
        content_hash = hashlib.sha256(f"{text}{group_url}{posted_at}".encode()).hexdigest()
        post_url = f"hash:{content_hash}"

    return {
        "post_url": post_url,
        "group_url": group_url,
        "content": apify_post.get("text"),
        "author_name": user.get("name"),
        "posted_at": apify_post.get("time"),
        "likes_count": apify_post.get("likesCount"),
        "comments_count": apify_post.get("commentsCount"),
        "shares_count": apify_post.get("sharesCount"),
        "raw_data": apify_post,
    }


def upsert_raw_posts(supabase: Client, posts: list[dict]) -> tuple[int, int]:
    if not posts:
        return 0, 0

    total_inserted = 0
    total_skipped = 0

    for batch_start in range(0, len(posts), settings.batch_size):
        batch = posts[batch_start : batch_start + settings.batch_size]
        batch_number = batch_start // settings.batch_size + 1
        try:
            response = (
                supabase.table("facebook_raw_posts")
                .upsert(batch, on_conflict="post_url", ignore_duplicates=True)
                .execute()
            )
            batch_inserted = len(response.data) if response.data else 0
            total_inserted += batch_inserted
            total_skipped += len(batch) - batch_inserted
        except Exception as e:
            log.error("Raw posts upsert failed", extra={"batch": batch_number, "error": str(e)})
            total_skipped += len(batch)

    return total_inserted, total_skipped


def create_run_log(supabase: Client, started_at: datetime, groups_count: int) -> str:
    response = supabase.table("run_logs").insert({
        "started_at": started_at.isoformat(),
        "status": "running",
        "groups_count": groups_count,
    }).execute()
    return response.data[0]["id"]


def finish_run_log(supabase: Client, run_id: str, status: str, **kwargs) -> None:
    supabase.table("run_logs").update({
        "status": status,
        "finished_at": datetime.now(timezone.utc).isoformat(),
        **kwargs,
    }).eq("id", run_id).execute()
