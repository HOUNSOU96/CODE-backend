from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    Column, Integer, String, Boolean, DateTime, ForeignKey,
    Numeric, Text, JSON, CheckConstraint, Index, UniqueConstraint, text
)
from sqlalchemy.orm import relationship
from database import Base



class BusinessProfessionFamily(Base):
    __tablename__ = "business_profession_families"

    id = Column(Integer, primary_key=True)
    name = Column(String(150), nullable=False)
    normalized_name = Column(String(150), nullable=False, unique=True)
    description = Column(Text, nullable=True)
    is_active = Column(Boolean, nullable=False, default=True,
                       server_default="true")
    sort_order = Column(Integer, nullable=False, default=0,
                        server_default="0")
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)

    professions = relationship(
        "BusinessProfession",
        back_populates="family",
    )


class BusinessProfession(Base):
    __tablename__ = "business_professions"

    id = Column(Integer, primary_key=True)
    family_id = Column(
        Integer,
        ForeignKey("business_profession_families.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    family = relationship(
        "BusinessProfessionFamily",
        back_populates="professions",
    )
    name = Column(String(150), nullable=False)
    normalized_name = Column(String(150), nullable=False, unique=True, index=True)
    description = Column(Text, nullable=True)
    is_active = Column(Boolean, nullable=False, default=True, server_default="true")
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)

    businesses = relationship(
        "Business",
        back_populates="profession_record",
        foreign_keys="Business.profession_id",
    )


class Business(Base):
    __tablename__ = "businesses"

    id = Column(Integer, primary_key=True)
    owner_id = Column(
        Integer, ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False, index=True
    )
    name = Column(String(200), nullable=False)
    slug = Column(String(220), nullable=False, unique=True, index=True)
    description = Column(Text)
    profession = Column(String(150), nullable=False)
    profession_id = Column(
        Integer,
        ForeignKey("business_professions.id", ondelete="RESTRICT"),
        nullable=True,
        index=True,
    )
    profession_record = relationship(
        "BusinessProfession",
        back_populates="businesses",
        foreign_keys=[profession_id],
    )
    address = Column(String(300))
    city = Column(String(100))
    country = Column(String(100), default="Bénin")
    accept_connection_fees = Column(Boolean, nullable=False, default=False)
    telephone = Column(String(50))
    email = Column(String(255))
    logo_url = Column(String(500))
    stamp_url = Column(String(500), nullable=True)
    stamp_public_id = Column(String(255), nullable=True)
    status = Column(String(30), nullable=False, default="pending")
    is_active = Column(Boolean, nullable=False, default=False)
    validated_by = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"))
    validated_at = Column(DateTime)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)
    owner = relationship("User", foreign_keys=[owner_id])
    business_card = relationship("BusinessCard", back_populates="business", uselist=False)
    __table_args__ = (
        CheckConstraint(
            "status IN ('pending', 'approved', 'rejected', 'suspended')",
            name="ck_business_status"
        ),
    )


class Wallet(Base):
    __tablename__ = "wallets"

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="RESTRICT"))
    business_id = Column(
        Integer, ForeignKey("businesses.id", ondelete="RESTRICT")
    )
    is_platform = Column(Boolean, nullable=False, default=False, server_default="false")
    balance = Column(Numeric(18, 2), nullable=False, default=Decimal("0"))
    currency = Column(String(10), nullable=False, default="CODE")
    status = Column(String(20), nullable=False, default="active")
    pin_hash = Column(String(255), nullable=True)
    pin_failed_attempts = Column(Integer, nullable=False, default=0, server_default="0")
    pin_locked_until = Column(DateTime, nullable=True)
    pin_set_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)
    updated_at = Column(
        DateTime, nullable=False,
        default=datetime.utcnow, onupdate=datetime.utcnow
    )

    __table_args__ = (
        CheckConstraint(
            "((is_platform IS TRUE AND user_id IS NULL AND business_id IS NULL) OR "
            "(is_platform IS FALSE AND "
            "((user_id IS NOT NULL AND business_id IS NULL) OR "
            "(user_id IS NULL AND business_id IS NOT NULL)))",
            name="ck_wallet_exactly_one_owner"
        ),
        CheckConstraint("balance >= 0", name="ck_wallet_nonnegative"),
        CheckConstraint("currency = 'CODE'", name="ck_wallet_currency"),
        CheckConstraint(
            "status IN ('active', 'blocked', 'closed')",
            name="ck_wallet_status"
        ),
        Index(
            "uq_wallet_personal_owner", "user_id",
            unique=True, postgresql_where=(user_id.isnot(None))
        ),
        Index(
            "uq_wallet_business_owner", "business_id",
            unique=True, postgresql_where=(business_id.isnot(None))
        ),
        Index(
            "uq_wallet_single_platform", "is_platform",
            unique=True, postgresql_where=(is_platform.is_(True))
        ),
    )


