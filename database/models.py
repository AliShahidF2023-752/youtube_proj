"""
=============================================================================
DATABASE MODELS — SQLAlchemy ORM for the AI YouTube Automation System
=============================================================================

This module defines all database tables using SQLAlchemy's declarative ORM.
The system uses SQLite for simplicity in the MVP; these models map directly
to database tables and define all relationships between entities.

TABLES OVERVIEW:
  1. NewsSource   — RSS feeds / web pages we crawl for articles
  2. NewsArticle  — Individual crawled news articles
  3. Script       — AI-generated YouTube scripts (from articles)
  4. VideoJob     — Tracks video generation pipeline progress
  5. Channel      — YouTube channel configurations (avatar, voice, schedule)
  6. UploadLog    — Records of YouTube video uploads
  7. SystemLog    — System-wide operational logging

RELATIONSHIPS:
  NewsSource  ──1:N──▶  NewsArticle  ──1:N──▶  Script  ──1:N──▶  VideoJob  ──1:N──▶  UploadLog

DEPLOYMENT NOTES:
  • Tables are auto-created via Base.metadata.create_all() in connection.py
  • SQLite file is stored at data/automation.db by default
  • For production scale, migrate to PostgreSQL by changing DATABASE_URL only
=============================================================================
"""

import datetime
from sqlalchemy import (
    Column, Integer, String, Text, DateTime, Boolean, Float, ForeignKey
)
from sqlalchemy.orm import declarative_base, relationship

# ─── Base class for all models ────────────────────────────────────────────────
# All model classes inherit from this Base. SQLAlchemy uses it to track
# table metadata and generate CREATE TABLE statements automatically.
Base = declarative_base()


# =============================================================================
# 1. NEWS SOURCE — Configurable news feed or web page to crawl
# =============================================================================
class NewsSource(Base):
    """
    Represents a configurable news source (RSS feed, web page, or direct URL).

    FIELDS:
        id          — Auto-incrementing primary key
        name        — Human-readable source name (e.g., "TechCrunch RSS")
        url         — Full URL to the RSS feed or web page (unique constraint)
        source_type — Type of source: "rss" (RSS feed), "web" (scrape page),
                      or "direct" (direct article URL)
        enabled     — Whether this source is actively crawled (can be toggled)
        category    — Optional category tag for filtering (e.g., "technology")
        created_at  — Timestamp when the source was added
        updated_at  — Timestamp of last modification (auto-updated)

    RELATIONSHIPS:
        articles    — All NewsArticle records crawled from this source
                      (cascade delete: removing a source deletes its articles)
    """
    __tablename__ = "news_sources"

    id          = Column(Integer, primary_key=True, autoincrement=True)
    name        = Column(String(255), nullable=False)
    url         = Column(String(1024), nullable=False, unique=True)
    source_type = Column(String(50), default="rss")          # rss | web | direct
    enabled     = Column(Boolean, default=True)
    category    = Column(String(100), nullable=True)
    created_at  = Column(DateTime, default=datetime.datetime.utcnow)
    updated_at  = Column(DateTime, default=datetime.datetime.utcnow,
                         onupdate=datetime.datetime.utcnow)

    # One source → many articles; deleting source cascades to articles
    articles = relationship("NewsArticle", back_populates="source",
                            cascade="all, delete-orphan")


# =============================================================================
# 2. NEWS ARTICLE — Individual crawled article
# =============================================================================
class NewsArticle(Base):
    """
    Stores a single crawled news article.

    FIELDS:
        id           — Auto-incrementing primary key
        source_id    — FK to the source this article came from
        title        — Article headline
        url          — Original article URL
        summary      — Short summary (first ~500 chars or RSS description)
        full_text    — Full article body text (scraped from web)
        published_at — Original publication date (from RSS/meta tags)
        crawled_at   — When our crawler fetched this article
        is_duplicate — Flagged True if dedup detected this as a duplicate
        is_processed — Flagged True once a script has been generated from it
        hash         — SHA-256 hash of "title|url" for fast deduplication

    RELATIONSHIPS:
        source  — Parent NewsSource
        scripts — All Script records generated from this article
    """
    __tablename__ = "news_articles"

    id            = Column(Integer, primary_key=True, autoincrement=True)
    source_id     = Column(Integer, ForeignKey("news_sources.id"), nullable=False)
    title         = Column(String(512), nullable=False)
    url           = Column(String(1024), nullable=False)
    summary       = Column(Text, nullable=True)
    full_text     = Column(Text, nullable=True)
    published_at  = Column(DateTime, nullable=True)
    crawled_at    = Column(DateTime, default=datetime.datetime.utcnow)
    is_duplicate  = Column(Boolean, default=False)
    is_processed  = Column(Boolean, default=False)
    hash          = Column(String(64), nullable=True, index=True)  # Indexed for fast lookups

    source  = relationship("NewsSource", back_populates="articles")
    scripts = relationship("Script", back_populates="article",
                           cascade="all, delete-orphan")


