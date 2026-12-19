"""Ajouter la préférence monétaire des utilisateurs."""

from alembic import op
import sqlalchemy as sa

revision = "e6f2a91c7b40"
down_revision = "c4e8b1a9d732"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "users",
        sa.Column(
            "preferred_currency",
            sa.String(length=3),
            nullable=False,
            server_default="XOF",
        ),
    )


def downgrade():
    op.drop_column("users", "preferred_currency")