class PersonalCard(Base):
    __tablename__ = "personal_cards"

    id = Column(Integer, primary_key=True)
    user_id = Column(
        Integer, ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False, index=True
    )
    wallet_id = Column(
        Integer, ForeignKey("wallets.id", ondelete="RESTRICT"),
        nullable=False
    )
    card_number = Column(String(80), unique=True)
    status = Column(String(30), nullable=False, default="pending")
    requested_at = Column(DateTime, nullable=False, default=datetime.utcnow)
    validated_at = Column(DateTime)
    validated_by = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"))
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)

    __table_args__ = (
        CheckConstraint(
            "status IN ('pending', 'active', 'rejected', 'blocked')",
            name="ck_personal_card_status"
        ),
        Index(
            "uq_personal_card_one_open_per_user",
            "user_id",
            unique=True,
            postgresql_where=status.in_(["pending", "active"])
        ),
    )


class BusinessCard(Base):
    __tablename__ = "business_cards"

    id = Column(Integer, primary_key=True)
    business_id = Column(
        Integer, ForeignKey("businesses.id", ondelete="RESTRICT"),
        nullable=False, unique=True
    )
    wallet_id = Column(
        Integer, ForeignKey("wallets.id", ondelete="RESTRICT"),
        nullable=False, unique=True
    )
    card_number = Column(String(80), unique=True)
    status = Column(String(30), nullable=False, default="pending")
    requested_at = Column(DateTime, nullable=False, default=datetime.utcnow)
    validated_at = Column(DateTime)
    validated_by = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"))
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)
    business = relationship("Business", back_populates="business_card")
    __table_args__ = (
        CheckConstraint(
            "status IN ('pending', 'active', 'rejected', 'blocked')",
            name="ck_business_card_status"
        ),
    )


class CustomerBusinessCard(Base):
    __tablename__ = "customer_business_cards"

    id = Column(Integer, primary_key=True)
    user_id = Column(
        Integer, ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False, index=True
    )
    business_id = Column(
        Integer, ForeignKey("businesses.id", ondelete="RESTRICT"),
        nullable=False, index=True
    )
    wallet_id = Column(
        Integer, ForeignKey("wallets.id", ondelete="RESTRICT"),
        nullable=False
    )
    card_number = Column(String(80), unique=True)
    status = Column(String(30), nullable=False, default="pending")
    requested_at = Column(DateTime, nullable=False, default=datetime.utcnow)
    validated_at = Column(DateTime)
    validated_by = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"))
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)

    __table_args__ = (
        UniqueConstraint(
            "user_id", "business_id",
            name="uq_customer_business_card"
        ),
        CheckConstraint(
            "status IN ('pending', 'active', 'rejected', 'blocked')",
            name="ck_customer_card_status"
        ),
    )


