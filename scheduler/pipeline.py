"""
=============================================================================
AUTOMATION PIPELINE — Full end-to-end news-to-YouTube video pipeline
=============================================================================

This is the heart of the system. It orchestrates the complete workflow:

  ┌──────────────┐    ┌──────────────┐    ┌──────────────┐
  │  1. CRAWL    │───▶│  2. SCRIPT   │───▶│  3. TTS      │
  │  News Sources│    │  Generate    │    │  (GPU Server) │
  └──────────────┘    └──────────────┘    └──────┬───────┘
                                                  │
  ┌──────────────┐    ┌──────────────┐    ┌──────▼───────┐
  │  6. UPLOAD   │◀───│  5. POST-    │◀───│  4. AVATAR   │
  │  to YouTube  │    │  PROCESS     │    │  (GPU Server) │
  └──────────────┘    └──────────────┘    └──────────────┘

STEP DETAILS:
  1. CRAWL:      Fetch all enabled RSS/web sources → deduplicate → store
  2. SCRIPT:     Pick unprocessed article → LLM generates YouTube script
  3. TTS:        Send script text to GPU server → wait for audio file
  4. AVATAR:     Send audio + face image to GPU → wait for lip-sync video
  5. POSTPROCESS: Composite avatar over background + add captions + audio
  6. UPLOAD:     Upload final video to YouTube with metadata + thumbnail

ERROR HANDLING:
  • Each step updates the VideoJob status in the database
  • Failures are recorded in video_job.error_message
  • The pipeline returns True on success, False on any failure
  • SystemLog entries are created for admin panel visibility

PIPELINE DATABASE STATUS FLOW:
  VideoJob: queued → tts → avatar → postprocess → uploading → done
                                                             → error
=============================================================================
"""

import os
import json
import datetime
from typing import Optional, Dict, Any
from sqlalchemy.orm import Session
from loguru import logger

from database.models import NewsArticle, Script, VideoJob, Channel, UploadLog, SystemLog
from crawler.manager import crawl_all_sources
from llm.generator import ScriptGenerator
from remote_client.client import GPUClient
from postprocess.compositor import VideoCompositor
from postprocess.thumbnail import ThumbnailGenerator
from uploader.youtube_uploader import YouTubeUploader


