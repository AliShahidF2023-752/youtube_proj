"""Channel configuration API routes."""

from typing import Optional
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from database.connection import get_db
from database.models import Channel

router = APIRouter(tags=["Channels"])


class ChannelCreate(BaseModel):
    id: str
    name: str
    youtube_channel_id: Optional[str] = None
    avatar_image: Optional[str] = None
    voice_id: str = "default_male"
    voice_engine: str = "coqui"
    video_style: str = "news_anchor"
    background: Optional[str] = None
    schedule_cron: str = "0 10 * * *"
    upload_privacy: str = "public"


class ChannelUpdate(BaseModel):
    name: Optional[str] = None
    youtube_channel_id: Optional[str] = None
    avatar_image: Optional[str] = None
    voice_id: Optional[str] = None
    voice_engine: Optional[str] = None
    video_style: Optional[str] = None
    background: Optional[str] = None
    schedule_cron: Optional[str] = None
    upload_privacy: Optional[str] = None
    enabled: Optional[bool] = None


@router.get("/channels")
def list_channels(db: Session = Depends(get_db)):
    """List all configured channels."""
    channels = db.query(Channel).order_by(Channel.created_at.desc()).all()
    return {
        "channels": [
            {
                "id": c.id,
                "name": c.name,
                "youtube_channel_id": c.youtube_channel_id,
                "avatar_image": c.avatar_image,
                "voice_id": c.voice_id,
                "voice_engine": c.voice_engine,
                "video_style": c.video_style,
                "background": c.background,
                "schedule_cron": c.schedule_cron,
                "upload_privacy": c.upload_privacy,
                "enabled": c.enabled,
                "created_at": c.created_at.isoformat() if c.created_at else None,
            }
            for c in channels
        ]
    }


@router.post("/channels")
def create_channel(ch: ChannelCreate, db: Session = Depends(get_db)):
    """Create a new channel configuration."""
    existing = db.query(Channel).filter(Channel.id == ch.id).first()
    if existing:
        raise HTTPException(status_code=400, detail="Channel ID already exists")

    channel = Channel(
        id=ch.id,
        name=ch.name,
        youtube_channel_id=ch.youtube_channel_id,
        avatar_image=ch.avatar_image,
        voice_id=ch.voice_id,
        voice_engine=ch.voice_engine,
        video_style=ch.video_style,
        background=ch.background,
        schedule_cron=ch.schedule_cron,
        upload_privacy=ch.upload_privacy,
    )
    db.add(channel)
    db.commit()
    return {"id": channel.id, "message": "Channel created"}


@router.put("/channels/{channel_id}")
def update_channel(channel_id: str, ch: ChannelUpdate, db: Session = Depends(get_db)):
    """Update channel configuration."""
    existing = db.query(Channel).filter(Channel.id == channel_id).first()
    if not existing:
        raise HTTPException(status_code=404, detail="Channel not found")

    for field, value in ch.dict(exclude_unset=True).items():
        if value is not None:
            setattr(existing, field, value)

    db.commit()
    return {"message": "Channel updated"}


@router.delete("/channels/{channel_id}")
def delete_channel(channel_id: str, db: Session = Depends(get_db)):
    """Delete a channel."""
    existing = db.query(Channel).filter(Channel.id == channel_id).first()
    if not existing:
        raise HTTPException(status_code=404, detail="Channel not found")

    db.delete(existing)
    db.commit()
    return {"message": "Channel deleted"}
