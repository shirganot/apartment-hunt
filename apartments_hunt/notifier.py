import json
import urllib.request

from .config import settings
from .logger import get_logger

log = get_logger()

_API = "https://api.telegram.org/bot{token}/sendMessage"


def _esc(text: str) -> str:
    return str(text).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _build_message(profile_name: str, listing: dict, reason: str | None) -> str:
    lines = [f"<b>New match</b> for <i>{_esc(profile_name)}</i>\n"]

    if listing.get("title"):
        lines.append(f"<b>{_esc(listing['title'])}</b>")
    if listing.get("summary"):
        lines.append(_esc(listing["summary"]))

    lines.append("")

    if listing.get("location_text"):
        lines.append(f"📍 {_esc(listing['location_text'])}")
    if listing.get("price"):
        lines.append(f"💰 ₪{int(listing['price']):,}/month")

    specs = []
    if listing.get("rooms"):
        specs.append(f"{listing['rooms']} rooms")
    if listing.get("floor") is not None:
        specs.append(f"floor {listing['floor']}")
    if specs:
        lines.append("🏠 " + " | ".join(specs))

    features = []
    if listing.get("elevator"):
        features.append("elevator")
    if listing.get("parking"):
        features.append("parking")
    if listing.get("balcony"):
        features.append("balcony")
    if listing.get("furnished"):
        features.append("furnished")
    if features:
        lines.append("✅ " + ", ".join(features))

    if reason:
        lines.append(f"\n<i>{_esc(reason)}</i>")

    if listing.get("post_url"):
        lines.append(f'\n<a href="{listing["post_url"]}">View post</a>')

    return "\n".join(lines)


def send_match(profile_name: str, listing: dict, reason: str | None) -> None:
    if not settings.telegram_bot_token or not settings.telegram_chat_id:
        log.warning("Telegram not configured — skipping notification.")
        return

    text = _build_message(profile_name, listing, reason)
    payload = json.dumps({
        "chat_id": settings.telegram_chat_id,
        "text": text,
        "parse_mode": "HTML",
        "disable_web_page_preview": True,
    }).encode()

    req = urllib.request.Request(
        _API.format(token=settings.telegram_bot_token),
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            if resp.status != 200:
                log.error("Telegram API error", extra={"status": resp.status, "profile": profile_name})
            else:
                log.info("Telegram notification sent", extra={"profile": profile_name})
    except Exception as e:
        log.error("Telegram notification failed", extra={"profile": profile_name, "error": str(e)})
