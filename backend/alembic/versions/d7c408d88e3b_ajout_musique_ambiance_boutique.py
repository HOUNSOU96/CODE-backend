"""ajout musique ambiance boutique

Revision ID: d7c408d88e3b
Revises: d91e6a4b2c80
"""

from alembic import op
import sqlalchemy as sa

revision = "d7c408d88e3b"
down_revision = "d91e6a4b2c80"
branch_labels = None
depends_on = None


def upgrade():

    op.create_table(
        "boutique_music_videos",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("youtube_video_id", sa.String(30), nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default="true", nullable=False),
        sa.Column("sort_order", sa.Integer(), server_default="0", nullable=False),
        sa.Column("created_by", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.CheckConstraint(
            "length(trim(title)) > 0",
            name="ck_music_video_title"
        ),
        sa.CheckConstraint(
            "length(trim(youtube_video_id)) > 0",
            name="ck_music_video_youtube_id"
        ),
        sa.ForeignKeyConstraint(
            ["created_by"], ["users.id"], ondelete="SET NULL"
        ),
        sa.UniqueConstraint("youtube_video_id")
    )

    op.create_table(
        "business_music_selections",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("business_id", sa.Integer(), nullable=False),
        sa.Column("video_id", sa.Integer(), nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default="true", nullable=False),
        sa.Column("is_free", sa.Boolean(), server_default="false", nullable=False),
        sa.Column("amount_paid", sa.Numeric(18, 2), nullable=False),
        sa.Column("wallet_transaction_id", sa.Integer(), nullable=True),
        sa.Column("selected_by", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),

        sa.CheckConstraint(
            "amount_paid >= 0",
            name="ck_music_selection_amount"
        ),
        sa.CheckConstraint(
            "(is_free IS TRUE AND amount_paid = 0) OR "
            "(is_free IS FALSE AND amount_paid >= 0)",
            name="ck_music_selection_free_amount"
        ),
        sa.ForeignKeyConstraint(
            ["business_id"], ["businesses.id"], ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["video_id"], ["boutique_music_videos.id"], ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["wallet_transaction_id"],
            ["wallet_transactions.id"],
            ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["selected_by"], ["users.id"], ondelete="SET NULL"
        ),
        sa.UniqueConstraint(
            "business_id", "video_id",
            name="uq_business_music_video"
        )
    )

    op.create_index(
        "ix_business_music_active",
        "business_music_selections",
        ["business_id", "is_active"]
    )

    op.create_index(
        "uq_business_music_one_free_video",
        "business_music_selections",
        ["business_id"],
        unique=True,
        postgresql_where=sa.text("is_free IS true")
    )


def downgrade():

    op.drop_index(
        "uq_business_music_one_free_video",
        table_name="business_music_selections"
    )

    op.drop_index(
        "ix_business_music_active",
        table_name="business_music_selections"
    )

    op.drop_table("business_music_selections")
    op.drop_table("boutique_music_videos")
