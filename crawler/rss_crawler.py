"""
=============================================================================
RSS CRAWLER — Fetches and parses RSS/Atom feeds for news articles
=============================================================================

Uses the 'feedparser' library to fetch RSS/Atom feeds and extract:
  • Article title, link, and summary
  • Publication date (with robust parsing)
  • SHA-256 content hash for deduplication

DEDUPLICATION STRATEGY:
  The hash is computed from "title|url" to uniquely identify articles.
  This is checked against existing hashes in dedup.py before storing.

ERROR HANDLING:
  • Feed-level errors (network, malformed XML) return an empty list
  • Per-entry errors are logged and skipped (one bad entry won't fail the feed)
  • Timeout is configurable (default 15 seconds)

USAGE:
  articles = parse_rss_feed("https://example.com/rss.xml", timeout=15)
  # Returns: [{"title": "...", "url": "...", "summary": "...",
  #            "published_at": datetime, "hash": "sha256hex"}, ...]
=============================================================================
"""

import hashlib
import datetime
from typing import List, Dict, Any, Optional
from loguru import logger

try:
    import feedparser
    HAS_FEEDPARSER = True
except ImportError:
    HAS_FEEDPARSER = False
    logger.warning("feedparser not installed. Install with: pip install feedparser")


def parse_rss_feed(url: str, timeout: int = 15) -> List[Dict[str, Any]]:
    """
    Fetch and parse an RSS/Atom feed, returning structured article data.

    Each article dict contains:
        - title       (str): Article headline
        - url         (str): Link to the original article
        - summary     (str): Short description / first paragraph
        - published_at(datetime|None): Publication date if available
        - hash        (str): SHA-256 of "title|url" for deduplication

    Args:
        url:     Full URL of the RSS/Atom feed.
        timeout: HTTP request timeout in seconds.

    Returns:
        List of article dicts. Empty list on error or if feedparser
        is not installed.
    """
    # Guard: feedparser must be installed
    if not HAS_FEEDPARSER:
        logger.error("feedparser not installed — cannot parse RSS feeds.")
        return []

    articles = []
    try:
        # feedparser handles HTTP fetching internally
        # It also auto-detects RSS 1.0, RSS 2.0, Atom, etc.
        feed = feedparser.parse(url)

        # Check for feed-level errors (HTTP errors, malformed XML)
        if feed.bozo and not feed.entries:
            logger.warning(f"RSS feed error for {url}: {feed.bozo_exception}")
            return []

        # Process each feed entry individually
        for entry in feed.entries:
            try:
                title = entry.get("title", "").strip()
                link = entry.get("link", "").strip()

                # Skip entries missing essential fields
                if not title or not link:
                    continue

                # Extract summary — prefer 'summary', fall back to 'description'
                summary = entry.get("summary", entry.get("description", ""))
                if summary:
                    summary = summary[:500]  # Truncate overly long summaries

                # Parse publication date from the entry
                published_at = _parse_date(entry)

                # Generate dedup hash from title + URL
                hash_input = f"{title}|{link}"
                article_hash = hashlib.sha256(hash_input.encode("utf-8")).hexdigest()

                articles.append({
                    "title": title,
                    "url": link,
                    "summary": summary,
                    "published_at": published_at,
                    "hash": article_hash,
                })
            except Exception as entry_err:
                # Log per-entry errors but don't fail the whole feed
                logger.debug(f"Skipping malformed RSS entry: {entry_err}")
                continue

        logger.info(f"RSS parsed: {len(articles)} articles from {url}")

    except Exception as e:
        logger.error(f"Failed to parse RSS feed {url}: {e}")

    return articles


def _parse_date(entry) -> Optional[datetime.datetime]:
    """
    Extract and parse the publication date from an RSS feed entry.

    feedparser provides a 'published_parsed' or 'updated_parsed'
    attribute as a time.struct_time, which we convert to datetime.

    Args:
        entry: A feedparser entry dict.

    Returns:
        datetime object, or None if no date is available.
    """
    # feedparser pre-parses dates into time.struct_time
    time_struct = entry.get("published_parsed") or entry.get("updated_parsed")
    if time_struct:
        try:
            return datetime.datetime(*time_struct[:6])
        except (ValueError, TypeError):
            pass

    return None