# =============================================================================
# 3. SCRIPT — AI-generated YouTube video script
# =============================================================================
class Script(Base):
    """
    Stores an AI-generated YouTube script derived from a news article.

    The LLM generates structured output with sections (TITLE, HOOK, BODY,
    CAPTIONS, COMMENTARY, DESCRIPTION, TAGS), each stored in its own column.
    The full raw LLM output is preserved in full_script for debugging.

    FIELDS:
        id          — Auto-incrementing primary key
        article_id  — FK to the source news article
        channel_id  — Which channel this script is intended for
        title       — Generated YouTube video title (max 100 chars for YT)
        hook        — Attention-grabbing opening (2-3 sentences)
        body        — Main script content (300-600 words of spoken dialogue)
        captions    — On-screen caption text lines (one per line, max 8)
        commentary  — Closing commentary with call-to-action
        full_script — Raw, unparsed LLM output (preserved for debugging)
        description — YouTube video description text
        tags        — Comma-separated YouTube tags
        status      — Workflow status: "draft" → "approved" → "used"
        created_at  — When this script was generated

    RELATIONSHIPS:
        article    — Parent NewsArticle
        video_jobs — VideoJob records created from this script
    """
    __tablename__ = "scripts"

    id          = Column(Integer, primary_key=True, autoincrement=True)
    article_id  = Column(Integer, ForeignKey("news_articles.id"), nullable=False)
    channel_id  = Column(String(100), nullable=False)
    title       = Column(String(512), nullable=True)
    hook        = Column(Text, nullable=True)
    body        = Column(Text, nullable=True)
    captions    = Column(Text, nullable=True)       # Newline-separated caption lines
    commentary  = Column(Text, nullable=True)
    full_script = Column(Text, nullable=True)
    description = Column(Text, nullable=True)
    tags        = Column(Text, nullable=True)       # Comma-separated tag strings
    status      = Column(String(50), default="draft")  # draft | approved | used
    created_at  = Column(DateTime, default=datetime.datetime.utcnow)

    article    = relationship("NewsArticle", back_populates="scripts")
    video_jobs = relationship("VideoJob", back_populates="script",
                              cascade="all, delete-orphan")


# =============================================================================
# 4. VIDEO JOB — Tracks the full video generation pipeline
# =============================================================================
class VideoJob(Base):
    """
    Tracks a single video through the generation pipeline.

    STATUS FLOW:
        queued → tts → avatar → postprocess → uploading → done
                                                        → error (at any step)

    Progress is a float from 0.0 to 1.0 representing overall pipeline progress.
    Each intermediate file path is recorded so we can resume or debug failures.

    FIELDS:
        id               — Auto-incrementing primary key
        script_id        — FK to the script being turned into a video
        channel_id       — Target channel for this video
        status           — Current pipeline step (see STATUS FLOW above)
        gpu_job_id       — Remote job ID on the Windows GPU server
        tts_audio_path   — Local path to downloaded TTS audio file
        avatar_video_path— Local path to downloaded avatar video
        final_video_path — Local path to the fully composed final video
        thumbnail_path   — Local path to the generated thumbnail
        error_message    — Error description if status == "error"
        progress         — Pipeline progress (0.0 to 1.0)
        created_at       — When this job was created
        updated_at       — Last status update timestamp

    RELATIONSHIPS:
        script      — Parent Script record
        upload_logs — Upload attempt records for this video
    """
    __tablename__ = "video_jobs"

    id                = Column(Integer, primary_key=True, autoincrement=True)
    script_id         = Column(Integer, ForeignKey("scripts.id"), nullable=False)
    channel_id        = Column(String(100), nullable=False)
    status            = Column(String(50), default="queued")
    gpu_job_id        = Column(String(255), nullable=True)
    tts_audio_path    = Column(String(1024), nullable=True)
    avatar_video_path = Column(String(1024), nullable=True)
    final_video_path  = Column(String(1024), nullable=True)
    thumbnail_path    = Column(String(1024), nullable=True)
    error_message     = Column(Text, nullable=True)
    progress          = Column(Float, default=0.0)
    created_at        = Column(DateTime, default=datetime.datetime.utcnow)
    updated_at        = Column(DateTime, default=datetime.datetime.utcnow,
                               onupdate=datetime.datetime.utcnow)

    script      = relationship("Script", back_populates="video_jobs")
    upload_logs = relationship("UploadLog", back_populates="video_job",
                               cascade="all, delete-orphan")


