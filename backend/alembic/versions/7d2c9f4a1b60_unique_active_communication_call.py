"""Prevent multiple active calls in one conversation."""

from alembic import op
import sqlalchemy as sa

revision = "7d2c9f4a1b60"
down_revision = "c8f4a2d91b60"
branch_labels = None
depends_on = None


def upgrade():
    op.create_index(
        "uq_communication_calls_one_active_per_conversation",
        "communication_calls",
        ["conversation_id"],
        unique=True,
        postgresql_where=sa.text(
            "status IN ('ringing', 'accepted')"
        ),
    )


def downgrade():
    op.drop_index(
        "uq_communication_calls_one_active_per_conversation",
        table_name="communication_calls",
    )
