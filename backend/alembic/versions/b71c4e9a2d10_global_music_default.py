"""Configuration globale de la musique gratuite Boutique."""

from alembic import op
import sqlalchemy as sa

revision = "b71c4e9a2d10"
down_revision = "ad0366fcdbc8"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "boutique_music_settings",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "default_video_id",
            sa.Integer(),
            sa.ForeignKey(
                "boutique_music_videos.id",
                ondelete="RESTRICT"
            ),
            nullable=True,
        ),
        sa.Column(
            "updated_by",
            sa.Integer(),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.CheckConstraint("id = 1", name="ck_music_settings_singleton"),
    )


def downgrade():
    op.drop_table("boutique_music_settings")
