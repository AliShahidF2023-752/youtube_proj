"""Scripts API routes."""

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from database.connection import get_db
from database.models import Script, NewsArticle

router = APIRouter(tags=["Scripts"])


@router.get("/scripts")
def list_scripts(limit: int = 50, offset: int = 0, db: Session = Depends(get_db)):
    """List generated scripts with pagination."""
    total = db.query(Script).count()
    scripts = (
        db.query(Script)
        .order_by(Script.created_at.desc())
        .offset(offset)
        .limit(limit)
        .all()
    )

    return {
        "total": total,
        "scripts": [
            {
                "id": s.id,
                "article_id": s.article_id,
                "channel_id": s.channel_id,
                "title": s.title,
                "status": s.status,
                "created_at": s.created_at.isoformat() if s.created_at else None,
            }
            for s in scripts
        ],
    }


@router.get("/scripts/{script_id}")
def get_script(script_id: int, db: Session = Depends(get_db)):
    """Get full script details."""
    script = db.query(Script).filter(Script.id == script_id).first()
    if not script:
        raise HTTPException(status_code=404, detail="Script not found")

    article = db.query(NewsArticle).filter(NewsArticle.id == script.article_id).first()

    return {
        "id": script.id,
        "article_id": script.article_id,
        "article_title": article.title if article else None,
        "article_url": article.url if article else None,
        "channel_id": script.channel_id,
        "title": script.title,
        "hook": script.hook,
        "body": script.body,
        "captions": script.captions,
        "commentary": script.commentary,
        "full_script": script.full_script,
        "description": script.description,
        "tags": script.tags,
        "status": script.status,
        "created_at": script.created_at.isoformat() if script.created_at else None,
    }


@router.put("/scripts/{script_id}/status")
def update_script_status(script_id: int, status: str, db: Session = Depends(get_db)):
    """Update script status (draft/approved/used)."""
    script = db.query(Script).filter(Script.id == script_id).first()
    if not script:
        raise HTTPException(status_code=404, detail="Script not found")

    if status not in ("draft", "approved", "used"):
        raise HTTPException(status_code=400, detail="Invalid status")

    script.status = status
    db.commit()
    return {"message": f"Script status updated to {status}"}


@router.delete("/scripts/{script_id}")
def delete_script(script_id: int, db: Session = Depends(get_db)):
    """Delete a script."""
    script = db.query(Script).filter(Script.id == script_id).first()
    if not script:
        raise HTTPException(status_code=404, detail="Script not found")

    db.delete(script)
    db.commit()
    return {"message": "Script deleted"}
