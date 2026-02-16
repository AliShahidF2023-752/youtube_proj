"""
=============================================================================
REMOTE GPU CLIENT — HTTP client for the Windows GPU server
=============================================================================

Communicates with the Windows GPU server over REST API for:
  • TTS (Text-to-Speech) job submission
  • Avatar video generation job submission
  • Job status polling with timeout
  • Result file downloading
  • File uploading (e.g., avatar images)

ARCHITECTURE:
  The Ubuntu orchestrator calls this client, which sends HTTP requests
  to the Windows GPU server running at gpu_server/server.py.

  Flow: Orchestrator → GPUClient → HTTP → GPU Server → GPU Processing

CONNECTION SETTINGS:
  • base_url:        GPU server address (e.g., "http://192.168.1.100:8001")
  • api_key:         Shared secret for API authentication (X-API-Key header)
  • poll_interval:   Seconds between status checks during polling (default 10)
  • timeout_minutes: Max wait time before declaring a job timed out (default 30)

POLLING STRATEGY:
  Jobs are asynchronous on the GPU server. After submitting a job,
  the client polls /status/{job_id} at regular intervals until the
  status becomes "done", "error", or the timeout expires.

ERROR HANDLING:
  • All methods return None on failure (never raise exceptions)
  • HTTP errors are logged with full context
  • Streaming download handles large video files efficiently
=============================================================================
"""

import os
import time
import httpx
from typing import Optional, Dict, Any
from loguru import logger


