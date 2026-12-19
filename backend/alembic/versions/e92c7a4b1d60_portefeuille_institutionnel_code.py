"""Ajout du portefeuille institutionnel CODE.

Revision ID: e92c7a4b1d60
Revises: c81f2a7d9e31
"""
from datetime import datetime

from alembic import op
import sqlalchemy as sa


revision = "e92c7a4b1d60"
down_revision = "c81f2a7d9e31"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "wallets",
        sa.Column(
            "is_platform",
            sa.Boolean(),
            nullable=False,
            server_default=sa.false()
        )
    )

    op.drop_constraint(
        "ck_wallet_exactly_one_owner",
        "wallets",
        type_="check"
    )

    op.create_check_constraint(
        "ck_wallet_exactly_one_owner",
        "wallets",
        "((is_platform IS TRUE AND user_id IS NULL AND business_id IS NULL) OR "
        "(is_platform IS FALSE AND "
        "((user_id IS NOT NULL AND business_id IS NULL) OR "
        "(user_id IS NULL AND business_id IS NOT NULL))))"
    )

    op.create_index(
        "uq_wallet_single_platform",
        "wallets",
        ["is_platform"],
        unique=True,
        postgresql_where=sa.text("is_platform IS TRUE")
    )

    op.add_column(
        "business_contact_requests",
        sa.Column("platform_transaction_id", sa.Integer(), nullable=True)
    )

    op.create_foreign_key(
        "fk_contact_request_platform_transaction",
        "business_contact_requests",
        "wallet_transactions",
        ["platform_transaction_id"],
        ["id"],
        ondelete="SET NULL"
    )

    op.create_index(
        "uq_contact_request_platform_transaction",
        "business_contact_requests",
        ["platform_transaction_id"],
        unique=True,
        postgresql_where=sa.text("platform_transaction_id IS NOT NULL")
    )

    wallets = sa.table(
        "wallets",
        sa.column("is_platform", sa.Boolean()),
        sa.column("balance", sa.Numeric(18, 2)),
        sa.column("currency", sa.String(10)),
        sa.column("status", sa.String(20)),
        sa.column("created_at", sa.DateTime()),
        sa.column("updated_at", sa.DateTime()),
    )

    op.bulk_insert(
        wallets,
        [{
            "is_platform": True,
            "balance": 0,
            "currency": "CODE",
            "status": "active",
            "created_at": datetime.utcnow(),
            "updated_at": datetime.utcnow(),
        }]
    )


def downgrade():
    bind = op.get_bind()

    nombre_transactions = bind.execute(sa.text(
        "SELECT COUNT(*) FROM wallet_transactions wt "
        "JOIN wallets w ON w.id = wt.wallet_id "
        "WHERE w.is_platform IS TRUE"
    )).scalar()

    if nombre_transactions:
        raise RuntimeError(
            "Downgrade refusé : le portefeuille CODE possède un historique financier."
        )

    bind.execute(sa.text(
        "DELETE FROM wallets WHERE is_platform IS TRUE"
    ))

    op.drop_index(
        "uq_contact_request_platform_transaction",
        table_name="business_contact_requests"
    )
    op.drop_constraint(
        "fk_contact_request_platform_transaction",
        "business_contact_requests",
        type_="foreignkey"
    )
    op.drop_column("business_contact_requests", "platform_transaction_id")

    op.drop_index("uq_wallet_single_platform", table_name="wallets")

    op.drop_constraint(
        "ck_wallet_exactly_one_owner",
        "wallets",
        type_="check"
    )
    op.create_check_constraint(
        "ck_wallet_exactly_one_owner",
        "wallets",
        "((user_id IS NOT NULL AND business_id IS NULL) OR "
        "(user_id IS NULL AND business_id IS NOT NULL))"
    )

    op.drop_column("wallets", "is_platform")
