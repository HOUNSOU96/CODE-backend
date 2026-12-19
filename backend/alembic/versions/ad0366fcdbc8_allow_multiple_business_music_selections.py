"""Autoriser plusieurs musiques par entreprise.

Revision ID: ad0366fcdbc8
Revises: a83f2c91d6e4
"""

from alembic import op

revision = "ad0366fcdbc8"
down_revision = "a83f2c91d6e4"
branch_labels = None
depends_on = None


def upgrade():
    op.drop_index(
        "uq_business_music_one_active",
        table_name="business_music_selections"
    )
    op.drop_index(
        "uq_business_music_one_free_video",
        table_name="business_music_selections"
    )


def downgrade():
    op.create_index(
        "uq_business_music_one_free_video",
        "business_music_selections",
        ["business_id"],
        unique=True,
        postgresql_where="is_free IS TRUE"
    )
    op.create_index(
        "uq_business_music_one_active",
        "business_music_selections",
        ["business_id"],
        unique=True,
        postgresql_where="is_active IS TRUE"
    )