class WalletTransaction(Base):
    __tablename__ = "wallet_transactions"

    id = Column(Integer, primary_key=True)
    wallet_id = Column(
        Integer, ForeignKey("wallets.id", ondelete="RESTRICT"),
        nullable=False, index=True
    )
    transaction_type = Column(String(30), nullable=False)
    amount = Column(Numeric(18, 2), nullable=False)
    balance_before = Column(Numeric(18, 2), nullable=False)
    balance_after = Column(Numeric(18, 2), nullable=False)
    reference = Column(String(120), unique=True)
    description = Column(Text)
    metadata_json = Column(JSON)
    created_by = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"))
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)

    __table_args__ = (
        CheckConstraint("amount > 0", name="ck_transaction_positive_amount"),
        CheckConstraint(
            "transaction_type IN "
            "('credit', 'debit', 'recharge', 'payment', 'refund', 'adjustment')",
            name="ck_transaction_type"
        ),
        CheckConstraint(
            "balance_before >= 0 AND balance_after >= 0",
            name="ck_transaction_balances"
        ),
    )


class WalletRechargeRequest(Base):
    __tablename__ = "wallet_recharge_requests"

    id = Column(Integer, primary_key=True)
    wallet_id = Column(
        Integer, ForeignKey("wallets.id", ondelete="RESTRICT"),
        nullable=False, index=True
    )
    requested_amount = Column(Numeric(18, 2), nullable=False)
    approved_amount = Column(Numeric(18, 2))
    status = Column(String(20), nullable=False, default="pending")
    payment_method = Column(String(80))
    payment_reference = Column(String(150))
    notes = Column(Text)
    requested_at = Column(DateTime, nullable=False, default=datetime.utcnow)
    reviewed_at = Column(DateTime)
    reviewed_by = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"))

    __table_args__ = (
        CheckConstraint(
            "requested_amount > 0",
            name="ck_recharge_positive_amount"
        ),
        CheckConstraint(
            "approved_amount IS NULL OR approved_amount > 0",
            name="ck_recharge_approved_amount"
        ),
        CheckConstraint(
            "status IN ('pending', 'approved', 'rejected', 'cancelled')",
            name="ck_recharge_status"
        ),
    )


class BoutiqueConnectionPricing(Base):
    __tablename__ = "boutique_connection_pricing"

    id = Column(Integer, primary_key=True)
    amount = Column(Numeric(18, 2), nullable=False)
    updated_by = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"))
    updated_at = Column(DateTime, nullable=False, default=datetime.utcnow)

    __table_args__ = (
        CheckConstraint("id = 1", name="ck_connection_pricing_singleton"),
        CheckConstraint("amount > 0", name="ck_connection_pricing_positive"),
    )


class BusinessContactRequest(Base):
    __tablename__ = "business_contact_requests"

    id = Column(Integer, primary_key=True)
    business_id = Column(Integer, ForeignKey("businesses.id", ondelete="RESTRICT"), nullable=False, index=True)
    requester_id = Column(Integer, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True)
    amount = Column(Numeric(18, 2), nullable=False)
    payer = Column(String(20), nullable=False)
    status = Column(String(35), nullable=False, default="pending")
    expires_at = Column(DateTime, nullable=False)
    transaction_id = Column(Integer, ForeignKey("wallet_transactions.id", ondelete="SET NULL"))
    platform_transaction_id = Column(
        Integer,
        ForeignKey(
            "wallet_transactions.id",
            ondelete="SET NULL",
            name="fk_contact_request_platform_transaction"
        ),
        nullable=True,
    )
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)
    processed_at = Column(DateTime)
    business = relationship("Business")
    requester = relationship("User")

    __table_args__ = (
        CheckConstraint("amount > 0", name="ck_contact_request_amount"),
        CheckConstraint("payer IN ('client', 'business')", name="ck_contact_request_payer"),
        CheckConstraint(
            "status IN ('pending', 'paid', 'rejected', 'expired')",
            name="ck_contact_request_status"
        ),
        Index(
            "uq_contact_request_platform_transaction",
            "platform_transaction_id",
            unique=True,
            postgresql_where=(platform_transaction_id.isnot(None))
        ),
        Index(
            "uq_contact_request_one_open_or_paid",
            "business_id",
            "requester_id",
            unique=True,
            postgresql_where=text("status IN ('pending', 'paid')")
        ),
    )
