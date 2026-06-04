import asyncio
import time

from .config import MAX_CONCURRENT, MAX_POSTS
from .scraper import scrape_all
from .storage import get_supabase_client, normalize_apify_post, upsert_raw_posts


def load_groups(path: str = "groups.txt") -> list[str]:
    with open(path) as f:
        return [line.strip() for line in f if line.strip() and not line.startswith("#")]


def main() -> None:
    group_urls = load_groups()
    if not group_urls:
        print("No groups found in groups.txt")
        return

    supabase = get_supabase_client()

    print(f"Scraping {len(group_urls)} groups (max {MAX_CONCURRENT} concurrent)...")
    start = time.monotonic()

    results = asyncio.run(scrape_all(group_urls, max_posts=MAX_POSTS))

    elapsed = time.monotonic() - start
    total_posts = sum(len(items) for _, items, _, _ in results)
    print(f"\nDone in {elapsed:.1f}s — {total_posts} total posts from {len(results)} groups")

    total_inserted = 0
    total_skipped = 0
    total_errors = 0

    for group_url, items, _, _ in results:
        print(f"\nStoring {len(items)} posts from {group_url}...")
        normalized = []
        for item in items:
            try:
                normalized.append(normalize_apify_post(item, group_url))
            except Exception as e:
                print(f"  Normalize error: {e}")
                total_errors += 1

        inserted, skipped = upsert_raw_posts(supabase, normalized)
        total_inserted += inserted
        total_skipped += skipped
        print(f"  Inserted: {inserted}  Duplicates skipped: {skipped}")

    print(
        f"\nSummary: {total_inserted} inserted, {total_skipped} duplicates skipped,"
        f" {total_errors} normalize errors"
    )


if __name__ == "__main__":
    main()
