"""System Logs API routes."""

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from database.connection import get_db
from database.models import SystemLog

router = APIRouter(tags=["Logs"])


@router.get("/logs")
def list_logs(limit: int = 100, level: str = None, component: str = None,
              db: Session = Depends(get_db)):
    """List system logs with optional filters."""
    query = db.query(SystemLog)

    if level:
        query = query.filter(SystemLog.level == level.upper())
    if component:
        query = query.filter(SystemLog.component == component)

    total = query.count()
    logs = query.order_by(SystemLog.created_at.desc()).limit(limit).all()

    return {
        "total": total,
        "logs": [
            {
                "id": l.id,
                "level": l.level,
                "component": l.component,
                "message": l.message,
                "details": l.details,
                "created_at": l.created_at.isoformat() if l.created_at else None,
            }
            for l in logs
        ],
    }


@router.delete("/logs")
def clear_logs(db: Session = Depends(get_db)):
    """Clear all system logs."""
    db.query(SystemLog).delete()
    db.commit()
    return {"message": "Logs cleared"}
