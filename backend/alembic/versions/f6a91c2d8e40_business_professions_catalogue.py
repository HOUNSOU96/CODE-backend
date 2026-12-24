"""Create official Business professions catalogue.

Revision ID: f6a91c2d8e40
Revises: e6f2a91c7b40
"""

from alembic import op
import sqlalchemy as sa


revision = "f6a91c2d8e40"
down_revision = "e6f2a91c7b40"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "business_professions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(length=150), nullable=False),
        sa.Column("normalized_name", sa.String(length=150), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column(
            "is_active",
            sa.Boolean(),
            nullable=False,
            server_default=sa.true(),
        ),
        sa.Column(
            "created_at",
            sa.DateTime(),
            nullable=False,
            server_default=sa.func.now(),
        ),
    )

    op.create_index(
        "ix_business_professions_normalized_name",
        "business_professions",
        ["normalized_name"],
        unique=True,
    )

    op.add_column(
        "businesses",
        sa.Column("profession_id", sa.Integer(), nullable=True),
    )

    op.create_index(
        "ix_businesses_profession_id",
        "businesses",
        ["profession_id"],
        unique=False,
    )

    op.create_foreign_key(
        "fk_businesses_profession_id",
        "businesses",
        "business_professions",
        ["profession_id"],
        ["id"],
        ondelete="RESTRICT",
    )

    # Reprendre les anciens métiers sans supprimer ni modifier
    # les valeurs historiques de businesses.profession.
    op.execute(sa.text("""
        INSERT INTO business_professions
            (name, normalized_name, is_active, created_at)
        SELECT
            MIN(BTRIM(profession)),
            LOWER(BTRIM(profession)),
            TRUE,
            NOW()
        FROM businesses
        WHERE profession IS NOT NULL
          AND BTRIM(profession) <> ''
        GROUP BY LOWER(BTRIM(profession))
    """))

    # Associer chaque entreprise à son entrée de catalogue.
    op.execute(sa.text("""
        UPDATE businesses AS b
        SET profession_id = p.id
        FROM business_professions AS p
        WHERE LOWER(BTRIM(b.profession)) = p.normalized_name
    """))


def downgrade():
    op.drop_constraint(
        "fk_businesses_profession_id",
        "businesses",
        type_="foreignkey",
    )
    op.drop_index(
        "ix_businesses_profession_id",
        table_name="businesses",
    )
    op.drop_column("businesses", "profession_id")

    op.drop_index(
        "ix_business_professions_normalized_name",
        table_name="business_professions",
    )
    op.drop_table("business_professions")
