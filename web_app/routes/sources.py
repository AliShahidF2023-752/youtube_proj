"""News Sources CRUD API routes."""

from typing import Optional
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from database.connection import get_db
from database.models import NewsSource

router = APIRouter(tags=["Sources"])


class SourceCreate(BaseModel):
    name: str
    url: str
    source_type: str = "rss"  # rss | web | direct
    category: Optional[str] = None


class SourceUpdate(BaseModel):
    name: Optional[str] = None
    url: Optional[str] = None
    source_type: Optional[str] = None
    category: Optional[str] = None
    enabled: Optional[bool] = None


@router.get("/sources")
def list_sources(db: Session = Depends(get_db)):
    """List all news sources."""
    sources = db.query(NewsSource).order_by(NewsSource.created_at.desc()).all()
    return {
        "sources": [
            {
                "id": s.id,
                "name": s.name,
                "url": s.url,
                "source_type": s.source_type,
                "category": s.category,
                "enabled": s.enabled,
                "created_at": s.created_at.isoformat() if s.created_at else None,
                "article_count": len(s.articles) if s.articles else 0,
            }
            for s in sources
        ]
    }


@router.post("/sources")
def create_source(source: SourceCreate, db: Session = Depends(get_db)):
    """Add a new news source."""
    existing = db.query(NewsSource).filter(NewsSource.url == source.url).first()
    if existing:
        raise HTTPException(status_code=400, detail="Source URL already exists")

    new_source = NewsSource(
        name=source.name,
        url=source.url,
        source_type=source.source_type,
        category=source.category,
    )
    db.add(new_source)
    db.commit()
    db.refresh(new_source)

    return {"id": new_source.id, "message": "Source created successfully"}


@router.put("/sources/{source_id}")
def update_source(source_id: int, source: SourceUpdate, db: Session = Depends(get_db)):
    """Update a news source."""
    existing = db.query(NewsSource).filter(NewsSource.id == source_id).first()
    if not existing:
        raise HTTPException(status_code=404, detail="Source not found")

    if source.name is not None:
        existing.name = source.name
    if source.url is not None:
        existing.url = source.url
    if source.source_type is not None:
        existing.source_type = source.source_type
    if source.category is not None:
        existing.category = source.category
    if source.enabled is not None:
        existing.enabled = source.enabled

    db.commit()
    return {"message": "Source updated successfully"}


@router.delete("/sources/{source_id}")
def delete_source(source_id: int, db: Session = Depends(get_db)):
    """Delete a news source."""
    existing = db.query(NewsSource).filter(NewsSource.id == source_id).first()
    if not existing:
        raise HTTPException(status_code=404, detail="Source not found")

    db.delete(existing)
    db.commit()
    return {"message": "Source deleted successfully"}


@router.post("/sources/{source_id}/toggle")
def toggle_source(source_id: int, db: Session = Depends(get_db)):
    """Toggle a source's enabled status."""
    existing = db.query(NewsSource).filter(NewsSource.id == source_id).first()
    if not existing:
        raise HTTPException(status_code=404, detail="Source not found")

    existing.enabled = not existing.enabled
    db.commit()
    return {"enabled": existing.enabled}
