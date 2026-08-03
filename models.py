from datetime import datetime
from sqlalchemy import Column, Integer, String, Boolean, DateTime, Text, ForeignKey
from sqlalchemy.orm import relationship

from database import Base


class Config(Base):
    """Single-row table holding Instagram/Facebook credentials.
    We only ever expect one active row; the dashboard upserts it.
    """
    __tablename__ = "config"

    id = Column(Integer, primary_key=True, index=True)
    access_token = Column(Text, nullable=True)
    page_id = Column(String(64), nullable=True)
    ig_business_account_id = Column(String(64), nullable=True)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class Campaign(Base):
    """One campaign = one tracked Instagram post + keyword trigger rules.

    NOTE: keywords are NOT required to be unique across campaigns. The same
    keyword (e.g. "تكلفة") can be reused on multiple posts — matching is
    always scoped to (post_id, keyword), never keyword alone.

    comment_replies / dm_messages store multiple variants separated by the
    line separator "\n---\n". At send-time one variant is picked at random
    so replies don't look like an obvious bot pattern.
    """
    __tablename__ = "campaigns"

    id = Column(Integer, primary_key=True, index=True)
    post_id = Column(String(64), nullable=False, index=True)
    post_caption_cache = Column(Text, nullable=True)
    post_thumbnail_url = Column(Text, nullable=True)

    keywords = Column(Text, nullable=False)  # comma-separated
    comment_replies = Column(Text, nullable=False)  # variants separated by \n---\n
    dm_messages = Column(Text, nullable=False)  # variants separated by \n---\n

    active = Column(Boolean, default=True, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    processed_comments = relationship("ProcessedComment", back_populates="campaign")

    def keyword_list(self):
        return [k.strip().lower() for k in self.keywords.split(",") if k.strip()]

    def comment_reply_variants(self):
        return [v.strip() for v in self.comment_replies.split("\n---\n") if v.strip()]

    def dm_message_variants(self):
        return [v.strip() for v in self.dm_messages.split("\n---\n") if v.strip()]


class ProcessedComment(Base):
    """Dedup table: one row per Instagram comment_id we've already acted on.
    Prevents double-firing if Facebook redelivers the same webhook event.
    """
    __tablename__ = "processed_comments"

    id = Column(Integer, primary_key=True, index=True)
    comment_id = Column(String(64), unique=True, nullable=False, index=True)
    campaign_id = Column(Integer, ForeignKey("campaigns.id"), nullable=True)
    matched_keyword = Column(String(128), nullable=True)
    processed_at = Column(DateTime, default=datetime.utcnow)

    campaign = relationship("Campaign", back_populates="processed_comments")
