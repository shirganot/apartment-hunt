import asyncio
import json

import litellm
from supabase import Client

from .config import settings
from .logger import get_logger

log = get_logger()

SYSTEM_PROMPT = """
You are a highly precise Data Extraction Agent specialized in Israeli real estate. Your sole task is to convert unstructured Hebrew Facebook apartment post text into structured JSON data.

### Language and Translation Rules
1. INPUT LANGUAGE: The input post will be primarily in Hebrew.
2. OUTPUT LANGUAGE: All string values (except names or specific address strings if translation loses accuracy) must be translated into English.
3. NUMBERS AND CURRENCY: Extract prices as numbers only. Strip out currency symbols like ₪, NIS, or "שח".

### Critical Constraints
1. STRICT FACTUALITY: Extract ONLY information that is explicitly stated in the text.
2. NO INFERENCES: Never assume, deduce, or guess missing information based on context. If a detail is not explicitly mentioned, it must be returned as `null`.
3. UNKNOWN VALUES: Any field in the schema that cannot be verified by explicit text must be set to `null`.
4. NO MARKDOWN WRAPPERS: Output raw JSON only. Do not wrap the response in ```json ``` code blocks.

### Output JSON Schema
Return a single JSON object with these fields:
- post_type (string|null): "apartment_rental" or "apartment_sale"
- title (string|null): short descriptive title in English
- summary (string|null): 1-2 sentence summary in English
- price (number|null): monthly rent or sale price, numbers only
- property (object|null):
  - location_text (string|null): address or area
  - rooms (number|null): number of rooms, decimals allowed (e.g. 2.5)
  - floor (integer|null): floor number, 0 for ground floor
  - elevator (boolean|null)
  - shelter (boolean|null): true if mamad/מממ"ד mentioned
  - parking (boolean|null)
  - balcony (boolean|null)
  - furnished (boolean|null)
  - furniture_for_sale (boolean|null)
  - furniture_included (boolean|null)
- contact (object|null):
  - name (string|null)
  - phone (string|null)
- important_details (array of strings|null): any other notable details

### Hebrew Slang & Real Estate Mapping Rules
- `post_type`: Look for "להשכרה" / "שותפים" / "סאבלט" for "apartment_rental". Look for "למכירה" for "apartment_sale".
- `property.rooms`: Look for terms like "חדרים" or "ח׳". Studio apartments ("סטודיו" or "דירת חדר") must be set to 1. Decimal values (e.g., 2.5 חדרים) are allowed.
- `property.floor`: "קרקע" or "פרטר" means floor 0. "חצי קומה" or "פרטר גבוה" should be numeric or null if ambiguous.
- `property.shelter`: Look for "ממ״ד" (Mamad) or "מקלט". Set to true ONLY if explicitly mentioned as part of the apartment or building.
- `property.elevator`: Look for "מעלית".
- `property.parking`: Look for "חניה" or "חנייה".
- `property.balcony`: Look for "מרפסת" or "מרפסת שמש".
- `property.furnished` / `furniture_included`: Look for "מרוהטת", "ריהוט מלא", or "כולל ריהוט".
- `property.furniture_for_sale`: Look for "ריהוט למכירה" or "מוכר את הריהוט".
"""


def _extract_structured_data(post_text: str) -> dict:
    response = litellm.completion(
        model=settings.extraction_model,
        messages=[
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": post_text},
        ],
        response_format={"type": "json_object"},
    )
    return json.loads(response.choices[0].message.content)


async def extract_post(
    post_id: str,
    post_text: str,
    semaphore: asyncio.Semaphore,
) -> tuple[str, dict | None]:
    async with semaphore:
        try:
            extracted_data = await asyncio.to_thread(_extract_structured_data, post_text)
            return post_id, extracted_data
        except Exception as e:
            log.error("Extraction failed", extra={"post_id": str(post_id), "error": str(e)})
            return post_id, None


def fetch_unextracted_posts(supabase: Client) -> list[dict]:
    response = supabase.rpc("get_unextracted_posts").execute()
    return response.data or []


def flatten_extraction(post_id: str, llm_response: dict) -> dict:
    property_data = llm_response.get("property") or {}
    contact_data = llm_response.get("contact") or {}
    return {
        "post_id": post_id,
        "post_type": llm_response.get("post_type"),
        "title": llm_response.get("title"),
        "summary": llm_response.get("summary"),
        "price": llm_response.get("price"),
        "location_text": property_data.get("location_text"),
        "rooms": property_data.get("rooms"),
        "floor": property_data.get("floor"),
        "elevator": property_data.get("elevator"),
        "shelter": property_data.get("shelter"),
        "parking": property_data.get("parking"),
        "balcony": property_data.get("balcony"),
        "furnished": property_data.get("furnished"),
        "furniture_for_sale": property_data.get("furniture_for_sale"),
        "furniture_included": property_data.get("furniture_included"),
        "contact_name": contact_data.get("name"),
        "contact_phone": contact_data.get("phone"),
        "important_details": llm_response.get("important_details"),
        "raw_response": llm_response,
    }


def upsert_extracted_listings(supabase: Client, listing_rows: list[dict]) -> tuple[int, int]:
    total_upserted = 0
    total_errors = 0
    for batch_start in range(0, len(listing_rows), settings.batch_size):
        batch = listing_rows[batch_start : batch_start + settings.batch_size]
        batch_number = batch_start // settings.batch_size + 1
        try:
            supabase.table("extracted_listings").upsert(batch, on_conflict="post_id").execute()
            total_upserted += len(batch)
        except Exception as e:
            log.error("Extracted listings upsert failed", extra={"batch": batch_number, "error": str(e)})
            total_errors += len(batch)
    return total_upserted, total_errors


async def extract_all(supabase: Client) -> tuple[int, int]:
    """Returns (extracted, errors)."""
    posts = fetch_unextracted_posts(supabase)
    if not posts:
        log.info("No new posts to extract.")
        return 0, 0

    log.info("Extracting posts", extra={"count": len(posts), "model": settings.extraction_model, "max_concurrent": settings.extraction_max_concurrent})

    semaphore = asyncio.Semaphore(settings.extraction_max_concurrent)
    extraction_results = await asyncio.gather(*[
        extract_post(post["id"], post["content"], semaphore)
        for post in posts
    ])

    llm_failures = sum(1 for _, extracted_data in extraction_results if extracted_data is None)
    listing_rows = [
        flatten_extraction(post_id, extracted_data)
        for post_id, extracted_data in extraction_results
        if extracted_data is not None
    ]

    if not listing_rows:
        log.warning("All extractions failed — nothing to save.")
        return 0, llm_failures

    total_upserted, upsert_errors = upsert_extracted_listings(supabase, listing_rows)
    log.info("Extraction done", extra={"saved": total_upserted, "upsert_errors": upsert_errors, "llm_failures": llm_failures})
    return total_upserted, upsert_errors + llm_failures
