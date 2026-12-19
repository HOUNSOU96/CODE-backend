from datetime import datetime

from sqlalchemy import (
    Column, Integer, String, Text, DateTime, Numeric,
    ForeignKey, CheckConstraint, Index, JSON
)

from database import Base


class BusinessReceiptRequest(Base):
    __tablename__ = "business_receipt_requests"

    id = Column(Integer, primary_key=True)

    business_id = Column(
        Integer,
        ForeignKey("businesses.id", ondelete="RESTRICT"),
        nullable=False
    )

    customer_user_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True
    )

    customer_name = Column(String(200), nullable=False)
    customer_email = Column(String(255))
    customer_phone = Column(String(50))

    description = Column(Text, nullable=False)

    amount = Column(Numeric(18, 2), nullable=False)
    currency = Column(String(10), nullable=False, default="FCFA")

    payment_method = Column(String(80), nullable=False)
    payment_reference = Column(String(150))
    payment_date = Column(DateTime, nullable=False)

    proof_url = Column(String(1000))
    proof_public_id = Column(String(500))

    status = Column(
        String(20),
        nullable=False,
        default="pending"
    )

    business_confirmed_by = Column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL")
    )

    confirmed_at = Column(DateTime)
    rejection_reason = Column(Text)

    created_at = Column(
        DateTime,
        nullable=False,
        default=datetime.utcnow
    )

    updated_at = Column(
        DateTime,
        nullable=False,
        default=datetime.utcnow,
        onupdate=datetime.utcnow
    )

    __table_args__ = (
        CheckConstraint(
            "amount > 0",
            name="ck_receipt_request_positive_amount"
        ),
        CheckConstraint(
            "status IN ('pending', 'confirmed', 'rejected', 'cancelled')",
            name="ck_receipt_request_status"
        ),
        Index(
            "ix_receipt_requests_business_status",
            "business_id", "status"
        ),
    )


class BusinessReceipt(Base):
    __tablename__ = "business_receipts"

    id = Column(Integer, primary_key=True)

    request_id = Column(
        Integer,
        ForeignKey(
            "business_receipt_requests.id",
            ondelete="RESTRICT"
        ),
        nullable=False,
        unique=True
    )

    business_id = Column(
        Integer,
        ForeignKey("businesses.id", ondelete="RESTRICT"),
        nullable=False
    )

    receipt_number = Column(
        String(100),
        nullable=False,
        unique=True
    )

    verification_token = Column(
        String(100),
        nullable=False,
        unique=True
    )

    customer_name = Column(String(200), nullable=False)
    customer_email = Column(String(255))
    customer_phone = Column(String(50))

    description = Column(Text, nullable=False)

    amount = Column(Numeric(18, 2), nullable=False)
    currency = Column(String(10), nullable=False)

    payment_method = Column(String(80), nullable=False)
    payment_reference = Column(String(150))
    payment_date = Column(DateTime, nullable=False)

    # Photographie du cachet au moment de l'émission
    stamp_url_snapshot = Column(String(1000))
    stamp_public_id_snapshot = Column(String(500))

    pdf_url = Column(String(1000))

    status = Column(
        String(20),
        nullable=False,
        default="issued"
    )

    issued_at = Column(
        DateTime,
        nullable=False,
        default=datetime.utcnow
    )

    __table_args__ = (
        CheckConstraint(
            "amount > 0",
            name="ck_business_receipt_positive_amount"
        ),
        CheckConstraint(
            "status IN ('issued', 'void')",
            name="ck_business_receipt_status"
        ),
        Index(
            "ix_business_receipts_business_date",
            "business_id", "issued_at"
        ),
    )


class BusinessReceiptEvent(Base):
    __tablename__ = "business_receipt_events"

    id = Column(Integer, primary_key=True)

    request_id = Column(
        Integer,
        ForeignKey(
            "business_receipt_requests.id",
            ondelete="RESTRICT"
        ),
        nullable=False
    )

    receipt_id = Column(
        Integer,
        ForeignKey(
            "business_receipts.id",
            ondelete="RESTRICT"
        )
    )

    actor_user_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL")
    )

    event_type = Column(String(40), nullable=False)

    details = Column(JSON)

    created_at = Column(
        DateTime,
        nullable=False,
        default=datetime.utcnow
    )

    __table_args__ = (
        CheckConstraint(
            "event_type IN "
            "('created', 'proof_added', 'confirmed', "
            "'rejected', 'cancelled', 'issued', 'voided')",
            name="ck_business_receipt_event_type"
        ),
        Index(
            "ix_receipt_events_request",
            "request_id", "created_at"
        ),
    )
