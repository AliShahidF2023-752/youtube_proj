"""
=============================================================================
AVATAR ENGINE — Lip-sync avatar video generation (Wav2Lip + GFPGAN)
=============================================================================

Generates a lip-synced talking-head video from:
  1. A face/avatar image (front-facing photo)
  2. An audio file (TTS output)

PROCESSING PIPELINE:
  ┌────────────────┐    ┌────────────────┐    ┌────────────────┐
  │ 1. WAV2LIP     │───▶│ 2. GFPGAN      │───▶│ 3. COMPOSITE   │
  │ Lip Sync       │    │ Face Enhance   │    │ + Background   │
  │ (audio→face)   │    │ (optional)     │    │ (optional)     │
  └────────────────┘    └────────────────┘    └────────────────┘

STEP DETAILS:
  1. Wav2Lip: Takes face image + audio → generates lip-synced video
     - Uses Wav2Lip GAN model for better quality
     - Processes at 25fps (Wav2Lip default)

  2. GFPGAN: Face restoration and enhancement
     - Fixes artifacts from Wav2Lip (blurry faces, ghosting)
     - Uses v1.4 model by default
     - Can be disabled for speed

  3. Composition: Add background and micro-movements
     - Overlay enhanced avatar on background
     - Add subtle motion (breath, blink) if configured
     - Output 30fps MP4 with H.264 + AAC

DEPENDENCIES:
  - Wav2Lip (git clone https://github.com/Rudrabha/Wav2Lip)
  - GFPGAN (pip install gfpgan)
  - FFmpeg (must be on system PATH)
  - OpenCV (pip install opencv-python)
  - PyTorch with CUDA

MODEL PATHS (configurable):
  - Wav2Lip:  models/wav2lip_gan.pth
  - GFPGAN:   models/GFPGANv1.4.pth

NOTE: This runs on the WINDOWS GPU SERVER, not the Ubuntu orchestrator.
=============================================================================
"""

import os
import subprocess
import shutil
import uuid
from typing import Optional
from loguru import logger

try:
    import cv2
    HAS_CV2 = True
except ImportError:
    HAS_CV2 = False

try:
    import torch
    HAS_TORCH = True
except ImportError:
    HAS_TORCH = False


