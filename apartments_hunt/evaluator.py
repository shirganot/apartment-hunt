import asyncio
import json

import litellm
from supabase import Client

from .config import settings
from .logger import get_logger
from .notifier import send_match

log = get_logger()

SYSTEM_PROMPT = """
You are a real estate matching agent. You will be given:
1. A search profile describing what a person is looking for in an apartment
2. A listing extracted from a Facebook group post

Decide if the listing matches the search criteria.

Rules:
- Return is_match=true only if the listing clearly fits the criteria.
- If critical information is missing (e.g. no price listed but a budget was specified), lean toward is_match=false.
- Write a concise reason in 1-2 sentences explaining your decision.

Output a JSON object with exactly two fields:
- is_match (boolean)
- reason (string|null)
"""


def _format_listing_for_prompt(listing: dict) -> str:
    fields = [
        ("Type", listing.get("post_type")),
        ("Title", listing.get("title")),
        ("Summary", listing.get("summary")),
        ("Price", listing.get("price")),
        ("Location", listing.get("location_text")),
        ("Rooms", listing.get("rooms")),
        ("Floor", listing.get("floor")),
        ("Elevator", listing.get("elevator")),
        ("Parking", listing.get("parking")),
        ("Balcony", listing.get("balcony")),
        ("Furnished", listing.get("furnished")),
        ("Important details", listing.get("important_details")),
    ]
    return "\n".join(f"{label}: {value}" for label, value in fields if value is not None)


def _match_listing_to_profile(profile_description: str, listing: dict) -> dict:
    prompt = f"Search criteria:\n{profile_description}\n\nListing:\n{_format_listing_for_prompt(listing)}"
    response = litellm.completion(
        model=settings.evaluation_model,
        messages=[
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": prompt},
        ],
        response_format={"type": "json_object"},
    )
    return json.loads(response.choices[0].message.content)


async def _evaluate_one(
    listing_id: str,
    listing: dict,
    profile_id: str,
    profile_description: str,
    semaphore: asyncio.Semaphore,
) -> tuple[str, str, dict | None]:
    async with semaphore:
        try:
            match_result = await asyncio.to_thread(
                _match_listing_to_profile, profile_description, listing
            )
            return listing_id, profile_id, match_result
        except Exception as e:
            log.error("Evaluation failed", extra={"listing_id": str(listing_id), "error": str(e)})
            return listing_id, profile_id, None


def fetch_active_profiles(supabase: Client) -> list[dict]:
    response = (
        supabase.table("search_profiles")
        .select("id, name, description")
        .eq("is_active", True)
        .execute()
    )
    return response.data or []


def fetch_unevaluated_listings(supabase: Client, profile_id: str) -> list[dict]:
    response = supabase.rpc("get_unevaluated_listings", {"p_profile_id": profile_id}).execute()
    return response.data or []


def upsert_evaluations(supabase: Client, evaluation_rows: list[dict]) -> tuple[int, int]:
    total_inserted = 0
    total_errors = 0
    for batch_start in range(0, len(evaluation_rows), settings.batch_size):
        batch = evaluation_rows[batch_start : batch_start + settings.batch_size]
        batch_number = batch_start // settings.batch_size + 1
        try:
            supabase.table("listing_evaluations").upsert(
                batch, on_conflict="listing_id,profile_id"
            ).execute()
            total_inserted += len(batch)
        except Exception as e:
            log.error("Evaluation upsert failed", extra={"batch": batch_number, "error": str(e)})
            total_errors += len(batch)
    return total_inserted, total_errors


async def evaluate_all(supabase: Client) -> tuple[int, int, int]:
    """Returns (evaluated, matched, errors)."""
    profiles = fetch_active_profiles(supabase)
    if not profiles:
        log.warning("No active search profiles found — add rows to the search_profiles table.")
        return 0, 0, 0

    semaphore = asyncio.Semaphore(settings.extraction_max_concurrent)

    total_evaluated = 0
    total_matched = 0
    total_errors = 0

    for profile in profiles:
        profile_id = profile["id"]
        profile_name = profile["name"]
        profile_description = profile["description"]

        pending_listings = fetch_unevaluated_listings(supabase, profile_id)
        if not pending_listings:
            log.info("No new listings to evaluate", extra={"profile": profile_name})
            continue

        log.info("Evaluating listings", extra={"profile": profile_name, "count": len(pending_listings), "model": settings.evaluation_model})

        evaluation_results = await asyncio.gather(*[
            _evaluate_one(
                row["listing_id"],
                row["listing_data"],
                profile_id,
                profile_description,
                semaphore,
            )
            for row in pending_listings
        ])

        evaluation_rows = []
        for listing_id, profile_id, match_result in evaluation_results:
            if match_result is None:
                total_errors += 1
                continue
            is_match = match_result.get("is_match", False)
            match_reason = match_result.get("reason")
            evaluation_rows.append({
                "listing_id": listing_id,
                "profile_id": profile_id,
                "is_match": is_match,
                "match_reason": match_reason,
            })
            if is_match:
                matched_listing = next(
                    (row["listing_data"] for row in pending_listings if row["listing_id"] == listing_id),
                    {},
                )
                send_match(profile_name, matched_listing, match_reason)

        inserted, upsert_errors = upsert_evaluations(supabase, evaluation_rows)
        matched_count = sum(1 for ev in evaluation_rows if ev["is_match"])
        total_evaluated += inserted
        total_matched += matched_count
        total_errors += upsert_errors

        log.info("Evaluation done", extra={"profile": profile_name, "evaluated": inserted, "matched": matched_count, "errors": upsert_errors})

    return total_evaluated, total_matched, total_errors
