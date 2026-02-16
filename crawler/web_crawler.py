"""
=============================================================================
WEB CRAWLER — Scrapes individual web pages for article content
=============================================================================

Fetches a single web page and extracts:
  • Article title (from <h1>, <title>, or OpenGraph meta tags)
  • Full body text (from <article>, <main>, or fallback selectors)
  • Publication date (from <time> tags or meta tags)
  • SHA-256 content hash for deduplication

This module is used for "web" and "direct" source types, where we
need to scrape the actual page rather than parse an RSS feed.

SELECTOR PRIORITY:
  Title: og:title meta → <h1> → <title> tag
  Body:  <article> → <main> → <div class="content"> → all <p> tags
  Date:  <time datetime="..."> → article:published_time meta → date meta

ERROR HANDLING:
  • Returns None on any HTTP error or parsing failure
  • Respects timeout to avoid hanging on slow sites
  • Gracefully handles missing elements (returns partial data)

USAGE:
  article = scrape_article("https://example.com/news/story.html")
  # Returns: {"title": "...", "url": "...", "full_text": "...",
  #           "summary": "...", "published_at": datetime, "hash": "sha256"} or None
=============================================================================
"""

import hashlib
import datetime
from typing import Optional, Dict, Any
from loguru import logger

try:
    import requests
    HAS_REQUESTS = True
except ImportError:
    HAS_REQUESTS = False

try:
    from bs4 import BeautifulSoup
    HAS_BS4 = True
except ImportError:
    HAS_BS4 = False


def scrape_article(url: str, timeout: int = 15) -> Optional[Dict[str, Any]]:
    """
    Scrape a single web page and extract article content.

    Attempts to extract structured article data from HTML using multiple
    fallback strategies for each field (title, body, date).

    Args:
        url:     Full URL of the article page.
        timeout: HTTP request timeout in seconds.

    Returns:
        Dict with keys: title, url, full_text, summary, published_at, hash.
        Returns None if the page cannot be fetched or parsed.
    """
    # Guard: required libraries
    if not HAS_REQUESTS or not HAS_BS4:
        logger.error("requests and beautifulsoup4 required for web crawling.")
        return None

    try:
        # Fetch the page with a browser-like User-Agent to avoid blocks
        headers = {
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/120.0.0.0 Safari/537.36"
            )
        }
        response = requests.get(url, headers=headers, timeout=timeout)
        response.raise_for_status()

        # Parse the HTML content
        soup = BeautifulSoup(response.text, "html.parser")

        # ── Extract Title ─────────────────────────────────────────────
        title = _extract_title(soup)
        if not title:
            logger.warning(f"No title found for {url}")
            return None

        # ── Extract Body Text ─────────────────────────────────────────
        full_text = _extract_body(soup)

        # ── Extract Summary (first 500 chars of body) ─────────────────
        summary = full_text[:500] if full_text else ""

        # ── Extract Publication Date ──────────────────────────────────
        published_at = _extract_date(soup)

        # ── Generate Dedup Hash ───────────────────────────────────────
        hash_input = f"{title}|{url}"
        article_hash = hashlib.sha256(hash_input.encode("utf-8")).hexdigest()

        logger.info(f"Scraped article: {title[:60]}...")
        return {
            "title": title,
            "url": url,
            "full_text": full_text,
            "summary": summary,
            "published_at": published_at,
            "hash": article_hash,
        }

    except requests.exceptions.Timeout:
        logger.warning(f"Timeout scraping {url}")
        return None
    except requests.exceptions.RequestException as e:
        logger.error(f"HTTP error scraping {url}: {e}")
        return None
    except Exception as e:
        logger.error(f"Failed to scrape {url}: {e}")
        return None


def _extract_title(soup: "BeautifulSoup") -> str:
    """
    Extract article title using multiple fallback strategies.

    Priority:
      1. OpenGraph meta tag (og:title) — most reliable for articles
      2. First <h1> tag — standard heading
      3. <title> tag — page title (may include site name suffix)

    Args:
        soup: Parsed BeautifulSoup document.

    Returns:
        Article title string, or empty string if not found.
    """
    # Strategy 1: OpenGraph title (most reliable for articles)
    og_title = soup.find("meta", property="og:title")
    if og_title and og_title.get("content"):
        return og_title["content"].strip()

    # Strategy 2: First <h1> heading
    h1 = soup.find("h1")
    if h1 and h1.get_text(strip=True):
        return h1.get_text(strip=True)

    # Strategy 3: <title> tag (fallback — may include site name)
    title_tag = soup.find("title")
    if title_tag and title_tag.get_text(strip=True):
        return title_tag.get_text(strip=True)

    return ""


