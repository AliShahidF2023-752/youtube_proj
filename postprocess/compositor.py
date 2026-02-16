"""
=============================================================================
VIDEO COMPOSITOR — Combines avatar, background, captions, and audio
=============================================================================

Takes the separate components produced by the pipeline and combines them
into a final YouTube-ready video:

  avatar_video (from GPU server)
     ↓
  [background image/video]  ←  layered beneath avatar
     ↓
  [captions overlay]        ←  timed text overlays
     ↓
  [TTS audio]               ←  audio track
     ↓
  FINAL VIDEO (MP4, H.264 + AAC)

TWO RENDERING BACKENDS:
  1. MoviePy (preferred) — Python-based, supports captions, compositing
  2. FFmpeg (fallback)   — CLI-based, simpler but no caption support

COMPOSITION LAYOUT:
  ┌────────────────────────┐
  │     Background         │  ← Full frame (1920x1080)
  │                        │
  │   ┌────────────────┐   │
  │   │  Avatar Video   │   │  ← 60% height, centered bottom
  │   │  (lip-synced)   │   │
  │   └────────────────┘   │
  │                        │
  │  ═══ Caption Text ═══  │  ← Timed captions, bottom area
  └────────────────────────┘

CAPTION FORMAT:
  JSON array of objects: [{"text": "...", "start": 0, "end": 8}, ...]
  Or simple list of strings: ["Caption 1", "Caption 2", ...]
  Both formats are supported and auto-detected.

DEPENDENCIES:
  - moviepy (optional but recommended for full features)
  - ffmpeg (required as fallback; must be on system PATH)
=============================================================================
"""

import os
import json
import subprocess
from typing import Optional, List
from loguru import logger

try:
    from moviepy.editor import (
        VideoFileClip, AudioFileClip, ImageClip, CompositeVideoClip,
        TextClip, concatenate_videoclips, ColorClip
    )
    HAS_MOVIEPY = True
except ImportError:
    HAS_MOVIEPY = False
    logger.warning("moviepy not installed. Install with: pip install moviepy")


