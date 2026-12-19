"""Create business products and product images.

Revision ID: b7c4e91a2f60
Revises: d54f841e405d
"""
from alembic import op
import sqlalchemy as sa

revision = "b7c4e91a2f60"
down_revision = "d54f841e405d"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "business_products",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "business_id",
            sa.Integer(),
            sa.ForeignKey("businesses.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("proposed_price", sa.Numeric(18, 2)),
        sa.Column("public_price", sa.Numeric(18, 2)),
        sa.Column(
            "currency",
            sa.String(10),
            nullable=False,
            server_default="FCFA",
        ),
        sa.Column("commercial_terms", sa.Text()),
        sa.Column(
            "status",
            sa.String(20),
            nullable=False,
            server_default="pending",
        ),
        sa.Column(
            "is_published",
            sa.Boolean(),
            nullable=False,
            server_default=sa.false(),
        ),
        sa.Column("rejection_reason", sa.Text()),
        sa.Column(
            "validated_by",
            sa.Integer(),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
        ),
        sa.Column("validated_at", sa.DateTime()),
        sa.Column(
            "created_at",
            sa.DateTime(),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.CheckConstraint(
            "status IN ('pending', 'approved', 'rejected')",
            name="ck_business_product_status",
        ),
        sa.CheckConstraint(
            "proposed_price IS NULL OR proposed_price > 0",
            name="ck_business_product_proposed_price",
        ),
        sa.CheckConstraint(
            "public_price IS NULL OR public_price > 0",
            name="ck_business_product_public_price",
        ),
        sa.CheckConstraint(
            "NOT is_published OR "
            "(status = 'approved' AND public_price IS NOT NULL)",
            name="ck_business_product_publication",
        ),
    )

    op.create_index(
        "ix_business_products_business_id",
        "business_products",
        ["business_id"],
    )

    op.create_index(
        "ix_business_products_public",
        "business_products",
        ["business_id", "status", "is_published"],
    )

    op.create_table(
        "business_product_images",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "product_id",
            sa.Integer(),
            sa.ForeignKey(
                "business_products.id",
                ondelete="CASCADE",
            ),
            nullable=False,
        ),
        sa.Column("image_url", sa.String(1000), nullable=False),
        sa.Column("public_id", sa.String(500), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False, server_default="0"),
        sa.Column(
            "created_at",
            sa.DateTime(),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.UniqueConstraint(
            "public_id",
            name="uq_business_product_image_public_id",
        ),
    )

    op.create_index(
        "ix_business_product_images_product_id",
        "business_product_images",
        ["product_id"],
    )


def downgrade():
    op.drop_index(
        "ix_business_product_images_product_id",
        table_name="business_product_images",
    )
    op.drop_table("business_product_images")

    op.drop_index(
        "ix_business_products_public",
        table_name="business_products",
    )
    op.drop_index(
        "ix_business_products_business_id",
        table_name="business_products",
    )
    op.drop_table("business_products")
