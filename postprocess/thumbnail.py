"""
=============================================================================
THUMBNAIL GENERATOR — Creates YouTube-optimized thumbnail images
=============================================================================

Generates 1280×720 thumbnails (YouTube's recommended resolution) from:
  1. A frame extracted from the final video, OR
  2. A provided background image, OR
  3. An auto-generated dark gradient background

TEXT OVERLAY:
  • Title text is word-wrapped to fit within the frame
  • Shadow text drawn offset by (+2, +2) for depth effect
  • White text with dark overlay for readability on any background

DEPENDENCIES:
  - Pillow (PIL) — Required for image generation
  - MoviePy — Optional, used for extracting video frames

DESIGN CHOICES:
  • 1280x720 is YouTube's recommended thumbnail resolution
  • Dark semi-transparent overlay (alpha=120) ensures text readability
  • Font falls back gracefully: custom → system Arial → PIL default
=============================================================================
"""

import os
from typing import Optional
from loguru import logger

try:
    from PIL import Image, ImageDraw, ImageFont
    HAS_PIL = True
except ImportError:
    HAS_PIL = False

try:
    from moviepy.editor import VideoFileClip
    HAS_MOVIEPY = True
except ImportError:
    HAS_MOVIEPY = False


class ThumbnailGenerator:
    """
    Generate eye-catching YouTube thumbnails with text overlay.

    The generator supports multiple background sources and applies
    consistent styling (dark overlay, white text, drop shadow).
    """

    def __init__(
        self,
        width: int = 1280,
        height: int = 720,
        font_path: str = "assets/fonts/Montserrat-Bold.ttf",
        font_size: int = 64,
    ):
        """
        Initialize thumbnail generator settings.

        Args:
            width:     Thumbnail width in pixels (default 1280).
            height:    Thumbnail height in pixels (default 720).
            font_path: Path to a TrueType font file for title text.
            font_size: Font size in pixels for title text.
        """
        self.width = width
        self.height = height
        self.font_path = font_path
        self.font_size = font_size

    def generate(
        self,
        title: str,
        video_path: Optional[str] = None,
        background_path: Optional[str] = None,
        output_path: str = "output/thumbnail.jpg",
        frame_time: float = 2.0,
    ) -> Optional[str]:
        """
        Generate a YouTube thumbnail image.

        Background priority:
          1. Extract frame from video_path at frame_time
          2. Use provided background_path image
          3. Auto-generate dark gradient

        Then applies:
          - Dark semi-transparent overlay for text readability
          - Word-wrapped title text centered vertically
          - Drop shadow effect on text

        Args:
            title:           Video title for text overlay.
            video_path:      Video to extract a frame from (optional).
            background_path: Background image path (optional).
            output_path:     Where to save the thumbnail (.jpg).
            frame_time:      Seconds into video to extract frame (default 2.0).

        Returns:
            Path to generated thumbnail JPEG, or None on failure.
        """
        if not HAS_PIL:
            logger.error("Pillow not installed. Cannot generate thumbnails.")
            return None

        # Ensure output directory exists
        output_dir = os.path.dirname(output_path)
        if output_dir:
            os.makedirs(output_dir, exist_ok=True)

        try:
            # ── Get base image ────────────────────────────────────────
            if video_path and os.path.exists(video_path) and HAS_MOVIEPY:
                # Option 1: Extract frame from video
                img = self._extract_frame(video_path, frame_time)
            elif background_path and os.path.exists(background_path):
                # Option 2: Use provided background image
                img = Image.open(background_path)
            else:
                # Option 3: Generate gradient background
                img = self._create_gradient()

            # Scale to thumbnail dimensions
            img = img.resize((self.width, self.height), Image.LANCZOS)

            # ── Add dark overlay for text readability ─────────────────
            # Semi-transparent black overlay (alpha=120 out of 255)
            overlay = Image.new("RGBA", (self.width, self.height), (0, 0, 0, 120))
            img = img.convert("RGBA")
            img = Image.alpha_composite(img, overlay)

            # ── Add title text with drop shadow ───────────────────────
            draw = ImageDraw.Draw(img)
            font = self._get_font()

            # Word-wrap the title to fit within frame (50px padding each side)
            wrapped = self._wrap_text(title, font, self.width - 100)

            # Calculate vertical centering
            bbox = draw.multiline_textbbox((0, 0), wrapped, font=font)
            text_height = bbox[3] - bbox[1]
            y = (self.height - text_height) // 2

            # Draw drop shadow (offset +2px right, +2px down)
            draw.multiline_text(
                (52, y + 2), wrapped, font=font,
                fill=(0, 0, 0, 200), align="center"
            )
            # Draw main text (white)
            draw.multiline_text(
                (50, y), wrapped, font=font,
                fill="white", align="center"
            )

            # ── Save as high-quality JPEG ─────────────────────────────
            img = img.convert("RGB")  # Convert RGBA → RGB for JPEG
            img.save(output_path, "JPEG", quality=95)
            logger.info(f"Thumbnail generated: {output_path}")
            return output_path

        except Exception as e:
            logger.error(f"Thumbnail generation failed: {e}")
            return None

    def _extract_frame(self, video_path: str, time: float) -> "Image.Image":
        """
        Extract a single frame from a video at the given timestamp.

        Clamps the timestamp to (duration - 0.1) to avoid seeking
        past the end of the video.

        Args:
            video_path: Path to the video file.
            time:       Timestamp in seconds to extract.

        Returns:
            PIL Image of the extracted frame.
        """
        clip = VideoFileClip(video_path)
        # Clamp time to avoid seeking past the end
        safe_time = min(time, max(clip.duration - 0.1, 0))
        frame = clip.get_frame(safe_time)
        clip.close()
        return Image.fromarray(frame)

    def _create_gradient(self) -> "Image.Image":
        """
        Create a dark blue/purple gradient background.

        Generates a smooth vertical gradient from dark navy (top)
        to deeper purple (bottom) — suitable for news-style thumbnails.

        Returns:
            PIL Image with gradient fill.
        """
        img = Image.new("RGB", (self.width, self.height))
        draw = ImageDraw.Draw(img)
        for y in range(self.height):
            # Gradient: dark navy → deep purple (top to bottom)
            progress = y / self.height
            r = int(15 + progress * 25)
            g = int(10 + progress * 20)
            b = int(40 + progress * 50)
            draw.line([(0, y), (self.width, y)], fill=(r, g, b))
        return img

    def _get_font(self) -> "ImageFont.FreeTypeFont":
        """
        Load the configured font with multi-level fallback.

        Priority:
          1. Custom font from self.font_path (e.g., Montserrat-Bold.ttf)
          2. System Arial font
          3. PIL default bitmap font (always available)

        Returns:
            ImageFont instance.
        """
        # Try custom font
        try:
            if os.path.exists(self.font_path):
                return ImageFont.truetype(self.font_path, self.font_size)
        except Exception:
            pass

        # Try system Arial
        try:
            return ImageFont.truetype("arial.ttf", self.font_size)
        except Exception:
            pass

        # Fallback: PIL default font (small bitmap, but always works)
        return ImageFont.load_default()

    def _wrap_text(self, text: str, font, max_width: int) -> str:
        """
        Word-wrap text to fit within max_width pixels.

        Splits text into words, then greedily adds words to each line
        until adding the next word would exceed max_width.

        Args:
            text:      Title text to wrap.
            font:      PIL font instance (for measuring text width).
            max_width: Maximum line width in pixels.

        Returns:
            Multi-line string with newlines at wrap points.
        """
        words = text.split()
        lines = []
        current_line = ""

        for word in words:
            # Test if adding this word exceeds the max width
            test_line = f"{current_line} {word}".strip()
            bbox = font.getbbox(test_line)
            text_width = bbox[2]  # bbox = (left, top, right, bottom)

            if text_width <= max_width:
                current_line = test_line
            else:
                # Current line is full — start a new one
                if current_line:
                    lines.append(current_line)
                current_line = word

        # Don't forget the last line
        if current_line:
            lines.append(current_line)

        return "\n".join(lines)
