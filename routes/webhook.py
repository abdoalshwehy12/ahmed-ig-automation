import hashlib
import hmac
import logging
import os
import random

from fastapi import APIRouter, Request, Response, Depends, HTTPException
from sqlalchemy.orm import Session

from database import get_db
from models import Campaign, ProcessedComment, Config
import instagram

logger = logging.getLogger("webhook")
router = APIRouter()

WEBHOOK_VERIFY_TOKEN = os.getenv("WEBHOOK_VERIFY_TOKEN", "")
FACEBOOK_APP_SECRET = os.getenv("FACEBOOK_APP_SECRET", "")


@router.get("/webhook/instagram")
async def verify_webhook(request: Request):
    """Facebook calls this once when you configure the webhook URL.
    Must echo back hub.challenge if hub.verify_token matches ours.
    """
    params = request.query_params
    mode = params.get("hub.mode")
    token = params.get("hub.verify_token")
    challenge = params.get("hub.challenge")

    if mode == "subscribe" and token == WEBHOOK_VERIFY_TOKEN:
        logger.info("Webhook verified successfully")
        return Response(content=challenge, media_type="text/plain")

    logger.warning("Webhook verification failed (token mismatch)")
    raise HTTPException(status_code=403, detail="Verification failed")


def _validate_signature(raw_body: bytes, signature_header: str) -> bool:
    """Validate X-Hub-Signature-256 to confirm the request truly came from Meta."""
    if not signature_header or not signature_header.startswith("sha256="):
        return False
    if not FACEBOOK_APP_SECRET:
        # In dev without a secret configured, skip validation but log loudly.
        logger.warning("FACEBOOK_APP_SECRET not set — skipping signature validation (DEV ONLY)")
        return True

    expected_signature = signature_header.split("sha256=", 1)[1]
    computed = hmac.new(
        FACEBOOK_APP_SECRET.encode("utf-8"), raw_body, hashlib.sha256
    ).hexdigest()
    return hmac.compare_digest(expected_signature, computed)


@router.post("/webhook/instagram")
async def receive_webhook(request: Request, db: Session = Depends(get_db)):
    raw_body = await request.body()
    signature = request.headers.get("X-Hub-Signature-256", "")

    if not _validate_signature(raw_body, signature):
        logger.warning("Invalid webhook signature — rejecting request")
        raise HTTPException(status_code=403, detail="Invalid signature")

    payload = await request.json()
    logger.info("Webhook payload received: %s", payload)

    config = db.query(Config).first()
    if not config or not config.access_token or not config.ig_business_account_id:
        logger.error("No Instagram config saved yet — cannot process comment events")
        return {"status": "ignored", "reason": "not_configured"}

    for entry in payload.get("entry", []):
        for change in entry.get("changes", []):
            if change.get("field") != "comments":
                continue
            _handle_comment_event(change.get("value", {}), config, db)

    return {"status": "ok"}


def _handle_comment_event(value: dict, config: Config, db: Session):
    comment_id = value.get("id")
    comment_text = (value.get("text") or "").strip().lower()
    commenter = value.get("from", {})
    commenter_id = commenter.get("id")
    media = value.get("media", {})
    post_id = media.get("id")

    if not comment_id or not post_id or not commenter_id:
        logger.warning("Malformed comment event, skipping: %s", value)
        return

    # Dedup: skip if we've already processed this exact comment.
    already_processed = db.query(ProcessedComment).filter_by(comment_id=comment_id).first()
    if already_processed:
        logger.info("Comment %s already processed, skipping", comment_id)
        return

    # Find an active campaign for this post whose keyword appears in the comment.
    campaigns = db.query(Campaign).filter_by(post_id=post_id, active=True).all()
    matched_campaign = None
    matched_keyword = None

    logger.info(
        "Matching debug: post_id=%r comment_text=%r active_campaigns=%s",
        post_id, comment_text, [(c.id, c.keyword_list()) for c in campaigns],
    )

    for campaign in campaigns:
        for keyword in campaign.keyword_list():
            if keyword in comment_text:  # case-insensitive partial match
                matched_campaign = campaign
                matched_keyword = keyword
                break
        if matched_campaign:
            break

    if not matched_campaign:
        logger.info("No matching campaign/keyword for comment %s on post %s", comment_id, post_id)
        return

    reply_variants = matched_campaign.comment_reply_variants()
    dm_variants = matched_campaign.dm_message_variants()
    reply_text = random.choice(reply_variants) if reply_variants else None
    dm_text = random.choice(dm_variants) if dm_variants else None

    try:
        if reply_text:
            instagram.reply_to_comment(comment_id, reply_text, config.access_token)
        if dm_text:
            instagram.send_dm(
                commenter_id, dm_text, config.ig_business_account_id, config.access_token
            )
    except instagram.InstagramAPIError as exc:
        logger.error("Failed to act on comment %s: %s", comment_id, exc)
        # Do not mark as processed — allow a retry on next webhook redelivery.
        return

    db.add(ProcessedComment(
        comment_id=comment_id,
        campaign_id=matched_campaign.id,
        matched_keyword=matched_keyword,
    ))
    db.commit()
    logger.info(
        "Processed comment %s: keyword=%s campaign=%s",
        comment_id, matched_keyword, matched_campaign.id,
    )
