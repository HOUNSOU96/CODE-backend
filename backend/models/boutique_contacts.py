from datetime import datetime
from sqlalchemy import Column, Integer, String, Numeric, DateTime, ForeignKey, UniqueConstraint, CheckConstraint
from database import Base


class BoutiqueSetting(Base):
    __tablename__ = "boutique_settings"

    key = Column(String(80), primary_key=True)
    value = Column(Numeric(18, 2), nullable=False)
    updated_by = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"))
    updated_at = Column(DateTime, nullable=False, default=datetime.utcnow)


class BusinessContactUnlock(Base):
    __tablename__ = "business_contact_unlocks"

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    business_id = Column(Integer, ForeignKey("businesses.id", ondelete="RESTRICT"), nullable=False)
    wallet_transaction_id = Column(Integer, ForeignKey("wallet_transactions.id", ondelete="RESTRICT"), nullable=False, unique=True)
    amount = Column(Numeric(18, 2), nullable=False)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)

    __table_args__ = (
        UniqueConstraint("user_id", "business_id", name="uq_contact_unlock_user_business"),
        CheckConstraint("amount > 0", name="ck_contact_unlock_amount_positive"),
    )
