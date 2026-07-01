import asyncio
import time
from datetime import datetime, timezone

from .config import settings
from .evaluator import evaluate_all
from .extractor import extract_all
from .logger import configure_supabase_logging, flush_supabase_logs, get_logger, setup_logging
from .scraper import scrape_all
from .storage import (
    create_run_log,
    finish_run_log,
    get_supabase_client,
    normalize_apify_post,
    upsert_raw_posts,
)

setup_logging()
log = get_logger()


def load_groups(path: str = "groups.txt") -> list[str]:
    with open(path) as f:
        return [line.strip() for line in f if line.strip() and not line.startswith("#")]


def main() -> None:
    group_urls = load_groups()
    if not group_urls:
        log.warning("No groups found in groups.txt")
        return

    supabase = get_supabase_client()
    started_at = datetime.now(timezone.utc)
    run_id = create_run_log(supabase, started_at, len(group_urls))
    configure_supabase_logging(supabase, run_id)
    log.info("Run started", extra={"run_id": run_id, "groups": len(group_urls)})

    try:
        log.info("Scraping groups", extra={"count": len(group_urls), "max_concurrent": settings.max_concurrent})
        scrape_start = time.monotonic()
        scrape_results = asyncio.run(scrape_all(group_urls, max_posts=settings.max_posts))
        scrape_elapsed = time.monotonic() - scrape_start

        total_posts = sum(len(posts) for _, posts, _, _ in scrape_results)
        log.info("Scrape done", extra={"elapsed_seconds": round(scrape_elapsed, 1), "posts": total_posts, "groups": len(scrape_results)})

        total_inserted = 0
        total_skipped = 0
        total_normalize_errors = 0

        for group_url, raw_posts, _, _ in scrape_results:
            log.info("Storing posts", extra={"count": len(raw_posts), "group": group_url})
            normalized_posts = []
            for raw_post in raw_posts:
                try:
                    normalized_posts.append(normalize_apify_post(raw_post, group_url))
                except Exception as e:
                    log.error("Normalize failed", extra={"group": group_url, "error": str(e)})
                    total_normalize_errors += 1

            inserted, skipped = upsert_raw_posts(supabase, normalized_posts)
            total_inserted += inserted
            total_skipped += skipped
            log.info("Storage result", extra={"inserted": inserted, "skipped": skipped, "group": group_url})

        log.info("Storage done", extra={"inserted": total_inserted, "skipped": total_skipped, "normalize_errors": total_normalize_errors})

        log.info("Extracting all new posts")
        posts_extracted, extraction_errors = asyncio.run(extract_all(supabase))

        log.info("Evaluating against search profiles")
        listings_evaluated, listings_matched, evaluation_errors = asyncio.run(evaluate_all(supabase))

        finish_run_log(supabase, run_id, "success",
            posts_scraped=total_posts,
            posts_inserted=total_inserted,
            posts_skipped=total_skipped,
            normalize_errors=total_normalize_errors,
            posts_extracted=posts_extracted,
            extraction_errors=extraction_errors,
            listings_evaluated=listings_evaluated,
            listings_matched=listings_matched,
            evaluation_errors=evaluation_errors,
        )
        log.info("Run completed", extra={"run_id": run_id})

    except Exception as e:
        log.exception("Run failed", extra={"run_id": run_id, "error": str(e)})
        finish_run_log(supabase, run_id, "error", error_message=str(e))
        raise

    finally:
        flush_supabase_logs()


if __name__ == "__main__":
    main()
