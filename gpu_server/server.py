"""
=============================================================================
GPU SERVER — FastAPI application for the Windows GPU server
=============================================================================

This is the main entry point for the Windows GPU server. It exposes
REST API endpoints for:
  • TTS (Text-to-Speech) synthesis
  • Avatar video generation (Wav2Lip + GFPGAN)
  • Job status querying and result downloading

ARCHITECTURE:
  The Ubuntu orchestrator sends HTTP requests to this server.
  Jobs are processed asynchronously in background threads.

  Orchestrator ──HTTP──▶ GPU Server ──Thread──▶ GPU Processing
                            │                        │
                            ◀── Status Polling ──────┘
                            ◀── File Download ───────┘

ENDPOINTS:
  GET  /health          — Server health check + GPU availability
  POST /tts             — Submit a TTS job
  POST /avatar          — Submit an avatar generation job
  GET  /status/{id}     — Get job status + progress
  GET  /download/{id}   — Download completed job's output file
  GET  /jobs            — List all jobs

AUTHENTICATION:
  API key authentication via X-API-Key header.
  Set GPU_SERVER_API_KEY environment variable to enable.
  If not set, authentication is disabled (development mode).

STARTUP:
  Run with: uvicorn gpu_server.server:app --host 0.0.0.0 --port 8001
  Or: python -m gpu_server.server
=============================================================================
"""

import os
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel
from typing import Optional
from loguru import logger

try:
    import torch
    HAS_TORCH = True
except ImportError:
    HAS_TORCH = False

from gpu_server.job_manager import JobManager
from gpu_server.tts_engine import TTSEngine
from gpu_server.avatar_engine import AvatarEngine

# ─── FastAPI App Setup ────────────────────────────────────────────────────────
app = FastAPI(
    title="GPU Processing Server",
    description="Handles TTS and avatar generation on GPU",
    version="1.0",
)

# ─── Global Instances ─────────────────────────────────────────────────────────
# These are initialized once at module load and shared across all requests
job_manager = JobManager()
tts_engine = TTSEngine(output_dir=os.getenv("GPU_OUTPUT_DIR", "outputs/tts"))
avatar_engine = AvatarEngine(output_dir=os.getenv("GPU_OUTPUT_DIR", "outputs/avatar"))

# ─── API Key Authentication ──────────────────────────────────────────────────
API_KEY = os.getenv("GPU_SERVER_API_KEY", "")


def verify_api_key(request: Request):
    """
    Verify API key from the X-API-Key header.

    If GPU_SERVER_API_KEY is not set, authentication is disabled
    (development mode). When set, all requests must include a
    matching X-API-Key header.

    Args:
        request: FastAPI Request object.

    Raises:
        HTTPException: 401 if API key is invalid.
    """
    if API_KEY:
        provided = request.headers.get("X-API-Key", "")
        if provided != API_KEY:
            raise HTTPException(status_code=401, detail="Invalid API key")


# ─── Request Models ──────────────────────────────────────────────────────────
class TTSRequest(BaseModel):
    """Request body for TTS synthesis."""
    text: str                             # Script text to synthesize
    voice_id: str = "default_male"        # Voice preset ID
    engine: str = "coqui"                 # "coqui" or "bark"

class AvatarRequest(BaseModel):
    """Request body for avatar video generation."""
    audio_path: str                       # Server-side path to TTS audio
    avatar_image: str = ""                # Path to face image
    background: str = ""                  # Path to background image
    style: str = "news_anchor"            # Video style preset


# ═══════════════════════════════════════════════════════════════════════════════
# ENDPOINTS
# ═══════════════════════════════════════════════════════════════════════════════

@app.get("/health")
async def health_check():
    """
    Server health check.

    Returns server status and GPU availability information.
    Used by the orchestrator to verify connectivity before pipeline runs.
    """
    gpu_available = HAS_TORCH and torch.cuda.is_available()
    return {
        "status": "ok",
        "gpu_available": gpu_available,
        "gpu_name": torch.cuda.get_device_name(0) if gpu_available else "none",
    }


