import logging
import re
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from time import struct_time
from typing import Any
from urllib.parse import urlparse

import feedparser
import requests
from bs4 import BeautifulSoup

from app.config import DATABASE_PATH, REQUEST_TIMEOUT_SECONDS, RSS_FEEDS
from app.ingestion.database import insert_entries

logger = logging.getLogger(__name__)

_EXCLUDED_SEBI_TYPES = (
    (re.compile(r"\bpress\s+releases?\b", re.IGNORECASE), "press_release"),
    (re.compile(r"\borders?\b", re.IGNORECASE), "order"),
)
_SEBI_CIRCULAR_TITLE = re.compile(
    r"^(?:master\s+)?circular\b|\bcircular\s+(?:no\.?|number|dated)\b",
    re.IGNORECASE,
)
_SEBI_CIRCULAR_PATH = re.compile(r"(?:^|/)circulars?(?:/|$)", re.IGNORECASE)


def clean_text(value: Any) -> str:
    if value is None:
        return ""
    return " ".join(
        BeautifulSoup(f"<root>{value}</root>", "html.parser")
        .get_text(" ", strip=True)
        .split()
    )


def classify_document(source: str, title: str, link: str = "") -> str:
    if source == "RBI":
        return "notification"

    for pattern, document_type in _EXCLUDED_SEBI_TYPES:
        if pattern.search(title):
            return document_type
    if _SEBI_CIRCULAR_TITLE.search(title) or _SEBI_CIRCULAR_PATH.search(
        urlparse(link).path
    ):
        return "circular"
    return "other"


def _published_at(entry: Any) -> str:
    parsed: struct_time | None = entry.get("published_parsed") or entry.get(
        "updated_parsed"
    )
    if parsed:
        return datetime(*parsed[:6], tzinfo=timezone.utc).isoformat(timespec="seconds")

    raw_date = clean_text(entry.get("published") or entry.get("updated"))
    if raw_date:
        try:
            parsed_date = parsedate_to_datetime(raw_date)
        except (TypeError, ValueError, OverflowError):
            return raw_date
        if parsed_date.tzinfo is None:
            parsed_date = parsed_date.replace(tzinfo=timezone.utc)
        return parsed_date.astimezone(timezone.utc).isoformat(timespec="seconds")
    return ""


def _entry_metadata(source: str, entry: Any, discovered_at: str) -> dict[str, str] | None:
    title = clean_text(entry.get("title"))
    link = clean_text(entry.get("link"))
    parsed_link = urlparse(link)
    if not title or parsed_link.scheme not in {"http", "https"} or not parsed_link.netloc:
        logger.warning("Skipping malformed %s RSS item without a title or link", source)
        return None

    item_id = clean_text(entry.get("id") or entry.get("guid") or link)

    return {
        "source": source,
        "item_id": item_id,
        "title": title,
        "link": link,
        "summary": clean_text(entry.get("summary")),
        "published_at": _published_at(entry),
        "discovered_at": discovered_at,
        "document_type": classify_document(source, title, link),
        "processing_status": "pending",
    }


def poll_feed(source: str, feed_url: str) -> list[dict[str, str]]:
    try:
        response = requests.get(feed_url, timeout=REQUEST_TIMEOUT_SECONDS)
        response.raise_for_status()
    except requests.RequestException:
        logger.exception("Unable to fetch %s RSS feed", source)
        return []

    try:
        feed = feedparser.parse(response.content)
    except (TypeError, ValueError, UnicodeError):
        logger.exception("Unable to parse %s RSS feed", source)
        return []

    if getattr(feed, "bozo", False):
        logger.warning("The %s RSS feed contains malformed data", source)

    discovered_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    entries = [
        item
        for parsed_entry in feed.entries
        if (item := _entry_metadata(source, parsed_entry, discovered_at)) is not None
    ]
    if not entries:
        logger.info("No usable entries found in %s RSS feed", source)
    return entries


def poll_feeds(db_path: Path = DATABASE_PATH) -> int:
    entries = []
    for source, feed_url in RSS_FEEDS.items():
        entries.extend(poll_feed(source, feed_url))

    inserted = insert_entries(entries, db_path=db_path)
    logger.info("Stored %d new regulatory RSS entries", inserted)
    return inserted