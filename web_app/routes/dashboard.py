"""Dashboard API routes."""

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from database.connection import get_db
from database.models import NewsArticle, Script, VideoJob, NewsSource, UploadLog

router = APIRouter(tags=["Dashboard"])


@router.get("/dashboard")
def get_dashboard_stats(db: Session = Depends(get_db)):
    """Get dashboard overview statistics."""
    total_articles = db.query(NewsArticle).count()
    unprocessed = db.query(NewsArticle).filter(
        NewsArticle.is_processed == False, NewsArticle.is_duplicate == False
    ).count()
    total_scripts = db.query(Script).count()
    total_videos = db.query(VideoJob).count()
    videos_done = db.query(VideoJob).filter(VideoJob.status == "done").count()
    videos_error = db.query(VideoJob).filter(VideoJob.status == "error").count()
    videos_queued = db.query(VideoJob).filter(VideoJob.status.in_(["queued", "tts", "avatar", "postprocess"])).count()
    total_sources = db.query(NewsSource).count()
    total_uploads = db.query(UploadLog).filter(UploadLog.status == "uploaded").count()

    # Recent activity
    recent_videos = (
        db.query(VideoJob)
        .order_by(VideoJob.created_at.desc())
        .limit(5)
        .all()
    )

    return {
        "stats": {
            "total_articles": total_articles,
            "unprocessed_articles": unprocessed,
            "total_scripts": total_scripts,
            "total_videos": total_videos,
            "videos_done": videos_done,
            "videos_error": videos_error,
            "videos_queued": videos_queued,
            "total_sources": total_sources,
            "total_uploads": total_uploads,
        },
        "recent_videos": [
            {
                "id": v.id,
                "channel_id": v.channel_id,
                "status": v.status,
                "progress": v.progress,
                "created_at": v.created_at.isoformat() if v.created_at else None,
            }
            for v in recent_videos
        ],
    }
