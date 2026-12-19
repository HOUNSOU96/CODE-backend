from datetime import datetime

from sqlalchemy import (
    Column, Integer, String, Text, Boolean, DateTime,
    ForeignKey, Numeric, CheckConstraint, UniqueConstraint,
    Index
)
from sqlalchemy.orm import relationship

from database import Base


class BoutiqueMusicVideo(Base):
    """Vidéo YouTube administrée par CODE."""

    __tablename__ = "boutique_music_videos"

    id = Column(Integer, primary_key=True)
    title = Column(String(200), nullable=False)
    description = Column(Text, nullable=True)
    youtube_video_id = Column(String(30), nullable=False, unique=True)
    is_active = Column(Boolean, nullable=False, default=True, server_default="true")
    sort_order = Column(Integer, nullable=False, default=0, server_default="0")
    created_by = Column(
        Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)
    updated_at = Column(
        DateTime, nullable=False, default=datetime.utcnow,
        onupdate=datetime.utcnow
    )

    __table_args__ = (
        CheckConstraint("length(trim(title)) > 0", name="ck_music_video_title"),
        CheckConstraint(
            "length(trim(youtube_video_id)) > 0",
            name="ck_music_video_youtube_id"
        ),
    )


class BusinessMusicSelection(Base):
    """Historique des vidéos choisies par chaque entreprise."""

    __tablename__ = "business_music_selections"

    id = Column(Integer, primary_key=True)
    business_id = Column(
        Integer, ForeignKey("businesses.id", ondelete="RESTRICT"),
        nullable=False
    )
    video_id = Column(
        Integer, ForeignKey("boutique_music_videos.id", ondelete="RESTRICT"),
        nullable=False
    )
    is_active = Column(Boolean, nullable=False, default=True, server_default="true")
    is_free = Column(Boolean, nullable=False, default=False, server_default="false")
    amount_paid = Column(Numeric(18, 2), nullable=False, default=0)
    started_at = Column(DateTime, nullable=False, default=datetime.utcnow)
    expires_at = Column(DateTime, nullable=False)
    wallet_transaction_id = Column(
        Integer, ForeignKey("wallet_transactions.id", ondelete="RESTRICT"),
        nullable=True
    )
    selected_by = Column(
        Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)
    updated_at = Column(
        DateTime, nullable=False, default=datetime.utcnow,
        onupdate=datetime.utcnow
    )

    __table_args__ = (
        CheckConstraint("amount_paid >= 0", name="ck_music_selection_amount"),
        CheckConstraint(
            "(is_free IS TRUE AND amount_paid = 0) OR "
            "(is_free IS FALSE AND amount_paid >= 0)",
            name="ck_music_selection_free_amount"
        ),
        Index(
            "ix_business_music_active",
            "business_id", "is_active"
        ),
        Index(
            "uq_business_music_wallet_transaction",
            "wallet_transaction_id",
            unique=True
        ),
    )


class BoutiqueMusicPricing(Base):
    """Tarif administrable des sélections musicales."""

    __tablename__ = "boutique_music_pricing"

    id = Column(Integer, primary_key=True)
    amount = Column(Numeric(18, 2), nullable=False)
    updated_by = Column(
        Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    updated_at = Column(
        DateTime, nullable=False, default=datetime.utcnow,
        onupdate=datetime.utcnow
    )

    __table_args__ = (
        CheckConstraint("id = 1", name="ck_music_pricing_singleton"),
        CheckConstraint("amount > 0", name="ck_music_pricing_positive"),
    )


class BoutiqueMusicSettings(Base):
    """Configuration globale de la musique gratuite de la Boutique."""

    __tablename__ = "boutique_music_settings"

    id = Column(Integer, primary_key=True)
    default_video_id = Column(
        Integer,
        ForeignKey("boutique_music_videos.id", ondelete="RESTRICT"),
        nullable=True,
    )
    updated_by = Column(
        Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    updated_at = Column(
        DateTime, nullable=False, default=datetime.utcnow,
        onupdate=datetime.utcnow
    )

    __table_args__ = (
        CheckConstraint("id = 1", name="ck_music_settings_singleton"),
    )
