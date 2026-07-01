import asyncio

from apify_client import ApifyClientAsync

from .config import settings
from .logger import get_logger

log = get_logger()


async def scrape_group(
    client: ApifyClientAsync,
    group_url: str,
    semaphore: asyncio.Semaphore,
    max_posts: int = 50,
) -> tuple[str, list[dict], str, str]:
    async with semaphore:
        log.info("Scraping group", extra={"url": group_url})
        proxy: dict = {"useApifyProxy": True}
        if settings.apify_proxy_groups:
            proxy["apifyProxyGroups"] = [g.strip() for g in settings.apify_proxy_groups.split(",")]

        run_input = {
            "startUrls": [{"url": group_url}],
            "resultsLimit": max_posts,
            "maxPostComments": 0,
            "maxReviews": 0,
            "scrapePosts": True,
            "scrapeAbout": False,
            "scrapeMembers": False,
            "scrapeEvents": False,
            "proxy": proxy,
        }
        apify_run = await client.actor("apify/facebook-groups-scraper").call(run_input=run_input)
        apify_run_id: str = apify_run.id
        dataset_id: str = apify_run.default_dataset_id
        posts = [post async for post in client.dataset(dataset_id).iterate_items()]
        log.info("Group scraped", extra={"url": group_url, "posts": len(posts), "apify_run_id": apify_run_id})
        return group_url, posts, apify_run_id, dataset_id


async def scrape_all(
    group_urls: list[str], max_posts: int = 50
) -> list[tuple[str, list[dict], str, str]]:
    semaphore = asyncio.Semaphore(settings.max_concurrent)
    client = ApifyClientAsync(settings.apify_api_token)
    tasks = []
    for index, url in enumerate(group_urls):
        if index > 0:
            await asyncio.sleep(settings.launch_delay)
        tasks.append(asyncio.create_task(scrape_group(client, url, semaphore, max_posts)))

    gather_results = await asyncio.gather(*tasks, return_exceptions=True)

    successful = []
    for url, gather_result in zip(group_urls, gather_results):
        if isinstance(gather_result, Exception):
            log.error("Group scrape failed", extra={"url": url, "error": str(gather_result)})
        else:
            successful.append(gather_result)
    return successful