def _extract_body(soup: "BeautifulSoup") -> str:
    """
    Extract the main article body text.

    Tries several common HTML structures used by news sites and blogs.
    Falls back to collecting all <p> tags if no article container is found.

    Priority:
      1. <article> tag — semantic HTML5 article element
      2. <main> tag — main content area
      3. <div class="content"> or similar — common CMS patterns
      4. All <p> tags — last resort (may include nav/footer text)

    Args:
        soup: Parsed BeautifulSoup document.

    Returns:
        Article body text, or empty string if extraction fails.
    """
    # Strategy 1: <article> tag (semantic HTML5)
    article = soup.find("article")
    if article:
        paragraphs = article.find_all("p")
        if paragraphs:
            return "\n\n".join(p.get_text(strip=True) for p in paragraphs if p.get_text(strip=True))

    # Strategy 2: <main> tag
    main = soup.find("main")
    if main:
        paragraphs = main.find_all("p")
        if paragraphs:
            return "\n\n".join(p.get_text(strip=True) for p in paragraphs if p.get_text(strip=True))

    # Strategy 3: Common content div classes
    for class_name in ["content", "article-body", "post-content", "entry-content", "story-body"]:
        div = soup.find("div", class_=class_name)
        if div:
            paragraphs = div.find_all("p")
            if paragraphs:
                return "\n\n".join(p.get_text(strip=True) for p in paragraphs if p.get_text(strip=True))

    # Strategy 4: Fallback — all <p> tags on the page
    paragraphs = soup.find_all("p")
    if paragraphs:
        # Filter out very short paragraphs (likely navigation/footer)
        body_paragraphs = [p.get_text(strip=True) for p in paragraphs if len(p.get_text(strip=True)) > 40]
        return "\n\n".join(body_paragraphs)

    return ""


def _extract_date(soup: "BeautifulSoup") -> Optional[datetime.datetime]:
    """
    Extract the article publication date from HTML.

    Priority:
      1. <time datetime="..."> attribute — ISO 8601 format
      2. article:published_time meta tag — OpenGraph standard
      3. date/pubdate meta tags — various CMS conventions

    Args:
        soup: Parsed BeautifulSoup document.

    Returns:
        datetime object, or None if no date found.
    """
    # Strategy 1: <time> tag with datetime attribute (ISO 8601)
    time_tag = soup.find("time", attrs={"datetime": True})
    if time_tag:
        return _parse_iso_date(time_tag["datetime"])

    # Strategy 2: OpenGraph article:published_time
    og_date = soup.find("meta", property="article:published_time")
    if og_date and og_date.get("content"):
        return _parse_iso_date(og_date["content"])

    # Strategy 3: Generic date meta tags
    for meta_name in ["date", "pubdate", "publish_date", "article:published"]:
        meta = soup.find("meta", attrs={"name": meta_name})
        if meta and meta.get("content"):
            return _parse_iso_date(meta["content"])

    return None


def _parse_iso_date(date_str: str) -> Optional[datetime.datetime]:
    """
    Parse an ISO 8601 date string into a datetime object.

    Handles common formats:
      • 2024-01-15T10:30:00Z
      • 2024-01-15T10:30:00+05:00
      • 2024-01-15

    Args:
        date_str: ISO 8601 formatted date string.

    Returns:
        datetime object, or None if parsing fails.
    """
    # Strip timezone suffix for simplicity (store as UTC-naive)
    date_str = date_str.strip()
    for fmt in [
        "%Y-%m-%dT%H:%M:%SZ",
        "%Y-%m-%dT%H:%M:%S",
        "%Y-%m-%d",
        "%Y-%m-%dT%H:%M:%S.%fZ",
        "%Y-%m-%dT%H:%M:%S.%f",
    ]:
        try:
            return datetime.datetime.strptime(date_str, fmt)
        except ValueError:
            continue

    # Last resort: try dateutil if available
    try:
        from dateutil.parser import parse as dateutil_parse
        return dateutil_parse(date_str, ignoretz=True)
    except Exception:
        return None