# =============================================================================
# 5. CHANNEL — YouTube channel configuration
# =============================================================================
class Channel(Base):
    """
    Configuration for a single YouTube channel in the system.

    Each channel has its own:
      • AI avatar image (face reference for Wav2Lip)
      • Voice ID + TTS engine selection
      • Video style preset (news_anchor, explainer, vlog, documentary)
      • Cron schedule for automated video production
      • Upload privacy setting

    FIELDS:
        id                — String primary key (e.g., "tech_news_daily")
        name              — Display name for the channel
        youtube_channel_id— Actual YouTube channel ID (UCxxxxxxx)
        avatar_image      — Path to the avatar reference image
        voice_id          — TTS voice identifier (e.g., "default_male")
        voice_engine      — TTS engine: "coqui" or "bark"
        video_style       — Video style preset
        background        — Path to background image/video
        schedule_cron     — Cron expression for automated runs (e.g., "0 10 * * *")
        upload_privacy    — YouTube privacy: "public", "unlisted", or "private"
        enabled           — Whether this channel is active
        created_at        — When this channel config was created
        updated_at        — Last config modification timestamp
    """
    __tablename__ = "channels"

    id                 = Column(String(100), primary_key=True)
    name               = Column(String(255), nullable=False)
    youtube_channel_id = Column(String(255), nullable=True)
    avatar_image       = Column(String(1024), nullable=True)
    voice_id           = Column(String(100), default="default_male")
    voice_engine       = Column(String(50), default="coqui")     # coqui | bark
    video_style        = Column(String(100), default="news_anchor")
    background         = Column(String(1024), nullable=True)
    schedule_cron      = Column(String(100), default="0 10 * * *")
    upload_privacy     = Column(String(20), default="public")
    enabled            = Column(Boolean, default=True)
    created_at         = Column(DateTime, default=datetime.datetime.utcnow)
    updated_at         = Column(DateTime, default=datetime.datetime.utcnow,
                                onupdate=datetime.datetime.utcnow)


# =============================================================================
# 6. UPLOAD LOG — YouTube upload result tracking
# =============================================================================
class UploadLog(Base):
    """
    Records each YouTube upload attempt and its result.

    STATUS VALUES:
        pending  — Upload not yet attempted
        uploaded — Successfully uploaded to YouTube
        failed   — Upload failed (see error_message)

    FIELDS:
        id               — Auto-incrementing primary key
        video_job_id     — FK to the VideoJob that was uploaded
        channel_id       — Which channel this was uploaded to
        youtube_video_id — YouTube's video ID after successful upload
        youtube_url      — Full YouTube watch URL
        status           — Upload status (pending | uploaded | failed)
        error_message    — Error details if upload failed
        uploaded_at      — Timestamp of successful upload
        created_at       — When this log record was created

    RELATIONSHIPS:
        video_job — Parent VideoJob record
    """
    __tablename__ = "upload_logs"

    id               = Column(Integer, primary_key=True, autoincrement=True)
    video_job_id     = Column(Integer, ForeignKey("video_jobs.id"), nullable=False)
    channel_id       = Column(String(100), nullable=False)
    youtube_video_id = Column(String(255), nullable=True)
    youtube_url      = Column(String(1024), nullable=True)
    status           = Column(String(50), default="pending")  # pending | uploaded | failed
    error_message    = Column(Text, nullable=True)
    uploaded_at      = Column(DateTime, nullable=True)
    created_at       = Column(DateTime, default=datetime.datetime.utcnow)

    video_job = relationship("VideoJob", back_populates="upload_logs")


# =============================================================================
# 7. SYSTEM LOG — Operational logging stored in DB
# =============================================================================
class SystemLog(Base):
    """
    System-wide log entries stored in the database for admin panel viewing.

    These logs supplement file-based loguru logs and provide a queryable,
    user-facing view of system activity in the web admin panel.

    FIELDS:
        id        — Auto-incrementing primary key
        level     — Log severity: DEBUG, INFO, WARNING, ERROR
        component — Which subsystem generated this log:
                     crawler | llm | gpu | postprocess | uploader | scheduler | pipeline
        message   — Human-readable log message
        details   — Optional JSON string with extra structured data
        created_at— Log timestamp
    """
    __tablename__ = "system_logs"

    id         = Column(Integer, primary_key=True, autoincrement=True)
    level      = Column(String(20), default="INFO")
    component  = Column(String(100), nullable=True)
    message    = Column(Text, nullable=False)
    details    = Column(Text, nullable=True)        # Optional JSON payload
    created_at = Column(DateTime, default=datetime.datetime.utcnow)
