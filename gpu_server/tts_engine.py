"""
=============================================================================
TTS ENGINE — Text-to-Speech synthesis with Coqui TTS and Bark
=============================================================================

Supports two TTS backends:
  1. Coqui TTS (recommended) — Fast, high-quality, supports cloning
  2. Bark (Suno)              — More natural but slower, supports music

VOICE MAPPING:
  Voice IDs are mapped to engine-specific settings:
    "default_male"  → Coqui: XTTS v2 male | Bark: v2/en_speaker_6
    "default_female" → Coqui: XTTS v2 female | Bark: v2/en_speaker_9
    "soft_male"     → Coqui: Your TTS male  | Bark: v2/en_speaker_3
    "soft_female"   → Coqui: Your TTS female | Bark: v2/en_speaker_0

TEXT CHUNKING (Bark only):
  Bark has a 256-word context limit. Long texts are automatically
  split into sentences, grouped into chunks under the limit, and
  each chunk is synthesized separately. The audio chunks are then
  concatenated using numpy. This is NOT needed for Coqui TTS.

HARDWARE:
  • Requires NVIDIA GPU with CUDA for acceptable performance
  • CPU fallback is available but 10-50x slower
  • Models are loaded once at init and kept in GPU memory

DEPENDENCIES:
  • TTS (pip install TTS) — Coqui TTS library
  • bark (pip install git+https://github.com/suno-ai/bark.git) — Suno Bark
  • scipy — For saving WAV files from Bark
  • numpy — For audio concatenation
  • torch — For GPU detection
=============================================================================
"""

import os
from typing import Optional, Dict, List
from loguru import logger

try:
    import torch
    HAS_TORCH = True
except ImportError:
    HAS_TORCH = False

try:
    from TTS.api import TTS
    HAS_COQUI = True
except ImportError:
    HAS_COQUI = False

try:
    from bark import generate_audio, preload_models, SAMPLE_RATE
    HAS_BARK = True
except ImportError:
    HAS_BARK = False


