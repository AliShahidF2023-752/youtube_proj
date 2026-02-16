"""Video Jobs API routes."""

import os
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from database.connection import get_db
from database.models import VideoJob, Script

router = APIRouter(tags=["Videos"])


@router.get("/videos")
def list_videos(limit: int = 50, offset: int = 0, status: str = None,
                db: Session = Depends(get_db)):
    """List video jobs with optional status filter."""
    query = db.query(VideoJob)
    if status:
        query = query.filter(VideoJob.status == status)

    total = query.count()
    videos = query.order_by(VideoJob.created_at.desc()).offset(offset).limit(limit).all()

    return {
        "total": total,
        "videos": [
            {
                "id": v.id,
                "script_id": v.script_id,
                "channel_id": v.channel_id,
                "status": v.status,
                "progress": v.progress,
                "gpu_job_id": v.gpu_job_id,
                "error_message": v.error_message,
                "final_video_path": v.final_video_path,
                "thumbnail_path": v.thumbnail_path,
                "created_at": v.created_at.isoformat() if v.created_at else None,
                "updated_at": v.updated_at.isoformat() if v.updated_at else None,
            }
            for v in videos
        ],
    }


@router.get("/videos/{video_id}")
def get_video(video_id: int, db: Session = Depends(get_db)):
    """Get video job details."""
    video = db.query(VideoJob).filter(VideoJob.id == video_id).first()
    if not video:
        raise HTTPException(status_code=404, detail="Video not found")

    script = db.query(Script).filter(Script.id == video.script_id).first()

    return {
        "id": video.id,
        "script_id": video.script_id,
        "script_title": script.title if script else None,
        "channel_id": video.channel_id,
        "status": video.status,
        "progress": video.progress,
        "gpu_job_id": video.gpu_job_id,
        "tts_audio_path": video.tts_audio_path,
        "avatar_video_path": video.avatar_video_path,
        "final_video_path": video.final_video_path,
        "thumbnail_path": video.thumbnail_path,
        "error_message": video.error_message,
        "created_at": video.created_at.isoformat() if video.created_at else None,
        "updated_at": video.updated_at.isoformat() if video.updated_at else None,
    }


@router.get("/videos/{video_id}/preview")
def preview_video(video_id: int, db: Session = Depends(get_db)):
    """Stream/download the final video for preview."""
    video = db.query(VideoJob).filter(VideoJob.id == video_id).first()
    if not video:
        raise HTTPException(status_code=404, detail="Video not found")

    if not video.final_video_path or not os.path.exists(video.final_video_path):
        raise HTTPException(status_code=404, detail="Video file not available")

    return FileResponse(
        video.final_video_path,
        media_type="video/mp4",
        filename=f"video_{video_id}.mp4",
    )


@router.get("/videos/{video_id}/thumbnail")
def get_thumbnail(video_id: int, db: Session = Depends(get_db)):
    """Get the thumbnail for a video."""
    video = db.query(VideoJob).filter(VideoJob.id == video_id).first()
    if not video or not video.thumbnail_path or not os.path.exists(video.thumbnail_path):
        raise HTTPException(status_code=404, detail="Thumbnail not available")

    return FileResponse(video.thumbnail_path, media_type="image/jpeg")
