"""Protection PIN des portefeuilles."""

from alembic import op
import sqlalchemy as sa

revision = "c7e4b91a2f60"
down_revision = "a8d4c91e6b20"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("wallets", sa.Column("pin_hash", sa.String(255), nullable=True))
    op.add_column(
        "wallets",
        sa.Column("pin_failed_attempts", sa.Integer(), nullable=False, server_default="0")
    )
    op.add_column("wallets", sa.Column("pin_locked_until", sa.DateTime(), nullable=True))
    op.add_column("wallets", sa.Column("pin_set_at", sa.DateTime(), nullable=True))


def downgrade():
    op.drop_column("wallets", "pin_set_at")
    op.drop_column("wallets", "pin_locked_until")
    op.drop_column("wallets", "pin_failed_attempts")
    op.drop_column("wallets", "pin_hash")