@app.post("/tts")
async def submit_tts(request: Request, body: TTSRequest):
    """
    Submit a TTS (Text-to-Speech) synthesis job.

    Creates a new job and runs TTS synthesis in a background thread.
    Returns immediately with a job_id for status polling.

    Flow:
      1. Verify API key
      2. Create job in JobManager
      3. Start TTS synthesis in background thread
      4. Return job_id for polling
    """
    verify_api_key(request)

    # Create the job
    job_id = job_manager.create_job()

    # Define the background worker function
    def tts_worker(jid):
        """Background thread for TTS processing."""
        try:
            job_manager.update_progress(jid, 0.1)

            # Run TTS synthesis
            output_path = tts_engine.synthesize(
                text=body.text,
                voice_id=body.voice_id,
                engine=body.engine,
                job_id=jid,
            )

            if output_path:
                job_manager.complete_job(jid, output_path)
            else:
                job_manager.fail_job(jid, "TTS synthesis returned no output")
        except Exception as e:
            job_manager.fail_job(jid, str(e))

    # Submit to background thread
    job_manager.submit(job_id, tts_worker)

    return {"job_id": job_id, "status": "queued"}


@app.post("/avatar")
async def submit_avatar(request: Request, body: AvatarRequest):
    """
    Submit an avatar video generation job.

    Creates a new job and runs avatar generation (Wav2Lip + GFPGAN)
    in a background thread. Returns immediately with a job_id.

    Flow:
      1. Verify API key
      2. Validate audio file exists on server
      3. Create job in JobManager
      4. Start avatar generation in background thread
      5. Return job_id for polling
    """
    verify_api_key(request)

    # Validate that the audio file exists on this server
    if not os.path.exists(body.audio_path):
        raise HTTPException(
            status_code=400,
            detail=f"Audio file not found on server: {body.audio_path}",
        )

    job_id = job_manager.create_job()

    def avatar_worker(jid):
        """Background thread for avatar generation."""
        try:
            # Progress callback passed to avatar engine
            def update(p):
                job_manager.update_progress(jid, p)

            output_path = avatar_engine.generate(
                audio_path=body.audio_path,
                avatar_image=body.avatar_image,
                background=body.background,
                style=body.style,
                job_id=jid,
                progress_callback=update,
            )

            if output_path:
                job_manager.complete_job(jid, output_path)
            else:
                job_manager.fail_job(jid, "Avatar generation returned no output")
        except Exception as e:
            job_manager.fail_job(jid, str(e))

    job_manager.submit(job_id, avatar_worker)

    return {"job_id": job_id, "status": "queued"}


@app.get("/status/{job_id}")
async def get_status(job_id: str, request: Request):
    """
    Get the current status and progress of a job.

    Returns job status, progress (0.0–1.0), output path (if done),
    and error message (if failed).
    """
    verify_api_key(request)

    status = job_manager.get_status(job_id)
    if not status:
        raise HTTPException(status_code=404, detail=f"Job {job_id} not found")

    return status


@app.get("/download/{job_id}")
async def download_result(job_id: str, request: Request):
    """
    Download the output file from a completed job.

    Returns the generated audio (TTS) or video (avatar) file.
    Only available for jobs with status "done".
    """
    verify_api_key(request)

    status = job_manager.get_status(job_id)
    if not status:
        raise HTTPException(status_code=404, detail=f"Job {job_id} not found")

    if status["status"] != "done":
        raise HTTPException(
            status_code=400,
            detail=f"Job not complete. Current status: {status['status']}",
        )

    output_path = status.get("output_path")
    if not output_path or not os.path.exists(output_path):
        raise HTTPException(status_code=404, detail="Output file not found")

    # Return the file with appropriate filename
    filename = os.path.basename(output_path)
    return FileResponse(
        output_path,
        filename=filename,
        media_type="application/octet-stream",
    )


@app.get("/jobs")
async def list_jobs(request: Request):
    """
    List all jobs with their current statuses.

    Returns a dict of all jobs (both active and completed).
    Useful for the admin panel to show GPU server workload.
    """
    verify_api_key(request)
    return {"jobs": job_manager.list_jobs()}


# ─── Direct Execution ────────────────────────────────────────────────────────
# Allows running with: python -m gpu_server.server
if __name__ == "__main__":
    import uvicorn
    port = int(os.getenv("GPU_SERVER_PORT", "8001"))
    uvicorn.run(app, host="0.0.0.0", port=port)
