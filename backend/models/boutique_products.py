from datetime import datetime
from decimal import Decimal

from sqlalchemy.orm import relationship
from sqlalchemy import (
    Column, Integer, String, Text, DateTime, Boolean,
    ForeignKey, Numeric, CheckConstraint, Index
)
from database import Base


class BusinessProduct(Base):
    __tablename__ = "business_products"

    images = relationship(
        "BusinessProductImage",
        back_populates="product",
        cascade="all, delete-orphan",
        order_by="BusinessProductImage.position"
    )

    id = Column(Integer, primary_key=True)
    business_id = Column(
        Integer,
        ForeignKey("businesses.id", ondelete="RESTRICT"),
        nullable=False,
        index=True
    )

    name = Column(String(200), nullable=False)
    description = Column(Text, nullable=False)

    # Prix proposé par l'entreprise : non contractuel.
    proposed_price = Column(Numeric(18, 2))

    # Prix officiel : réservé à l'administration.
    public_price = Column(Numeric(18, 2))
    currency = Column(String(10), nullable=False, default="FCFA")

    commercial_terms = Column(Text)

    status = Column(String(20), nullable=False, default="pending")
    is_published = Column(Boolean, nullable=False, default=False)

    rejection_reason = Column(Text)

    validated_by = Column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL")
    )
    validated_at = Column(DateTime)

    created_at = Column(
        DateTime, nullable=False, default=datetime.utcnow
    )
    updated_at = Column(
        DateTime, nullable=False,
        default=datetime.utcnow,
        onupdate=datetime.utcnow
    )

    __table_args__ = (
        CheckConstraint(
            "status IN ('pending', 'approved', 'rejected')",
            name="ck_business_product_status"
        ),
        CheckConstraint(
            "proposed_price IS NULL OR proposed_price > 0",
            name="ck_business_product_proposed_price"
        ),
        CheckConstraint(
            "public_price IS NULL OR public_price > 0",
            name="ck_business_product_public_price"
        ),
        CheckConstraint(
            "NOT is_published OR "
            "(status = 'approved' AND public_price IS NOT NULL)",
            name="ck_business_product_publication"
        ),
        Index(
            "ix_business_products_public",
            "business_id", "status", "is_published"
        ),
    )


class BusinessProductImage(Base):
    __tablename__ = "business_product_images"

    product = relationship(
        "BusinessProduct", back_populates="images"
    )

    id = Column(Integer, primary_key=True)

    product_id = Column(
        Integer,
        ForeignKey("business_products.id", ondelete="CASCADE"),
        nullable=False,
        index=True
    )

    image_url = Column(String(1000), nullable=False)
    public_id = Column(String(500), nullable=False, unique=True)
    position = Column(Integer, nullable=False, default=0)

    created_at = Column(
        DateTime, nullable=False, default=datetime.utcnow
    )