class VideoCompositor:
    """
    Compose final YouTube-ready video from pipeline components.

    Supports two rendering backends: MoviePy (preferred) and FFmpeg (fallback).
    """

    def __init__(
        self,
        resolution: str = "1920x1080",
        fps: int = 30,
        caption_font: str = "Arial",
        caption_font_size: int = 42,
    ):
        """
        Initialize the compositor with output settings.

        Args:
            resolution:       Output resolution as "WIDTHxHEIGHT" (default 1080p).
            fps:              Frames per second (default 30).
            caption_font:     Font name for caption overlays.
            caption_font_size: Font size in pixels for captions.
        """
        # Parse "WIDTHxHEIGHT" string into integers
        self.width, self.height = map(int, resolution.split("x"))
        self.fps = fps
        self.caption_font = caption_font
        self.caption_font_size = caption_font_size
        logger.info(f"VideoCompositor: {self.width}x{self.height} @ {self.fps}fps")

    def compose_video(
        self,
        avatar_video_path: str,
        audio_path: str,
        background_path: Optional[str] = None,
        captions: Optional[str] = None,
        output_path: str = "output/final_video.mp4",
    ) -> Optional[str]:
        """
        Compose the final video by layering avatar over background with captions.

        Automatically selects the best available rendering backend:
          - MoviePy: Full compositing with captions
          - FFmpeg:  Basic compositing without captions (fallback)

        Args:
            avatar_video_path: Path to the avatar lip-sync video (.mp4).
            audio_path:        Path to the TTS audio file (.wav/.mp3).
            background_path:   Path to background image/video (optional).
            captions:          JSON string of caption entries (optional).
            output_path:       Where to save the final composed video.

        Returns:
            Path to the final video file, or None on failure.
        """
        # Ensure output directory exists
        output_dir = os.path.dirname(output_path)
        if output_dir:
            os.makedirs(output_dir, exist_ok=True)

        # Select rendering backend
        if HAS_MOVIEPY:
            return self._compose_with_moviepy(
                avatar_video_path, audio_path, background_path, captions, output_path
            )
        else:
            return self._compose_with_ffmpeg(
                avatar_video_path, audio_path, background_path, output_path
            )

    def _compose_with_moviepy(
        self,
        avatar_path: str,
        audio_path: str,
        bg_path: Optional[str],
        captions: Optional[str],
        output_path: str,
    ) -> Optional[str]:
        """
        Compose video using MoviePy (preferred method).

        Creates a multi-layer composition:
          Layer 0: Background (image or video, scaled to output resolution)
          Layer 1: Avatar video (scaled to 60% height, positioned center-bottom)
          Layer 2+: Caption text clips (timed, with fade transitions)

        Audio is set from the TTS file, and final duration is the shorter
        of the avatar video and audio durations.
        """
        try:
            # ── Load avatar video ─────────────────────────────────────
            avatar = VideoFileClip(avatar_path)
            duration = avatar.duration

            # ── Load or create background ─────────────────────────────
            if bg_path and os.path.exists(bg_path):
                if bg_path.lower().endswith(('.mp4', '.avi', '.mov')):
                    # Video background — loop to match avatar duration
                    bg = VideoFileClip(bg_path).resize((self.width, self.height))
                    bg = bg.loop(duration=duration)
                else:
                    # Image background — extend to match duration
                    bg = ImageClip(bg_path).resize((self.width, self.height))
                    bg = bg.set_duration(duration)
            else:
                # Default: dark solid color background
                bg = ColorClip(size=(self.width, self.height), color=(20, 20, 30))
                bg = bg.set_duration(duration)

            # ── Position avatar (center-bottom, 60% of frame height) ──
            avatar_height = int(self.height * 0.6)
            avatar = avatar.resize(height=avatar_height)
            avatar = avatar.set_position(("center", "bottom"))

            # Build layer stack
            layers = [bg, avatar]

            # ── Add caption overlays ──────────────────────────────────
            if captions:
                caption_clips = self._create_caption_clips(captions, duration)
                layers.extend(caption_clips)

            # ── Composite all layers ──────────────────────────────────
            final = CompositeVideoClip(layers, size=(self.width, self.height))

            # ── Set audio from TTS ────────────────────────────────────
            audio = AudioFileClip(audio_path)
            final = final.set_audio(audio)
            # Duration = shorter of avatar video and audio
            final = final.set_duration(min(duration, audio.duration))

            # ── Export final video ────────────────────────────────────
            final.write_videofile(
                output_path,
                fps=self.fps,
                codec="libx264",        # H.264 video codec
                audio_codec="aac",      # AAC audio codec (YouTube standard)
                preset="medium",        # Encoding speed/quality tradeoff
                threads=4,              # Parallel encoding threads
            )

            # ── Cleanup: close all clips to free file handles ─────────
            avatar.close()
            audio.close()
            final.close()

            logger.info(f"Video composed: {output_path}")
            return output_path

        except Exception as e:
            logger.error(f"MoviePy composition failed: {e}")
            return None

    def _compose_with_ffmpeg(
        self,
        avatar_path: str,
        audio_path: str,
        bg_path: Optional[str],
        output_path: str,
    ) -> Optional[str]:
        """
        Fallback: compose video using raw FFmpeg commands.

        Simpler than MoviePy — no caption support, but works without
        Python video processing libraries.

        Uses FFmpeg's filter_complex for:
          - Background scaling to output resolution
          - Avatar scaling to 60% of frame height
          - Center-bottom overlay positioning
        """
        try:
            if bg_path and os.path.exists(bg_path):
                # Overlay avatar on background with filter_complex
                cmd = [
                    "ffmpeg", "-y",
                    "-i", bg_path,        # Input 0: background
                    "-i", avatar_path,    # Input 1: avatar
                    "-i", audio_path,     # Input 2: audio
                    "-filter_complex",
                    f"[0:v]scale={self.width}:{self.height}[bg];"    # Scale background
                    f"[1:v]scale=-1:{int(self.height*0.6)}[av];"    # Scale avatar (keep aspect)
                    f"[bg][av]overlay=(W-w)/2:H-h[out]",            # Center-bottom overlay
                    "-map", "[out]",      # Use composited video
                    "-map", "2:a",        # Use audio from input 2
                    "-c:v", "libx264", "-c:a", "aac",
                    "-preset", "medium",
                    "-r", str(self.fps),
                    "-shortest",          # End when shortest input ends
                    output_path,
                ]
            else:
                # No background — just combine avatar with audio
                cmd = [
                    "ffmpeg", "-y",
                    "-i", avatar_path,    # Input 0: avatar
                    "-i", audio_path,     # Input 1: audio
                    "-c:v", "libx264", "-c:a", "aac",
                    "-preset", "medium",
                    "-r", str(self.fps),
                    "-shortest",
                    output_path,
                ]

            result = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
            if result.returncode != 0:
                logger.error(f"FFmpeg error: {result.stderr[:500]}")
                return None

            logger.info(f"Video composed (FFmpeg): {output_path}")
            return output_path

        except subprocess.TimeoutExpired:
            logger.error("FFmpeg composition timed out after 600 seconds")
            return None
        except Exception as e:
            logger.error(f"FFmpeg composition failed: {e}")
            return None

    def _create_caption_clips(self, captions_json: str, duration: float) -> list:
        """
        Create timed TextClip captions from JSON data.

        Supports two input formats:
          1. List of dicts: [{"text": "...", "start": 0, "end": 8}, ...]
          2. List of strings: ["Caption 1", "Caption 2", ...]
             (auto-distributed evenly across the video duration)

        Each caption is positioned near the bottom of the frame with
        fade-in/fade-out transitions.

        Args:
            captions_json: JSON string containing caption data.
            duration:      Total video duration in seconds.

        Returns:
            List of MoviePy TextClip objects.
        """
        clips = []
        try:
            # Parse JSON — handle both string and pre-parsed list
            captions = json.loads(captions_json) if isinstance(captions_json, str) else captions_json

            if isinstance(captions, list):
                for i, cap in enumerate(captions):
                    if isinstance(cap, dict):
                        # Dict format: explicit timing
                        text = cap.get("text", "")
                        start = cap.get("start", i * 5)
                        end = cap.get("end", start + 4)
                    else:
                        # String format: auto-distribute across duration
                        text = str(cap)
                        segment = duration / max(len(captions), 1)
                        start = i * segment
                        end = start + min(4, segment)

                    # Skip empty captions
                    if not text.strip():
                        continue

                    # Create styled text clip
                    txt_clip = TextClip(
                        text,
                        fontsize=self.caption_font_size,
                        color="white",
                        font=self.caption_font,
                        stroke_color="black",       # Black outline for readability
                        stroke_width=2,
                        method="caption",            # Auto word-wrap
                        size=(self.width - 100, None),  # Horizontal padding
                    )
                    # Position near bottom of frame
                    txt_clip = txt_clip.set_position(("center", self.height - 150))
                    # Set timing with crossfade transitions
                    txt_clip = txt_clip.set_start(start).set_end(end)
                    txt_clip = txt_clip.crossfadein(0.3).crossfadeout(0.3)
                    clips.append(txt_clip)

        except (json.JSONDecodeError, TypeError) as e:
            logger.warning(f"Failed to parse captions: {e}")

        return clips
