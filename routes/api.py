import logging
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from database import get_db
from models import Campaign, Config
import instagram

logger = logging.getLogger("api")
router = APIRouter(prefix="/api")


# ---------- Schemas ----------

class ConfigIn(BaseModel):
    access_token: str
    page_id: str
    ig_business_account_id: str


class CampaignIn(BaseModel):
    post_id: str
    keywords: str = Field(..., description="comma-separated keywords")
    comment_replies: str = Field(..., description="variants separated by \\n---\\n")
    dm_messages: str = Field(..., description="variants separated by \\n---\\n")
    active: bool = True


class CampaignUpdate(BaseModel):
    keywords: Optional[str] = None
    comment_replies: Optional[str] = None
    dm_messages: Optional[str] = None
    active: Optional[bool] = None


# ---------- Config ----------

@router.get("/config")
def get_config(db: Session = Depends(get_db)):
    config = db.query(Config).first()
    if not config:
        return {"access_token": None, "page_id": None, "ig_business_account_id": None}
    return {
        "access_token": _mask_token(config.access_token),
        "page_id": config.page_id,
        "ig_business_account_id": config.ig_business_account_id,
    }


@router.post("/config")
def save_config(data: ConfigIn, db: Session = Depends(get_db)):
    config = db.query(Config).first()
    if not config:
        config = Config()
        db.add(config)
    config.access_token = data.access_token
    config.page_id = data.page_id
    config.ig_business_account_id = data.ig_business_account_id
    db.commit()
    return {"status": "saved"}


def _mask_token(token: Optional[str]) -> Optional[str]:
    if not token:
        return None
    if len(token) <= 8:
        return "*" * len(token)
    return token[:4] + "..." + token[-4:]


# ---------- Campaigns ----------

@router.get("/campaigns")
def list_campaigns(db: Session = Depends(get_db)):
    campaigns = db.query(Campaign).order_by(Campaign.created_at.desc()).all()
    return [_serialize_campaign(c) for c in campaigns]


@router.get("/campaigns/{campaign_id}")
def get_campaign(campaign_id: int, db: Session = Depends(get_db)):
    campaign = db.query(Campaign).get(campaign_id)
    if not campaign:
        raise HTTPException(status_code=404, detail="Campaign not found")
    return _serialize_campaign(campaign)


@router.post("/campaigns")
def create_campaign(data: CampaignIn, db: Session = Depends(get_db)):
    campaign = Campaign(**data.dict())
    db.add(campaign)
    db.commit()
    db.refresh(campaign)
    return _serialize_campaign(campaign)


@router.put("/campaigns/{campaign_id}")
def update_campaign(campaign_id: int, data: CampaignUpdate, db: Session = Depends(get_db)):
    campaign = db.query(Campaign).get(campaign_id)
    if not campaign:
        raise HTTPException(status_code=404, detail="Campaign not found")
    for field, value in data.dict(exclude_unset=True).items():
        setattr(campaign, field, value)
    db.commit()
    db.refresh(campaign)
    return _serialize_campaign(campaign)


@router.post("/campaigns/{campaign_id}/toggle")
def toggle_campaign(campaign_id: int, db: Session = Depends(get_db)):
    campaign = db.query(Campaign).get(campaign_id)
    if not campaign:
        raise HTTPException(status_code=404, detail="Campaign not found")
    campaign.active = not campaign.active
    db.commit()
    return {"id": campaign.id, "active": campaign.active}


@router.delete("/campaigns/{campaign_id}")
def delete_campaign(campaign_id: int, db: Session = Depends(get_db)):
    campaign = db.query(Campaign).get(campaign_id)
    if not campaign:
        raise HTTPException(status_code=404, detail="Campaign not found")
    db.delete(campaign)
    db.commit()
    return {"status": "deleted"}


@router.get("/posts/{post_id}/preview")
def get_post_preview(post_id: str, db: Session = Depends(get_db)):
    """Used by the dashboard's 'auto-fetch preview on blur' behavior."""
    config = db.query(Config).first()
    if not config or not config.access_token:
        raise HTTPException(status_code=400, detail="Instagram credentials not configured yet")
    try:
        details = instagram.get_post_details(post_id, config.access_token)
    except instagram.InstagramAPIError as exc:
        logger.warning("Failed to fetch post preview for %s: %s", post_id, exc)
        raise HTTPException(status_code=502, detail=f"Could not fetch post: {exc}")
    return details


def _serialize_campaign(c: Campaign) -> dict:
    return {
        "id": c.id,
        "post_id": c.post_id,
        "post_thumbnail_url": c.post_thumbnail_url,
        "post_caption_cache": c.post_caption_cache,
        "keywords": c.keywords,
        "keyword_list": c.keyword_list(),
        "comment_replies": c.comment_replies,
        "dm_messages": c.dm_messages,
        "active": c.active,
        "created_at": c.created_at.isoformat() if c.created_at else None,
    }
