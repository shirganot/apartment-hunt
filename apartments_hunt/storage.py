import hashlib
import os

from supabase import Client, create_client

from .config import BATCH_SIZE


def get_supabase_client() -> Client:
    return create_client(
        os.environ["SUPABASE_URL"],
        os.environ["SUPABASE_SERVICE_ROLE_KEY"],
    )


def normalize_apify_post(raw_item: dict, group_url: str) -> dict:
    user = raw_item.get("user") or {}
    if not isinstance(user, dict):
        user = {}

    post_url = raw_item.get("url") or raw_item.get("postUrl")
    if not post_url:
        content = raw_item.get("text") or ""
        posted_at = str(raw_item.get("time") or "")
        digest = hashlib.sha256(f"{content}{group_url}{posted_at}".encode()).hexdigest()
        post_url = f"hash:{digest}"

    return {
        "post_url": post_url,
        "group_url": group_url,
        "content": raw_item.get("text"),
        "author_name": user.get("name"),
        "posted_at": raw_item.get("time"),
        "likes_count": raw_item.get("likesCount"),
        "comments_count": raw_item.get("commentsCount"),
        "shares_count": raw_item.get("sharesCount"),
        "raw_data": raw_item,
    }


def upsert_raw_posts(supabase: Client, posts: list[dict]) -> tuple[int, int]:
    """Upsert posts in batches. Returns (inserted, skipped_duplicates)."""
    if not posts:
        return 0, 0

    inserted = 0
    skipped = 0

    for i in range(0, len(posts), BATCH_SIZE):
        batch = posts[i : i + BATCH_SIZE]
        try:
            result = (
                supabase.table("facebook_raw_posts")
                .upsert(batch, on_conflict="post_url", ignore_duplicates=True)
                .execute()
            )
            batch_inserted = len(result.data) if result.data else 0
            inserted += batch_inserted
            skipped += len(batch) - batch_inserted
        except Exception as e:
            print(f"  Error on batch {i // BATCH_SIZE + 1}: {e}")
            skipped += len(batch)

    return inserted, skipped
