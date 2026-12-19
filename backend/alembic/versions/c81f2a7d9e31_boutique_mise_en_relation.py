"""Boutique paid contact requests and business fee coverage."""
from alembic import op
import sqlalchemy as sa

revision = "c81f2a7d9e31"
down_revision = "b7c4e91a2f60"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "businesses",
        sa.Column("accept_connection_fees", sa.Boolean(), nullable=False, server_default=sa.false()),
    )

    op.create_table(
        "boutique_connection_pricing",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("amount", sa.Numeric(18, 2), nullable=False),
        sa.Column("updated_by", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("id = 1", name="ck_connection_pricing_singleton"),
        sa.CheckConstraint("amount > 0", name="ck_connection_pricing_positive"),
    )

    op.create_table(
        "business_contact_requests",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("business_id", sa.Integer(), sa.ForeignKey("businesses.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("requester_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("amount", sa.Numeric(18, 2), nullable=False),
        sa.Column("payer", sa.String(20), nullable=False),
        sa.Column("status", sa.String(35), nullable=False, server_default="pending"),
        sa.Column("expires_at", sa.DateTime(), nullable=False),
        sa.Column("transaction_id", sa.Integer(), sa.ForeignKey("wallet_transactions.id", ondelete="SET NULL")),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column("processed_at", sa.DateTime()),
        sa.CheckConstraint("amount > 0", name="ck_contact_request_amount"),
        sa.CheckConstraint("payer IN ('client', 'business')", name="ck_contact_request_payer"),
        sa.CheckConstraint("status IN ('pending', 'paid', 'rejected', 'expired')", name="ck_contact_request_status"),
    )
    op.create_index("ix_business_contact_requests_business_id", "business_contact_requests", ["business_id"])
    op.create_index("ix_business_contact_requests_requester_id", "business_contact_requests", ["requester_id"])


def downgrade():
    op.drop_index("ix_business_contact_requests_requester_id", table_name="business_contact_requests")
    op.drop_index("ix_business_contact_requests_business_id", table_name="business_contact_requests")
    op.drop_table("business_contact_requests")
    op.drop_table("boutique_connection_pricing")
    op.drop_column("businesses", "accept_connection_fees")
