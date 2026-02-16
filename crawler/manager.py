"""
=============================================================================
CRAWL MANAGER — Orchestrates all news source crawling and database storage
=============================================================================

This is the main entry point for the crawling subsystem. It:
  1. Queries all enabled NewsSource records from the database
  2. Dispatches each source to the appropriate crawler (RSS or Web)
  3. Runs deduplication across the combined results
  4. Stores unique, fresh articles to the database
  5. Logs crawl results to SystemLog for admin panel visibility

TWO MODES:
  • crawl_all_sources() — Batch mode: crawls every enabled source
  • crawl_single_source() — Targeted: crawls one specific source by ID

ERROR HANDLING:
  • Per-source errors are caught and logged (one failing source doesn't
    stop the others from being crawled)
  • Database operations are committed per-batch for efficiency
  • System log entries are created for both success and error cases
=============================================================================
"""

import datetime
from typing import Optional
from sqlalchemy.orm import Session
from loguru import logger

from database.models import NewsSource, NewsArticle, SystemLog
from crawler.rss_crawler import parse_rss_feed
from crawler.web_crawler import scrape_article
from crawler.dedup import deduplicate_articles


def crawl_all_sources(db: Session, max_age_days: int = 3, timeout: int = 15) -> int:
    """
    Crawl all enabled news sources and store new articles to the database.

    This function is called by the scheduler pipeline at each scheduled run.
    It processes all enabled sources, deduplicates the combined results,
    and stores unique articles in a single batch commit.

    Args:
        db:           SQLAlchemy database session.
        max_age_days: Maximum article age for freshness filtering (days).
        timeout:      HTTP request timeout for each crawl (seconds).

    Returns:
        Number of new articles stored in the database.
    """
    # Fetch all enabled sources (admin can toggle these in the web panel)
    sources = db.query(NewsSource).filter(NewsSource.enabled == True).all()
    if not sources:
        logger.warning("No enabled news sources found.")
        return 0

    logger.info(f"Crawling {len(sources)} news sources...")

    # ── Build set of existing hashes for dedup ────────────────────────
    # This single query is much more efficient than checking per-article
    existing_hashes = set(
        row[0]
        for row in db.query(NewsArticle.hash).filter(NewsArticle.hash.isnot(None)).all()
    )

    # ── Crawl each source ─────────────────────────────────────────────
    all_articles = []
    for source in sources:
        try:
            if source.source_type == "rss":
                # RSS feeds return multiple articles at once
                articles = parse_rss_feed(source.url, timeout=timeout)
                for article in articles:
                    article["source_id"] = source.id
                all_articles.extend(articles)

            elif source.source_type in ("web", "direct"):
                # Web/direct sources return a single article
                article = scrape_article(source.url, timeout=timeout)
                if article:
                    article["source_id"] = source.id
                    all_articles.append(article)

        except Exception as e:
            # Log error but continue with other sources
            logger.error(f"Error crawling source '{source.name}' ({source.url}): {e}")
            _log_system(db, "ERROR", "crawler", f"Failed to crawl {source.name}: {e}")

    # ── Deduplicate the combined batch ────────────────────────────────
    unique_articles = deduplicate_articles(
        all_articles, existing_hashes, max_age_days=max_age_days
    )

    # ── Store unique articles to the database ─────────────────────────
    stored = 0
    for article_data in unique_articles:
        try:
            article = NewsArticle(
                source_id=article_data["source_id"],
                title=article_data["title"],
                url=article_data["url"],
                summary=article_data.get("summary"),
                full_text=article_data.get("full_text"),
                published_at=article_data.get("published_at"),
                hash=article_data.get("hash"),
            )
            db.add(article)
            stored += 1
        except Exception as e:
            logger.error(f"Error storing article '{article_data.get('title', '?')[:60]}': {e}")

    # Commit all new articles in one batch (more efficient than per-article)
    try:
        db.commit()
    except Exception as e:
        logger.error(f"Database commit failed during crawl: {e}")
        db.rollback()
        return 0

    logger.info(f"Stored {stored} new articles from {len(sources)} sources.")
    _log_system(
        db, "INFO", "crawler",
        f"Crawled {len(sources)} sources, stored {stored} new articles."
    )
    return stored


def crawl_single_source(db: Session, source_id: int, timeout: int = 15) -> int:
    """
    Crawl a single news source by its database ID.

    Useful for the admin panel's "refresh" button or testing individual sources.

    Args:
        db:        SQLAlchemy database session.
        source_id: Primary key of the NewsSource to crawl.
        timeout:   HTTP request timeout in seconds.

    Returns:
        Number of new articles stored.
    """
    # Look up the source
    source = db.query(NewsSource).filter(NewsSource.id == source_id).first()
    if not source:
        logger.warning(f"Source ID {source_id} not found.")
        return 0

    # Get existing hashes for dedup
    existing_hashes = set(
        row[0]
        for row in db.query(NewsArticle.hash).filter(NewsArticle.hash.isnot(None)).all()
    )

    # Crawl based on source type
    articles = []
    try:
        if source.source_type == "rss":
            articles = parse_rss_feed(source.url, timeout=timeout)
        elif source.source_type in ("web", "direct"):
            article = scrape_article(source.url, timeout=timeout)
            if article:
                articles = [article]
    except Exception as e:
        logger.error(f"Error crawling source ID {source_id}: {e}")
        return 0

    # Tag each article with the source ID
    for article in articles:
        article["source_id"] = source.id

    # Deduplicate
    unique = deduplicate_articles(articles, existing_hashes)

    # Store to database
    stored = 0
    for article_data in unique:
        try:
            article = NewsArticle(
                source_id=article_data["source_id"],
                title=article_data["title"],
                url=article_data["url"],
                summary=article_data.get("summary"),
                full_text=article_data.get("full_text"),
                published_at=article_data.get("published_at"),
                hash=article_data.get("hash"),
            )
            db.add(article)
            stored += 1
        except Exception as e:
            logger.error(f"Error storing article: {e}")

    try:
        db.commit()
    except Exception as e:
        logger.error(f"Database commit failed: {e}")
        db.rollback()
        return 0

    return stored


def _log_system(db: Session, level: str, component: str, message: str):
    """
    Create a system log entry in the database.

    These log entries are visible in the admin panel's Logs section.
    Uses a separate commit to ensure logs are always written, even if
    the parent operation later fails.

    Args:
        db:        SQLAlchemy database session.
        level:     Log level — "DEBUG", "INFO", "WARNING", "ERROR".
        component: System component name — "crawler", "llm", "gpu", etc.
        message:   Human-readable log message.
    """
    try:
        log = SystemLog(level=level, component=component, message=message)
        db.add(log)
        db.commit()
    except Exception:
        # If logging fails, rollback and don't propagate the error
        db.rollback()
