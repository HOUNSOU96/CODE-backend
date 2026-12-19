"""Ajout du cachet officiel des entreprises.

Revision ID: f31c8a2d9b70
Revises: e92c7a4b1d60
"""

from alembic import op
import sqlalchemy as sa


revision = "f31c8a2d9b70"
down_revision = "e92c7a4b1d60"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "businesses",
        sa.Column("stamp_url", sa.String(length=500), nullable=True),
    )
    op.add_column(
        "businesses",
        sa.Column("stamp_public_id", sa.String(length=255), nullable=True),
    )


def downgrade():
    op.drop_column("businesses", "stamp_public_id")
    op.drop_column("businesses", "stamp_url")
