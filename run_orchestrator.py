"""
=============================================================================
AI YOUTUBE AUTOMATION SYSTEM — Main Entry Point (Ubuntu Orchestrator)
=============================================================================

This is the startup script for the Ubuntu orchestrator. It:
  1. Configures logging (file + console)
  2. Loads config.yaml settings
  3. Initializes the SQLite database
  4. Syncs channel configurations from YAML → database
  5. Starts the pipeline scheduler in a background thread
  6. Launches the admin panel web server (blocking)

STARTUP ORDER:
  ┌──────────────────────────────────────────────────────┐
  │ 1. Configure logging → data/logs/automation.log     │
  │ 2. Load config.yaml → settings dict                 │
  │ 3. Init database → create tables if needed          │
  │ 4. Sync channels → YAML config → Channel table      │
  │ 5. Start scheduler → background thread (cron jobs)  │
  │ 6. Start admin panel → uvicorn (blocking)           │
  └──────────────────────────────────────────────────────┘

USAGE:
  python run_orchestrator.py

  Then open http://localhost:8000 in your browser for the admin panel.
  The scheduler runs silently in the background at configured cron times.

CONFIGURATION:
  See config.example.yaml for all available settings.
  Copy it to config.yaml and customize before first run.
=============================================================================
"""

import os
import sys
import threading
import yaml
from loguru import logger

# ─── Logging Setup ───────────────────────────────────────────────────────────
# Logs go to both console (default) and a rotating file
os.makedirs("data/logs", exist_ok=True)
logger.add(
    "data/logs/automation.log",
    rotation="10 MB",         # Rotate at 10 MB
    retention="7 days",       # Keep logs for 7 days
    level="INFO",
    format="{time:YYYY-MM-DD HH:mm:ss} | {level} | {module}:{function} | {message}",
)


def load_config(path: str = "config.yaml") -> dict:
    """
    Load the master configuration from a YAML file.

    If the file doesn't exist, returns an empty dict and logs a warning.
    The system will use defaults throughout in this case.

    Args:
        path: Path to the YAML configuration file.

    Returns:
        Configuration dict, or empty dict on error.
    """
    if not os.path.exists(path):
        logger.warning(
            f"Config file not found: {path}. "
            "Copy config.example.yaml to config.yaml"
        )
        return {}
    with open(path, "r") as f:
        return yaml.safe_load(f) or {}


def main():
    """
    Start the complete orchestrator system.

    This function blocks after starting the admin panel web server.
    The scheduler runs in a daemon thread and stops when the main
    process exits.
    """
    logger.info("=" * 60)
    logger.info("AI YouTube Automation System — Starting")
    logger.info("=" * 60)

    # ── Step 1: Load Configuration ────────────────────────────────────
    config = load_config()
    if not config:
        logger.warning(
            "Using default configuration. "
            "Copy config.example.yaml → config.yaml for customization."
        )

    # ── Step 2: Initialize Database ───────────────────────────────────
    from database.connection import init_db
    db_url = config.get("database", {}).get("url", "sqlite:///data/automation.db")
    init_db(db_url)
    logger.info("Database initialized.")

    # ── Step 3: Sync YAML Channel Configs to Database ─────────────────
    # This ensures channels defined in config.yaml appear in the DB
    # for the admin panel and scheduler to use
    _sync_channels(config)

    # ── Step 4: Start Pipeline Scheduler (background thread) ──────────
    # The scheduler runs cron jobs for each channel in a daemon thread
    # daemon=True means it stops automatically when main() exits
    scheduler_thread = threading.Thread(
        target=_start_scheduler, args=(config,), daemon=True
    )
    scheduler_thread.start()

    # ── Step 5: Start Admin Panel Web Server (blocks) ─────────────────
    web_cfg = config.get("web_app", {})
    host = web_cfg.get("host", "0.0.0.0")
    port = web_cfg.get("port", 8000)

    logger.info(f"Admin panel starting on http://{host}:{port}")
    logger.info(f"Open http://localhost:{port} in your browser")

    import uvicorn
    from web_app.app import app
    # This blocks — the scheduler runs in its background thread
    uvicorn.run(app, host=host, port=port, log_level="info")


def _start_scheduler(config: dict):
    """
    Initialize and start the pipeline scheduler.

    This runs in a background daemon thread. If the scheduler
    fails to start (e.g., missing config), it logs the error
    but doesn't crash the main process.

    Args:
        config: Master configuration dict.
    """
    try:
        from scheduler.scheduler import PipelineScheduler
        scheduler = PipelineScheduler(config)
        scheduler.start()
        logger.info("Pipeline scheduler started.")
    except Exception as e:
        logger.error(f"Failed to start scheduler: {e}")


def _sync_channels(config: dict):
    """
    Sync channel configurations from config.yaml to the database.

    For each channel defined in the YAML config, this function
    checks if a matching Channel row exists in the database.
    If not, it creates one. Existing channels are NOT updated
    (to preserve admin panel edits).

    This ensures the admin panel always shows all configured channels,
    even on the first run before any data exists in the database.

    Args:
        config: Master configuration dict containing 'channels' list.
    """
    channels = config.get("channels", [])
    if not channels:
        return

    from database.connection import get_session_factory
    from database.models import Channel

    SessionLocal = get_session_factory()
    db = SessionLocal()

    try:
        for ch in channels:
            channel_id = ch.get("id")
            if not channel_id:
                continue

            # Only create if doesn't already exist (don't overwrite admin edits)
            existing = db.query(Channel).filter(Channel.id == channel_id).first()
            if not existing:
                channel = Channel(
                    id=channel_id,
                    name=ch.get("name", ""),
                    youtube_channel_id=ch.get("youtube_channel_id"),
                    avatar_image=ch.get("avatar_image"),
                    voice_id=ch.get("voice_id", "default_male"),
                    voice_engine=ch.get("voice_engine", "coqui"),
                    video_style=ch.get("video_style", "news_anchor"),
                    background=ch.get("background"),
                    schedule_cron=ch.get("schedule", {}).get("cron", "0 10 * * *"),
                    upload_privacy=ch.get("upload_privacy", "public"),
                )
                db.add(channel)
                logger.info(f"Synced channel config: {channel_id}")

        db.commit()
    except Exception as e:
        logger.error(f"Failed to sync channels: {e}")
        db.rollback()
    finally:
        # Always close the session to prevent connection leaks
        db.close()


if __name__ == "__main__":
    main()
