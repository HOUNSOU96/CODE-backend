"""Création du système de demandes et reçus commerciaux.

Revision ID: a8d4c91e6b20
Revises: f31c8a2d9b70
"""

from alembic import op
import sqlalchemy as sa


revision = "a8d4c91e6b20"
down_revision = "f31c8a2d9b70"
branch_labels = None
depends_on = None


def upgrade():

    # 1. Demandes de reçus
    op.create_table(
        "business_receipt_requests",

        sa.Column("id", sa.Integer(), primary_key=True),

        sa.Column(
            "business_id",
            sa.Integer(),
            sa.ForeignKey("businesses.id", ondelete="RESTRICT"),
            nullable=False,
        ),

        sa.Column(
            "customer_user_id",
            sa.Integer(),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),

        sa.Column("customer_name", sa.String(200), nullable=False),
        sa.Column("customer_email", sa.String(255)),
        sa.Column("customer_phone", sa.String(50)),

        sa.Column("description", sa.Text(), nullable=False),

        sa.Column("amount", sa.Numeric(18, 2), nullable=False),
        sa.Column("currency", sa.String(10), nullable=False),

        sa.Column("payment_method", sa.String(80), nullable=False),
        sa.Column("payment_reference", sa.String(150)),
        sa.Column("payment_date", sa.DateTime(), nullable=False),

        sa.Column("proof_url", sa.String(1000)),
        sa.Column("proof_public_id", sa.String(500)),

        sa.Column("status", sa.String(20), nullable=False),

        sa.Column(
            "business_confirmed_by",
            sa.Integer(),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
        ),

        sa.Column("confirmed_at", sa.DateTime()),
        sa.Column("rejection_reason", sa.Text()),

        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),

        sa.CheckConstraint(
            "amount > 0",
            name="ck_receipt_request_positive_amount",
        ),

        sa.CheckConstraint(
            "status IN ('pending', 'confirmed', 'rejected', 'cancelled')",
            name="ck_receipt_request_status",
        ),
    )

    op.create_index(
        "ix_receipt_requests_business_status",
        "business_receipt_requests",
        ["business_id", "status"],
    )

    # 2. Reçus officiels
    op.create_table(
        "business_receipts",

        sa.Column("id", sa.Integer(), primary_key=True),

        sa.Column(
            "request_id",
            sa.Integer(),
            sa.ForeignKey(
                "business_receipt_requests.id",
                ondelete="RESTRICT",
            ),
            nullable=False,
        ),

        sa.Column(
            "business_id",
            sa.Integer(),
            sa.ForeignKey("businesses.id", ondelete="RESTRICT"),
            nullable=False,
        ),

        sa.Column("receipt_number", sa.String(100), nullable=False),
        sa.Column("verification_token", sa.String(100), nullable=False),

        sa.Column("customer_name", sa.String(200), nullable=False),
        sa.Column("customer_email", sa.String(255)),
        sa.Column("customer_phone", sa.String(50)),

        sa.Column("description", sa.Text(), nullable=False),

        sa.Column("amount", sa.Numeric(18, 2), nullable=False),
        sa.Column("currency", sa.String(10), nullable=False),

        sa.Column("payment_method", sa.String(80), nullable=False),
        sa.Column("payment_reference", sa.String(150)),
        sa.Column("payment_date", sa.DateTime(), nullable=False),

        sa.Column("stamp_url_snapshot", sa.String(1000)),
        sa.Column("stamp_public_id_snapshot", sa.String(500)),

        sa.Column("pdf_url", sa.String(1000)),

        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("issued_at", sa.DateTime(), nullable=False),

        sa.UniqueConstraint(
            "request_id",
            name="uq_business_receipts_request_id",
        ),

        sa.UniqueConstraint(
            "receipt_number",
            name="uq_business_receipts_receipt_number",
        ),

        sa.UniqueConstraint(
            "verification_token",
            name="uq_business_receipts_verification_token",
        ),

        sa.CheckConstraint(
            "amount > 0",
            name="ck_business_receipt_positive_amount",
        ),

        sa.CheckConstraint(
            "status IN ('issued', 'void')",
            name="ck_business_receipt_status",
        ),
    )

    op.create_index(
        "ix_business_receipts_business_date",
        "business_receipts",
        ["business_id", "issued_at"],
    )

    # 3. Historique des événements
    op.create_table(
        "business_receipt_events",

        sa.Column("id", sa.Integer(), primary_key=True),

        sa.Column(
            "request_id",
            sa.Integer(),
            sa.ForeignKey(
                "business_receipt_requests.id",
                ondelete="RESTRICT",
            ),
            nullable=False,
        ),

        sa.Column(
            "receipt_id",
            sa.Integer(),
            sa.ForeignKey(
                "business_receipts.id",
                ondelete="RESTRICT",
            ),
        ),

        sa.Column(
            "actor_user_id",
            sa.Integer(),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
        ),

        sa.Column("event_type", sa.String(40), nullable=False),
        sa.Column("details", sa.JSON()),
        sa.Column("created_at", sa.DateTime(), nullable=False),

        sa.CheckConstraint(
            "event_type IN "
            "('created', 'proof_added', 'confirmed', "
            "'rejected', 'cancelled', 'issued', 'voided')",
            name="ck_business_receipt_event_type",
        ),
    )

    op.create_index(
        "ix_receipt_events_request",
        "business_receipt_events",
        ["request_id", "created_at"],
    )


def downgrade():

    op.drop_index(
        "ix_receipt_events_request",
        table_name="business_receipt_events",
    )
    op.drop_table("business_receipt_events")

    op.drop_index(
        "ix_business_receipts_business_date",
        table_name="business_receipts",
    )
    op.drop_table("business_receipts")

    op.drop_index(
        "ix_receipt_requests_business_status",
        table_name="business_receipt_requests",
    )
    op.drop_table("business_receipt_requests")