class GPUClient:
    """
    HTTP client for communicating with the Windows GPU server.

    All network calls are wrapped in try/except to ensure pipeline
    failures are handled gracefully (return None instead of raising).
    """

    def __init__(
        self,
        base_url: str,
        api_key: str = "",
        poll_interval: int = 10,
        timeout_minutes: int = 30,
    ):
        """
        Initialize the GPU server client.

        Args:
            base_url:        GPU server base URL (e.g., "http://192.168.1.100:8001").
            api_key:         Shared API key for authentication (empty = no auth).
            poll_interval:   Seconds between status polls (default 10).
            timeout_minutes: Max minutes to wait for job completion (default 30).
        """
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.poll_interval = poll_interval
        self.timeout_seconds = timeout_minutes * 60

        # Build authentication headers (sent with every request)
        self.headers = {}
        if api_key:
            self.headers["X-API-Key"] = api_key

        logger.info(f"GPUClient initialized: {self.base_url}")

    # ─── Health Check ─────────────────────────────────────────────────
    def health_check(self) -> bool:
        """
        Verify that the GPU server is reachable and healthy.

        Makes a GET request to /health and checks for 200 status.
        Call this before starting a pipeline run to fail fast.

        Returns:
            True if the server responds with 200 OK, False otherwise.
        """
        try:
            resp = httpx.get(
                f"{self.base_url}/health",
                headers=self.headers,
                timeout=10,
            )
            return resp.status_code == 200
        except Exception as e:
            logger.error(f"GPU server health check failed: {e}")
            return False

    # ─── TTS Job Submission ───────────────────────────────────────────
    def submit_tts(
        self,
        text: str,
        voice_id: str = "default_male",
        engine: str = "coqui",
    ) -> Optional[str]:
        """
        Submit a TTS (Text-to-Speech) job to the GPU server.

        The GPU server processes the request asynchronously and returns
        a job_id that can be used to poll for completion.

        Args:
            text:     Script text to synthesize into speech.
            voice_id: Voice preset ID (e.g., "default_male", "soft_female").
            engine:   TTS engine to use ("coqui" or "bark").

        Returns:
            Job ID string for polling, or None on failure.
        """
        payload = {
            "text": text,
            "voice_id": voice_id,
            "engine": engine,
        }
        try:
            resp = httpx.post(
                f"{self.base_url}/tts",
                json=payload,
                headers=self.headers,
                timeout=30,
            )
            resp.raise_for_status()
            data = resp.json()
            job_id = data.get("job_id")
            logger.info(f"TTS job submitted: {job_id}")
            return job_id
        except Exception as e:
            logger.error(f"Failed to submit TTS job: {e}")
            return None

    # ─── Avatar Video Job Submission ──────────────────────────────────
    def submit_avatar(
        self,
        audio_path_on_server: str,
        avatar_image: str,
        background: str = "",
        style: str = "news_anchor",
    ) -> Optional[str]:
        """
        Submit an avatar video generation job to the GPU server.

        This triggers the Wav2Lip + GFPGAN pipeline on the GPU server
        to create a lip-synced avatar video from audio + face image.

        Args:
            audio_path_on_server: Path to the TTS audio file ON THE GPU SERVER
                                  (returned by the TTS job's output_path).
            avatar_image:         Avatar reference image identifier or path.
            background:           Background image/video identifier (optional).
            style:                Video style preset (e.g., "news_anchor").

        Returns:
            Job ID string for polling, or None on failure.
        """
        payload = {
            "audio_path": audio_path_on_server,
            "avatar_image": avatar_image,
            "background": background,
            "style": style,
        }
        try:
            resp = httpx.post(
                f"{self.base_url}/avatar",
                json=payload,
                headers=self.headers,
                timeout=30,
            )
            resp.raise_for_status()
            data = resp.json()
            job_id = data.get("job_id")
            logger.info(f"Avatar job submitted: {job_id}")
            return job_id
        except Exception as e:
            logger.error(f"Failed to submit avatar job: {e}")
            return None

    # ─── Job Status Polling ───────────────────────────────────────────
    def poll_job_status(self, job_id: str) -> Dict[str, Any]:
        """
        Poll a job until it completes, fails, or times out.

        Repeatedly checks /status/{job_id} at poll_interval intervals.
        Stops when status is "done", "error", or timeout expires.

        The timeout prevents infinite waiting if the GPU server hangs.

        Args:
            job_id: Job ID returned by submit_tts() or submit_avatar().

        Returns:
            Dict with: status, progress, output_path, error.
            Status will be "done", "error", or "timeout".
        """
        start = time.time()
        while True:
            # Check if we've exceeded the timeout
            elapsed = time.time() - start
            if elapsed > self.timeout_seconds:
                logger.error(f"Job {job_id} timed out after {self.timeout_seconds}s")
                return {"status": "timeout", "error": "Job timed out"}

            # Fetch current job status
            status = self.get_job_status(job_id)

            # Terminal states — return immediately
            if status.get("status") in ("done", "error", "timeout"):
                return status

            # Log progress and wait before next poll
            progress = status.get("progress", 0)
            logger.info(
                f"Job {job_id}: {status.get('status', 'unknown')} "
                f"({progress:.0%})"
            )
            time.sleep(self.poll_interval)

    def get_job_status(self, job_id: str) -> Dict[str, Any]:
        """
        Get the current status of a specific job (single request).

        Args:
            job_id: Job ID to check.

        Returns:
            Dict with status, progress, output_path, error fields.
            Returns error status dict on network failure.
        """
        try:
            resp = httpx.get(
                f"{self.base_url}/status/{job_id}",
                headers=self.headers,
                timeout=10,
            )
            resp.raise_for_status()
            return resp.json()
        except Exception as e:
            logger.error(f"Failed to get job status for {job_id}: {e}")
            return {"status": "error", "error": str(e)}

    # ─── Result Download ──────────────────────────────────────────────
    def download_result(self, job_id: str, output_dir: str) -> Optional[str]:
        """
        Download the output file from a completed job.

        Uses streaming download to handle large video files without
        loading them entirely into memory. Files are saved to output_dir.

        Args:
            job_id:     Job ID of the completed job.
            output_dir: Local directory to save the downloaded file.

        Returns:
            Local file path of the downloaded file, or None on failure.
        """
        try:
            os.makedirs(output_dir, exist_ok=True)

            # Stream the download to handle large files efficiently
            with httpx.stream(
                "GET",
                f"{self.base_url}/download/{job_id}",
                headers=self.headers,
                timeout=300,  # 5-minute timeout for large files
            ) as resp:
                resp.raise_for_status()

                # Determine filename from Content-Disposition header or use job_id
                content_disp = resp.headers.get("content-disposition", "")
                if "filename=" in content_disp:
                    filename = content_disp.split("filename=")[1].strip('"')
                else:
                    filename = f"{job_id}.mp4"

                filepath = os.path.join(output_dir, filename)

                # Write file in 8KB chunks to manage memory
                with open(filepath, "wb") as f:
                    for chunk in resp.iter_bytes(chunk_size=8192):
                        f.write(chunk)

            logger.info(f"Downloaded result: {filepath}")
            return filepath

        except Exception as e:
            logger.error(f"Failed to download result for {job_id}: {e}")
            return None

    # ─── File Upload ──────────────────────────────────────────────────
    def upload_file(self, filepath: str, endpoint: str = "/upload") -> Optional[str]:
        """
        Upload a file to the GPU server (e.g., avatar image).

        Uses multipart form upload. The server returns the file path
        on the server for use in subsequent API calls.

        Args:
            filepath: Local path to the file to upload.
            endpoint: Server endpoint for uploads (default "/upload").

        Returns:
            Server-side file path string, or None on failure.
        """
        try:
            with open(filepath, "rb") as f:
                resp = httpx.post(
                    f"{self.base_url}{endpoint}",
                    files={"file": (os.path.basename(filepath), f)},
                    headers=self.headers,
                    timeout=120,  # 2-minute timeout for large images
                )
                resp.raise_for_status()
                data = resp.json()
                return data.get("path")
        except Exception as e:
            logger.error(f"Failed to upload file {filepath}: {e}")
            return None