class AvatarEngine:
    """
    Generate lip-synced avatar videos using Wav2Lip + GFPGAN.

    This engine is used on the Windows GPU server only.
    """

    def __init__(
        self,
        wav2lip_dir: str = "tools/Wav2Lip",
        wav2lip_model: str = "models/wav2lip_gan.pth",
        gfpgan_model: str = "models/GFPGANv1.4.pth",
        output_dir: str = "outputs/avatar",
        enable_enhancement: bool = True,
    ):
        """
        Initialize the avatar engine with model paths.

        Args:
            wav2lip_dir:        Directory containing the Wav2Lip repository.
            wav2lip_model:      Path to the Wav2Lip model weights.
            gfpgan_model:       Path to the GFPGAN model weights.
            output_dir:         Directory for output videos.
            enable_enhancement: Whether to run GFPGAN face enhancement.
        """
        self.wav2lip_dir = wav2lip_dir
        self.wav2lip_model = wav2lip_model
        self.gfpgan_model = gfpgan_model
        self.output_dir = output_dir
        self.enable_enhancement = enable_enhancement

        os.makedirs(output_dir, exist_ok=True)

        # Validate model files exist
        if not os.path.exists(wav2lip_model):
            logger.warning(f"Wav2Lip model not found: {wav2lip_model}")
        if enable_enhancement and not os.path.exists(gfpgan_model):
            logger.warning(f"GFPGAN model not found: {gfpgan_model}")

    def generate(
        self,
        audio_path: str,
        avatar_image: str,
        background: str = "",
        style: str = "news_anchor",
        job_id: str = "",
        progress_callback=None,
    ) -> Optional[str]:
        """
        Generate a lip-synced avatar video.

        Full pipeline: Wav2Lip → GFPGAN → Background compositing.

        Args:
            audio_path:        Path to TTS audio file (.wav).
            avatar_image:      Path to front-facing face image.
            background:        Path to background image/video (optional).
            style:             Video style preset (for future use).
            job_id:            Job ID for file naming and progress updates.
            progress_callback: Optional callable(progress: float) for updates.

        Returns:
            Path to the final avatar video (.mp4), or None on failure.
        """
        job_id = job_id or str(uuid.uuid4())
        work_dir = os.path.join(self.output_dir, f"job_{job_id}")
        os.makedirs(work_dir, exist_ok=True)

        try:
            # ══════════════════════════════════════════════════════════
            # STEP 1: Wav2Lip Lip-Sync
            # ══════════════════════════════════════════════════════════
            if progress_callback:
                progress_callback(0.1)  # 10%

            raw_video = self._run_wav2lip(audio_path, avatar_image, work_dir)
            if not raw_video:
                return None

            if progress_callback:
                progress_callback(0.5)  # 50%

            # ══════════════════════════════════════════════════════════
            # STEP 2: GFPGAN Face Enhancement (optional)
            # ══════════════════════════════════════════════════════════
            if self.enable_enhancement:
                enhanced = self._enhance_faces(raw_video, work_dir)
                if enhanced:
                    raw_video = enhanced  # Use enhanced version

            if progress_callback:
                progress_callback(0.75)  # 75%

            # ══════════════════════════════════════════════════════════
            # STEP 3: Background Compositing (optional)
            # ══════════════════════════════════════════════════════════
            final_path = os.path.join(self.output_dir, f"avatar_{job_id}.mp4")

            if background and os.path.exists(background):
                composed = self._composite_background(
                    raw_video, background, final_path
                )
                if composed:
                    final_path = composed
                else:
                    # Composition failed — use raw video
                    shutil.copy2(raw_video, final_path)
            else:
                # No background — just copy the raw/enhanced video
                shutil.copy2(raw_video, final_path)

            if progress_callback:
                progress_callback(1.0)  # 100%

            # Clean up temporary work directory
            try:
                shutil.rmtree(work_dir)
            except Exception:
                pass

            logger.info(f"Avatar generated: {final_path}")
            return final_path

        except Exception as e:
            logger.error(f"Avatar generation failed: {e}")
            return None

    def _run_wav2lip(
        self, audio_path: str, face_path: str, work_dir: str
    ) -> Optional[str]:
        """
        Run Wav2Lip inference to generate lip-synced video.

        Calls Wav2Lip's inference.py as a subprocess. The output is
        a video with lip-synced face but possibly with artifacts.

        Wav2Lip command:
          python inference.py
            --checkpoint_path <wav2lip_model>
            --face <face_image>
            --audio <audio_file>
            --outfile <output.mp4>
            --resize_factor 1     (no resize for quality)
            --nosmooth            (disable temporal smoothing)

        Args:
            audio_path: Path to TTS audio (.wav/.mp3).
            face_path:  Path to face image (.jpg/.png).
            work_dir:   Temporary work directory.

        Returns:
            Path to the generated lip-sync video, or None on failure.
        """
        output_path = os.path.join(work_dir, "wav2lip_output.mp4")

        # If face image doesn't exist, generate a placeholder
        if not os.path.exists(face_path):
            logger.warning(f"Face image not found: {face_path}. Generating placeholder.")
            face_path = self._create_placeholder_face(work_dir)

        cmd = [
            "python",
            os.path.join(self.wav2lip_dir, "inference.py"),
            "--checkpoint_path", self.wav2lip_model,
            "--face", face_path,
            "--audio", audio_path,
            "--outfile", output_path,
            "--resize_factor", "1",
            "--nosmooth",
        ]

        try:
            result = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=600,  # 10-minute timeout
                cwd=self.wav2lip_dir,  # Run from Wav2Lip directory
            )

            if result.returncode != 0:
                logger.error(f"Wav2Lip failed:\n{result.stderr[:500]}")
                return None

            if os.path.exists(output_path):
                return output_path
            else:
                logger.error("Wav2Lip produced no output file.")
                return None

        except subprocess.TimeoutExpired:
            logger.error("Wav2Lip timed out after 600 seconds")
            return None
        except Exception as e:
            logger.error(f"Wav2Lip error: {e}")
            return None

    def _enhance_faces(self, video_path: str, work_dir: str) -> Optional[str]:
        """
        Enhance faces in video using GFPGAN.

        GFPGAN is a face restoration model that fixes artifacts
        from Wav2Lip (blurry faces, color inconsistencies, ghosting).

        Process:
          1. Extract frames from video using FFmpeg
          2. Run GFPGAN on each frame with a face
          3. Reassemble frames into a video using FFmpeg

        Args:
            video_path: Path to the Wav2Lip output video.
            work_dir:   Temporary work directory.

        Returns:
            Path to the enhanced video, or None on failure.
        """
        try:
            # Create directories for frame extraction
            frames_dir = os.path.join(work_dir, "frames")
            enhanced_dir = os.path.join(work_dir, "enhanced_frames")
            os.makedirs(frames_dir, exist_ok=True)
            os.makedirs(enhanced_dir, exist_ok=True)

            # ── Extract frames from video ─────────────────────────────
            extract_cmd = [
                "ffmpeg", "-y",
                "-i", video_path,
                "-q:v", "1",  # Highest JPEG quality
                os.path.join(frames_dir, "frame_%06d.png"),
            ]
            subprocess.run(extract_cmd, capture_output=True, timeout=120)

            # ── Run GFPGAN on extracted frames ────────────────────────
            gfpgan_cmd = [
                "python",
                "-m", "gfpgan.inference_gfpgan",
                "-i", frames_dir,
                "-o", enhanced_dir,
                "-v", "1.4",            # GFPGAN version
                "-s", "2",              # Upscale factor
                "--model_path", self.gfpgan_model,
                "--bg_upsampler", "none",  # Don't enhance background
            ]
            result = subprocess.run(gfpgan_cmd, capture_output=True, text=True, timeout=600)

            if result.returncode != 0:
                logger.warning(f"GFPGAN enhancement failed: {result.stderr[:200]}")
                return None

            # Check if GFPGAN produced enhanced frames
            restored_dir = os.path.join(enhanced_dir, "restored_imgs")
            if not os.path.exists(restored_dir) or not os.listdir(restored_dir):
                logger.warning("GFPGAN produced no enhanced frames")
                return None

            # ── Reassemble enhanced frames into video ─────────────────
            enhanced_video = os.path.join(work_dir, "enhanced.mp4")
            assemble_cmd = [
                "ffmpeg", "-y",
                "-framerate", "25",     # Wav2Lip outputs at 25fps
                "-i", os.path.join(restored_dir, "frame_%06d.png"),
                "-i", video_path,       # Re-use original audio
                "-map", "0:v",          # Enhanced video stream
                "-map", "1:a",          # Original audio stream
                "-c:v", "libx264",
                "-pix_fmt", "yuv420p",  # Maximum compatibility
                "-preset", "medium",
                enhanced_video,
            ]
            assemble_result = subprocess.run(
                assemble_cmd, capture_output=True, timeout=120
            )

            if assemble_result.returncode == 0 and os.path.exists(enhanced_video):
                return enhanced_video
            else:
                logger.warning("Failed to reassemble enhanced frames")
                return None

        except subprocess.TimeoutExpired:
            logger.warning("Face enhancement timed out")
            return None
        except Exception as e:
            logger.warning(f"Face enhancement error: {e}")
            return None

    def _composite_background(
        self, video_path: str, background_path: str, output_path: str
    ) -> Optional[str]:
        """
        Overlay the avatar video on a background using FFmpeg.

        Uses FFmpeg's filter_complex to:
          1. Scale background to 1920x1080
          2. Scale avatar to 60% of frame height (preserve aspect ratio)
          3. Position avatar at center-bottom

        Args:
            video_path:      Path to the avatar video.
            background_path: Path to background image or video.
            output_path:     Path for the composited output.

        Returns:
            Path to the composited video, or None on failure.
        """
        try:
            cmd = [
                "ffmpeg", "-y",
                "-i", background_path,    # Input 0: background
                "-i", video_path,         # Input 1: avatar
                "-filter_complex",
                "[0:v]scale=1920:1080[bg];"
                "[1:v]scale=-1:648[av];"      # 60% of 1080 = 648
                "[bg][av]overlay=(W-w)/2:H-h[out]",
                "-map", "[out]",
                "-map", "1:a",                # Use avatar's audio
                "-c:v", "libx264",
                "-c:a", "aac",
                "-preset", "medium",
                "-shortest",
                output_path,
            ]
            result = subprocess.run(cmd, capture_output=True, timeout=300)

            if result.returncode == 0 and os.path.exists(output_path):
                return output_path
            return None

        except Exception as e:
            logger.warning(f"Background compositing failed: {e}")
            return None

    def _create_placeholder_face(self, work_dir: str) -> str:
        """
        Generate a placeholder face image when no avatar image is available.

        Creates a simple 512x512 gray image with centered text.
        This allows the pipeline to continue even without a real avatar.

        Args:
            work_dir: Directory to save the placeholder image.

        Returns:
            Path to the generated placeholder image.
        """
        placeholder_path = os.path.join(work_dir, "placeholder_face.jpg")

        if HAS_CV2:
            import numpy as np
            # Create a gray 512x512 image
            img = np.ones((512, 512, 3), dtype=np.uint8) * 128
            # Add centered text
            cv2.putText(
                img, "Avatar", (140, 260),
                cv2.FONT_HERSHEY_SIMPLEX, 2, (255, 255, 255), 3,
            )
            cv2.imwrite(placeholder_path, img)
        else:
            # Ultra-minimal fallback: create a 1x1 pixel BMP
            # (Wav2Lip will likely fail, but pipeline won't crash)
            with open(placeholder_path, "wb") as f:
                f.write(b"\xff\xd8\xff\xe0" + b"\x00" * 100)

        logger.warning(f"Created placeholder face: {placeholder_path}")
        return placeholder_path
