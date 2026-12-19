"""Garantir une sélection musicale par transaction de paiement."""

from alembic import op

revision = "c4e8b1a9d732"
down_revision = "b71c4e9a2d10"
branch_labels = None
depends_on = None


def upgrade():
    op.create_index(
        "uq_business_music_wallet_transaction",
        "business_music_selections",
        ["wallet_transaction_id"],
        unique=True,
    )


def downgrade():
    op.drop_index(
        "uq_business_music_wallet_transaction",
        table_name="business_music_selections",
    )
