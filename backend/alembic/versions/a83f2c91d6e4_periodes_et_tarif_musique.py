"""Périodes musicales et configuration tarifaire."""

from alembic import op
import sqlalchemy as sa

revision = "a83f2c91d6e4"
down_revision = "d7c408d88e3b"
branch_labels = None
depends_on = None


def upgrade():
    # Une même vidéo pourra être sélectionnée plusieurs fois.
    op.drop_constraint(
        "uq_business_music_video",
        "business_music_selections",
        type_="unique"
    )

    # Une seule sélection active par entreprise.
    op.create_index(
        "uq_business_music_one_active",
        "business_music_selections",
        ["business_id"],
        unique=True,
        postgresql_where=sa.text("is_active IS true")
    )

    op.add_column(
        "business_music_selections",
        sa.Column(
            "started_at",
            sa.DateTime(),
            nullable=False,
            server_default=sa.text("CURRENT_TIMESTAMP")
        )
    )

    op.add_column(
        "business_music_selections",
        sa.Column(
            "expires_at",
            sa.DateTime(),
            nullable=False,
            server_default=sa.text("CURRENT_TIMESTAMP")
        )
    )

    op.create_table(
        "boutique_music_pricing",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("amount", sa.Numeric(18, 2), nullable=False),
        sa.Column("updated_by", sa.Integer(), nullable=True),
        sa.Column(
            "updated_at",
            sa.DateTime(),
            nullable=False,
            server_default=sa.text("CURRENT_TIMESTAMP")
        ),
        sa.CheckConstraint(
            "id = 1",
            name="ck_music_pricing_singleton"
        ),
        sa.CheckConstraint(
            "amount > 0",
            name="ck_music_pricing_positive"
        ),
        sa.ForeignKeyConstraint(
            ["updated_by"], ["users.id"], ondelete="SET NULL"
        )
    )

    # Tarif initial : 1 CODE par période de 7 jours.
    op.execute(
        "INSERT INTO boutique_music_pricing (id, amount) VALUES (1, 1.00)"
    )


def downgrade():
    op.drop_table("boutique_music_pricing")

    op.drop_column("business_music_selections", "expires_at")
    op.drop_column("business_music_selections", "started_at")

    op.drop_index(
        "uq_business_music_one_active",
        table_name="business_music_selections"
    )

    op.create_unique_constraint(
        "uq_business_music_video",
        "business_music_selections",
        ["business_id", "video_id"]
    )