class TTSEngine:
    """
    Unified TTS engine supporting Coqui TTS and Bark backends.

    Automatically selects the appropriate backend based on the
    requested engine parameter and available libraries.
    """

    def __init__(self, output_dir: str = "outputs/tts"):
        """
        Initialize the TTS engine.

        Loads available TTS models into GPU memory. This is done
        once at server startup to avoid repeated model loading.

        Args:
            output_dir: Directory to save generated .wav files.
        """
        self.output_dir = output_dir
        os.makedirs(output_dir, exist_ok=True)

        # Detect GPU availability
        self.device = "cuda" if HAS_TORCH and torch.cuda.is_available() else "cpu"
        if self.device == "cpu":
            logger.warning("No CUDA GPU detected — TTS will be slow on CPU.")

        # ── Initialize Coqui TTS ──────────────────────────────────────
        self.coqui_model = None
        if HAS_COQUI:
            try:
                # XTTS v2 is the highest quality Coqui model
                self.coqui_model = TTS("tts_models/multilingual/multi-dataset/xtts_v2")
                self.coqui_model.to(self.device)
                logger.info("Coqui TTS loaded (XTTS v2)")
            except Exception as e:
                logger.warning(f"Failed to load Coqui TTS: {e}")

        # ── Initialize Bark ───────────────────────────────────────────
        self.bark_available = False
        if HAS_BARK:
            try:
                preload_models()  # Downloads and caches Bark models
                self.bark_available = True
                logger.info("Bark TTS loaded")
            except Exception as e:
                logger.warning(f"Failed to load Bark: {e}")

    def synthesize(
        self,
        text: str,
        voice_id: str = "default_male",
        engine: str = "coqui",
        job_id: str = "",
    ) -> Optional[str]:
        """
        Synthesize speech from text using the specified engine.

        Args:
            text:     Script text to convert to speech.
            voice_id: Voice preset ID (mapped to engine-specific settings).
            engine:   TTS engine to use ("coqui" or "bark").
            job_id:   Job ID for output file naming.

        Returns:
            Path to the generated .wav file, or None on failure.
        """
        # Generate a filename based on job_id or a timestamp
        filename = f"tts_{job_id or 'output'}.wav"
        output_path = os.path.join(self.output_dir, filename)

        try:
            if engine == "bark" and self.bark_available:
                return self._synthesize_bark(text, voice_id, output_path)
            elif self.coqui_model:
                return self._synthesize_coqui(text, voice_id, output_path)
            else:
                logger.error("No TTS engine available.")
                return None
        except Exception as e:
            logger.error(f"TTS synthesis failed: {e}")
            return None

    def _synthesize_coqui(
        self, text: str, voice_id: str, output_path: str
    ) -> Optional[str]:
        """
        Synthesize speech using Coqui TTS (XTTS v2).

        Coqui handles long text internally — no chunking needed.
        The speaker is selected based on voice_id mapping.

        Args:
            text:        Text to synthesize.
            voice_id:    Voice preset for speaker selection.
            output_path: Path for the output .wav file.

        Returns:
            Path to the generated .wav file.
        """
        # Map voice_id to Coqui speaker settings
        speaker = self._get_coqui_speaker(voice_id)

        self.coqui_model.tts_to_file(
            text=text,
            file_path=output_path,
            speaker=speaker,
            language="en",
        )
        logger.info(f"Coqui TTS output: {output_path}")
        return output_path

    def _synthesize_bark(
        self, text: str, voice_id: str, output_path: str
    ) -> Optional[str]:
        """
        Synthesize speech using Bark (Suno).

        Bark has a 256-word context limit, so long texts are chunked
        into sentences, groups of sentences are kept under the limit,
        and each group is synthesized separately. The results are then
        concatenated into a single audio file.

        Args:
            text:        Text to synthesize.
            voice_id:    Voice preset for speaker selection.
            output_path: Path for the output .wav file.

        Returns:
            Path to the generated .wav file.
        """
        import numpy as np
        from scipy.io.wavfile import write as wav_write

        # Map voice_id to Bark speaker preset string
        preset = self._get_bark_preset(voice_id)

        # ── Chunk long text for Bark (256 word limit) ─────────────────
        chunks = self._chunk_text(text, max_words=200)  # 200 for safety margin
        all_audio = []

        for i, chunk in enumerate(chunks):
            logger.info(f"Bark: synthesizing chunk {i+1}/{len(chunks)}")
            audio = generate_audio(chunk, history_prompt=preset)
            all_audio.append(audio)

        # Concatenate all audio chunks into a single array
        if all_audio:
            full_audio = np.concatenate(all_audio)
            # Save as WAV (int16 format)
            wav_write(output_path, SAMPLE_RATE, (full_audio * 32767).astype(np.int16))
            logger.info(f"Bark TTS output: {output_path}")
            return output_path

        return None

    def _chunk_text(self, text: str, max_words: int = 200) -> List[str]:
        """
        Split text into chunks that stay under word limits.

        First splits by sentence ('. '), then groups sentences into
        chunks that each contain fewer than max_words words.

        Args:
            text:      Full text to chunk.
            max_words: Maximum words per chunk.

        Returns:
            List of text chunks.
        """
        sentences = text.replace("\n", " ").split(". ")
        chunks = []
        current = ""

        for sentence in sentences:
            test = f"{current}. {sentence}" if current else sentence
            if len(test.split()) > max_words and current:
                # Current chunk is full — start a new one
                chunks.append(current.strip())
                current = sentence
            else:
                current = test

        if current.strip():
            chunks.append(current.strip())

        return chunks if chunks else [text]

    def _get_coqui_speaker(self, voice_id: str) -> str:
        """
        Map voice_id to Coqui TTS speaker identifier.

        Returns the speaker name used by XTTS v2 model.

        Args:
            voice_id: Voice preset ID.

        Returns:
            Coqui speaker identifier string.
        """
        mapping = {
            "default_male": "Aaron Dreschner",
            "default_female": "Annmarie Nele",
            "soft_male": "Gilberto Mathias",
            "soft_female": "Alina Aart",
        }
        return mapping.get(voice_id, "Aaron Dreschner")

    def _get_bark_preset(self, voice_id: str) -> str:
        """
        Map voice_id to Bark speaker preset string.

        Bark uses preset identifiers like "v2/en_speaker_6".

        Args:
            voice_id: Voice preset ID.

        Returns:
            Bark speaker preset string.
        """
        mapping = {
            "default_male": "v2/en_speaker_6",
            "default_female": "v2/en_speaker_9",
            "soft_male": "v2/en_speaker_3",
            "soft_female": "v2/en_speaker_0",
        }
        return mapping.get(voice_id, "v2/en_speaker_6")

    def get_available_voices(self) -> Dict[str, list]:
        """
        Get the list of available voice IDs for each engine.

        Returns:
            Dict with engine names as keys and voice ID lists as values.
        """
        voices = {}
        if self.coqui_model:
            voices["coqui"] = [
                "default_male", "default_female", "soft_male", "soft_female"
            ]
        if self.bark_available:
            voices["bark"] = [
                "default_male", "default_female", "soft_male", "soft_female"
            ]
        return voices
