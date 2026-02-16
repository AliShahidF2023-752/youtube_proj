"""
=============================================================================
ARTICLE DEDUPLICATION — Filters duplicate and outdated articles
=============================================================================

This module ensures we don't generate duplicate videos from the same news.
Three layers of deduplication are applied:

  1. HASH-BASED (exact match):
     SHA-256 hash of "title|url" — catches exact duplicate articles.
     Checked against both the database and the current crawl batch.

  2. TITLE SIMILARITY (fuzzy match):
     Uses Python's SequenceMatcher to detect articles with near-identical
     titles (e.g., same story from different sources). Default threshold
     is 0.85 (85% similarity).

  3. FRESHNESS FILTER:
     Articles older than max_age_days are discarded to keep content timely.
     Default is 3 days.

PERFORMANCE NOTES:
  • Title similarity check is O(n²) within a batch, which is acceptable
    for typical crawl batch sizes (< 200 articles).
  • For large-scale deployments, consider using locality-sensitive hashing.
=============================================================================
"""

import datetime
from difflib import SequenceMatcher
from typing import List, Dict, Any, Set
from loguru import logger


def deduplicate_articles(
    articles: List[Dict[str, Any]],
    existing_hashes: Set[str],
    similarity_threshold: float = 0.85,
    max_age_days: int = 3,
) -> List[Dict[str, Any]]:
    """
    Filter out duplicate and outdated articles through three-layer dedup.

    Processing order for each article:
      1. Check if hash exists in the database → skip if duplicate
      2. Check if hash was already seen in this batch → skip if duplicate
      3. Check if article is older than max_age_days → skip if too old
      4. Compare title against all previously accepted titles → skip if similar

    Args:
        articles:             List of article dicts from crawlers.
        existing_hashes:      Set of SHA-256 hashes already in the database.
        similarity_threshold: Title similarity ratio (0.0 – 1.0) above which
                              two articles are considered duplicates.
                              Default 0.85 = 85% match.
        max_age_days:         Maximum article age in days. Articles older than
                              this are discarded. Default is 3 days.

    Returns:
        Filtered list of unique, fresh articles ready for processing.
    """
    now = datetime.datetime.utcnow()
    cutoff = now - datetime.timedelta(days=max_age_days)

    unique = []           # Accepted unique articles
    seen_hashes = set()   # Track hashes within this batch
    seen_titles = []      # Track titles for similarity checking

    for article in articles:
        article_hash = article.get("hash", "")
        title = article.get("title", "")

        # ── Layer 1: Exact hash match against database ────────────────
        if article_hash and article_hash in existing_hashes:
            logger.debug(f"Skipping (DB duplicate): {title[:60]}")
            continue

        # ── Layer 2: Exact hash match within current batch ────────────
        if article_hash and article_hash in seen_hashes:
            logger.debug(f"Skipping (batch duplicate): {title[:60]}")
            continue

        # ── Layer 3: Freshness check ──────────────────────────────────
        pub_date = article.get("published_at")
        if pub_date and isinstance(pub_date, datetime.datetime) and pub_date < cutoff:
            logger.debug(f"Skipping (older than {max_age_days} days): {title[:60]}")
            continue

        # ── Layer 4: Title similarity check (fuzzy dedup) ─────────────
        # Compare against all titles accepted in this batch so far
        is_similar = False
        for existing_title in seen_titles:
            ratio = SequenceMatcher(None, title.lower(), existing_title.lower()).ratio()
            if ratio >= similarity_threshold:
                logger.debug(
                    f"Skipping (similar title, ratio={ratio:.2f}): {title[:60]}"
                )
                is_similar = True
                break

        if is_similar:
            continue

        # ── Article passes all checks — accept it ─────────────────────
        if article_hash:
            seen_hashes.add(article_hash)
        seen_titles.append(title)
        unique.append(article)

    logger.info(f"Dedup result: {len(articles)} input → {len(unique)} unique articles")
    return unique