class AutomationPipeline:
    """
    End-to-end automation pipeline for a single channel.

    Initialized once per config and reused across multiple pipeline runs.
    Each run processes one article through the full pipeline.
    """

    def __init__(self, config: Dict[str, Any]):
        """
        Initialize all pipeline components from the master config.

        Components initialized:
          - ScriptGenerator: LLM client for script generation
          - GPUClient: HTTP client for GPU server communication
          - VideoCompositor: Video composition engine
          - ThumbnailGenerator: Thumbnail image generator
          - YouTubeUploader: YouTube Data API uploader

        Args:
            config: Master configuration dict (from config.yaml).
        """
        self.config = config

        # ── LLM Script Generator ─────────────────────────────────────
        llm_cfg = config.get("llm", {})
        self.script_gen = ScriptGenerator(
            api_url=llm_cfg.get("api_url", "http://localhost:11434/v1/chat/completions"),
            model=llm_cfg.get("model", "mistral"),
            temperature=llm_cfg.get("temperature", 0.7),
            max_tokens=llm_cfg.get("max_tokens", 2048),
        )

        # ── GPU Server Client ────────────────────────────────────────
        gpu_cfg = config.get("gpu_server", {})
        self.gpu_client = GPUClient(
            base_url=gpu_cfg.get("base_url", "http://localhost:8001"),
            api_key=gpu_cfg.get("api_key", ""),
            poll_interval=gpu_cfg.get("poll_interval_seconds", 10),
            timeout_minutes=gpu_cfg.get("timeout_minutes", 30),
        )

        # ── Video Post-Processing ────────────────────────────────────
        pp_cfg = config.get("postprocess", {})
        self.compositor = VideoCompositor(
            resolution=pp_cfg.get("resolution", "1920x1080"),
            fps=pp_cfg.get("fps", 30),
            caption_font=pp_cfg.get("caption_font", "Arial"),
            caption_font_size=pp_cfg.get("caption_font_size", 42),
        )
        self.thumbnail_gen = ThumbnailGenerator()

        # ── YouTube Uploader ─────────────────────────────────────────
        yt_cfg = config.get("youtube", {})
        self.uploader = YouTubeUploader(
            credentials_dir=yt_cfg.get("credentials_dir", "data/youtube_credentials"),
        )

    def run_for_channel(self, db: Session, channel_config: Dict[str, Any]) -> bool:
        """
        Execute the full 6-step pipeline for a single channel.

        Processes ONE article per run (the most recently crawled unprocessed
        article). If no unprocessed articles exist, returns True (no work).

        Args:
            db:             SQLAlchemy database session.
            channel_config: Channel configuration dict from config.yaml.

        Returns:
            True if pipeline completed successfully (or no work to do).
            False if any step failed.
        """
        channel_id = channel_config.get("id", "default")
        logger.info(f"=== Pipeline start for channel: {channel_id} ===")

        try:
            # ══════════════════════════════════════════════════════════
            # STEP 1: Crawl News Sources
            # ══════════════════════════════════════════════════════════
            _log(db, "INFO", "pipeline", f"[{channel_id}] Starting news crawl...")
            crawler_cfg = self.config.get("crawler", {})
            new_count = crawl_all_sources(
                db,
                max_age_days=crawler_cfg.get("max_article_age_days", 3),
                timeout=crawler_cfg.get("request_timeout", 15),
            )
            logger.info(f"Crawled {new_count} new articles")

            # ══════════════════════════════════════════════════════════
            # STEP 2: Pick Next Unprocessed Article
            # ══════════════════════════════════════════════════════════
            # Get the most recent unprocessed, non-duplicate article
            article = (
                db.query(NewsArticle)
                .filter(
                    NewsArticle.is_processed == False,
                    NewsArticle.is_duplicate == False,
                )
                .order_by(NewsArticle.crawled_at.desc())  # Newest first
                .first()
            )

            if not article:
                logger.info(f"[{channel_id}] No unprocessed articles. Skipping.")
                _log(db, "INFO", "pipeline", f"[{channel_id}] No unprocessed articles.")
                return True  # Not an error — just no work to do

            logger.info(f"[{channel_id}] Processing article: {article.title[:60]}")

            # ══════════════════════════════════════════════════════════
            # STEP 3: Generate Script with LLM
            # ══════════════════════════════════════════════════════════
            _log(db, "INFO", "pipeline",
                 f"[{channel_id}] Generating script for: {article.title[:60]}")
            script_data = self.script_gen.generate_script(
                title=article.title,
                summary=article.summary or "",
                full_text=article.full_text or article.summary or "",
                source=article.url,
            )

            # Check for LLM errors
            if script_data.get("error"):
                _log(db, "ERROR", "pipeline",
                     f"[{channel_id}] Script generation failed: {script_data['error']}")
                return False

            # Save the generated script to the database
            script = Script(
                article_id=article.id,
                channel_id=channel_id,
                hook=script_data.get("hook", ""),
                body=script_data.get("body", ""),
                captions=script_data.get("captions", ""),
                commentary=script_data.get("commentary", ""),
                full_script=script_data.get("full_script", ""),
                title=script_data.get("title", article.title),
                description=script_data.get("description", ""),
                tags=script_data.get("tags", ""),
                status="approved",  # Auto-approve in automated pipeline
            )
            db.add(script)
            db.commit()
            db.refresh(script)  # Get the auto-generated script.id

            # Mark the article as processed so it's not used again
            article.is_processed = True
            db.commit()

            # ══════════════════════════════════════════════════════════
            # STEP 4a: Submit TTS Job to GPU Server
            # ══════════════════════════════════════════════════════════
            # Create the video job tracking record
            video_job = VideoJob(
                script_id=script.id,
                channel_id=channel_id,
                status="tts",
            )
            db.add(video_job)
            db.commit()
            db.refresh(video_job)

            # Combine all script sections for TTS (hook + body + commentary)
            tts_text = f"{script.hook}\n\n{script.body}\n\n{script.commentary}"

            # Get voice settings from channel config
            voice_id = channel_config.get("voice_id", "default_male")
            voice_engine = channel_config.get("voice_engine", "coqui")

            _log(db, "INFO", "pipeline", f"[{channel_id}] Submitting TTS job...")
            tts_job_id = self.gpu_client.submit_tts(
                text=tts_text,
                voice_id=voice_id,
                engine=voice_engine,
            )

            if not tts_job_id:
                video_job.status = "error"
                video_job.error_message = "Failed to submit TTS job to GPU server"
                db.commit()
                return False

            # Poll until TTS job completes
            tts_result = self.gpu_client.poll_job_status(tts_job_id)
            if tts_result.get("status") != "done":
                video_job.status = "error"
                video_job.error_message = f"TTS failed: {tts_result.get('error', 'Unknown')}"
                db.commit()
                return False

            # Download the generated audio file
            audio_dir = f"data/output/{channel_id}"
            audio_path = self.gpu_client.download_result(tts_job_id, audio_dir)
            if not audio_path:
                video_job.status = "error"
                video_job.error_message = "Failed to download TTS audio from GPU server"
                db.commit()
                return False

            video_job.tts_audio_path = audio_path
            video_job.status = "avatar"
            video_job.progress = 0.3  # 30% done after TTS
            db.commit()

            # ══════════════════════════════════════════════════════════
            # STEP 4b: Submit Avatar Video Job to GPU Server
            # ══════════════════════════════════════════════════════════
            _log(db, "INFO", "pipeline",
                 f"[{channel_id}] Submitting avatar video job...")
            avatar_image = channel_config.get("avatar_image", "")
            background = channel_config.get("background", "")
            style = channel_config.get("video_style", "news_anchor")

            avatar_job_id = self.gpu_client.submit_avatar(
                # Use the server-side path from the TTS result
                audio_path_on_server=tts_result.get("output_path", ""),
                avatar_image=avatar_image,
                background=background,
                style=style,
            )

            if not avatar_job_id:
                video_job.status = "error"
                video_job.error_message = "Failed to submit avatar job to GPU server"
                db.commit()
                return False

            video_job.gpu_job_id = avatar_job_id

            # Poll until avatar job completes
            avatar_result = self.gpu_client.poll_job_status(avatar_job_id)
            if avatar_result.get("status") != "done":
                video_job.status = "error"
                video_job.error_message = (
                    f"Avatar generation failed: {avatar_result.get('error', 'Unknown')}"
                )
                db.commit()
                return False

            # Download the generated avatar video
            avatar_path = self.gpu_client.download_result(avatar_job_id, audio_dir)
            if not avatar_path:
                video_job.status = "error"
                video_job.error_message = "Failed to download avatar video from GPU server"
                db.commit()
                return False

            video_job.avatar_video_path = avatar_path
            video_job.status = "postprocess"
            video_job.progress = 0.6  # 60% done after avatar
            db.commit()

            # ══════════════════════════════════════════════════════════
            # STEP 5: Post-process → Final Video + Thumbnail
            # ══════════════════════════════════════════════════════════
            _log(db, "INFO", "pipeline", f"[{channel_id}] Post-processing video...")
            final_path = f"data/output/{channel_id}/final_{video_job.id}.mp4"
            captions_json = self._build_captions_json(script.captions)

            result_path = self.compositor.compose_video(
                avatar_video_path=avatar_path,
                audio_path=audio_path,
                background_path=channel_config.get("background"),
                captions=captions_json,
                output_path=final_path,
            )

            if not result_path:
                video_job.status = "error"
                video_job.error_message = "Post-processing (video composition) failed"
                db.commit()
                return False

            video_job.final_video_path = result_path

            # Generate thumbnail image
            thumb_path = f"data/output/{channel_id}/thumb_{video_job.id}.jpg"
            thumb = self.thumbnail_gen.generate(
                title=script.title or article.title,
                video_path=result_path,
                output_path=thumb_path,
            )
            video_job.thumbnail_path = thumb

            video_job.status = "uploading"
            video_job.progress = 0.8  # 80% done after post-processing
            db.commit()

            # ══════════════════════════════════════════════════════════
            # STEP 6: Upload to YouTube
            # ══════════════════════════════════════════════════════════
            _log(db, "INFO", "pipeline", f"[{channel_id}] Uploading to YouTube...")

            # Parse comma-separated tags into a list
            tags = [t.strip() for t in (script.tags or "").split(",") if t.strip()]
            privacy = channel_config.get("upload_privacy", "public")

            upload_result = self.uploader.upload_video(
                channel_id=channel_id,
                video_path=result_path,
                title=script.title or article.title,
                description=script.description or "",
                tags=tags,
                privacy=privacy,
                thumbnail_path=thumb,
            )

            # ── Record upload result ──────────────────────────────────
            upload_log = UploadLog(
                video_job_id=video_job.id,
                channel_id=channel_id,
            )

            if upload_result:
                # Upload succeeded
                upload_log.youtube_video_id = upload_result["youtube_id"]
                upload_log.youtube_url = upload_result["url"]
                upload_log.status = "uploaded"
                upload_log.uploaded_at = datetime.datetime.utcnow()
                video_job.status = "done"
                video_job.progress = 1.0
                _log(db, "INFO", "pipeline",
                     f"[{channel_id}] Video uploaded: {upload_result['url']}")
            else:
                # Upload failed
                upload_log.status = "failed"
                upload_log.error_message = "Upload returned no result"
                video_job.status = "error"
                video_job.error_message = "YouTube upload failed"

            db.add(upload_log)
            db.commit()

            logger.info(f"=== Pipeline complete for channel: {channel_id} ===")
            return video_job.status == "done"

        except Exception as e:
            logger.error(f"Pipeline error for {channel_id}: {e}")
            _log(db, "ERROR", "pipeline", f"[{channel_id}] Pipeline error: {e}")
            return False

    def _build_captions_json(self, captions_text: str) -> str:
        """
        Convert caption text lines to JSON for the video compositor.

        The LLM generates captions as newline-separated text lines:
            - Caption one
            - Caption two

        This method converts them to timed JSON entries:
            [{"text": "Caption one", "start": 0, "end": 7},
             {"text": "Caption two", "start": 8, "end": 15}]

        Each caption is allocated 8 seconds with a 1-second gap between them.

        Args:
            captions_text: Newline-separated caption text from the script.

        Returns:
            JSON string of timed caption objects.
        """
        if not captions_text:
            return "[]"

        # Strip leading "- " bullets and empty lines
        lines = [
            line.strip().lstrip("- ")
            for line in captions_text.strip().split("\n")
            if line.strip()
        ]

        captions = []
        for i, line in enumerate(lines):
            captions.append({
                "text": line,
                "start": i * 8,           # Each caption starts 8s apart
                "end": (i + 1) * 8 - 1,   # 7s display + 1s gap
            })
        return json.dumps(captions)


def _log(db: Session, level: str, component: str, message: str):
    """
    Create a system log entry in the database.

    Uses a separate commit with rollback safety to ensure logging
    never crashes the pipeline.

    Args:
        db:        SQLAlchemy database session.
        level:     Log severity: "DEBUG", "INFO", "WARNING", "ERROR".
        component: System component: "pipeline", "crawler", etc.
        message:   Human-readable log message.
    """
    try:
        log = SystemLog(level=level, component=component, message=message)
        db.add(log)
        db.commit()
    except Exception:
        db.rollback()
