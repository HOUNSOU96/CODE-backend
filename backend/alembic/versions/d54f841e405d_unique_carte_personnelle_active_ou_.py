"""Protection contre les cartes personnelles multiples en attente ou actives.

Revision ID: d54f841e405d
Revises: 6d94a43e02c4
"""

from alembic import op
import sqlalchemy as sa

revision = "d54f841e405d"
down_revision = "6d94a43e02c4"
branch_labels = None
depends_on = None


def upgrade():
    op.create_index(
        "uq_personal_card_one_open_per_user",
        "personal_cards",
        ["user_id"],
        unique=True,
        postgresql_where=sa.text("status IN ('pending', 'active')")
    )


def downgrade():
    op.drop_index(
        "uq_personal_card_one_open_per_user",
        table_name="personal_cards"
    )
