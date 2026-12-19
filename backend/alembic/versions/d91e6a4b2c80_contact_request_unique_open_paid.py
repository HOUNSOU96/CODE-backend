"""Protection contre les demandes de contact multiples."""

from alembic import op

revision = "d91e6a4b2c80"
down_revision = "c7e4b91a2f60"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        CREATE UNIQUE INDEX IF NOT EXISTS
        uq_contact_request_one_open_or_paid
        ON business_contact_requests (business_id, requester_id)
        WHERE status IN ('pending', 'paid')
    """)


def downgrade():
    op.execute("""
        DROP INDEX IF EXISTS uq_contact_request_one_open_or_paid
    """)
