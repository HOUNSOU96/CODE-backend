"""Ajout de la désactivation logique des questions vidéo

Revision ID: 7f3c9a2d1e60
Revises: aeec7f4bc653
"""
from alembic import op
import sqlalchemy as sa

revision = "7f3c9a2d1e60"
down_revision = "aeec7f4bc653"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "universal_video_questions",
        sa.Column(
            "is_active",
            sa.Boolean(),
            nullable=False,
            server_default=sa.true()
        )
    )


def downgrade():
    op.drop_column("universal_video_questions", "is_active")
