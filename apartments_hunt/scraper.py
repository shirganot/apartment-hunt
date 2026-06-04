import asyncio
import os

from apify_client import ApifyClientAsync

from .config import LAUNCH_DELAY, MAX_CONCURRENT


async def scrape_group(
    client: ApifyClientAsync,
    group_url: str,
    semaphore: asyncio.Semaphore,
    max_posts: int = 50,
) -> tuple[str, list[dict], str, str]:
    async with semaphore:
        print(f"Starting: {group_url}")
        proxy: dict = {"useApifyProxy": True}
        proxy_groups_env = os.environ.get("APIFY_PROXY_GROUPS", "")
        if proxy_groups_env:
            proxy["apifyProxyGroups"] = [g.strip() for g in proxy_groups_env.split(",")]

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
        run = await client.actor("apify/facebook-groups-scraper").call(run_input=run_input)
        run_id: str = run.id
        dataset_id: str = run.default_dataset_id
        items = [item async for item in client.dataset(dataset_id).iterate_items()]
        print(f"Done: {group_url} — {len(items)} posts (run={run_id})")
        return group_url, items, run_id, dataset_id


async def scrape_all(
    group_urls: list[str], max_posts: int = 50
) -> list[tuple[str, list[dict], str, str]]:
    token = os.environ["APIFY_API_TOKEN"]
    semaphore = asyncio.Semaphore(MAX_CONCURRENT)

    client = ApifyClientAsync(token)
    tasks = []
    for i, url in enumerate(group_urls):
        if i > 0:
            await asyncio.sleep(LAUNCH_DELAY)
        tasks.append(asyncio.create_task(scrape_group(client, url, semaphore, max_posts)))

    results = await asyncio.gather(*tasks, return_exceptions=True)

    output = []
    for url, result in zip(group_urls, results):
        if isinstance(result, Exception):
            print(f"Failed {url}: {result}")
        else:
            output.append(result)
    return output
