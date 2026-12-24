"""Create communication tables.

Revision ID: c8f4a2d91b60
Revises: a9d7c3e81b20
"""

from alembic import op
import sqlalchemy as sa


revision = "c8f4a2d91b60"
down_revision = "a9d7c3e81b20"
branch_labels = None
depends_on = None


def upgrade():

    # ============================================================
    # 1. CONVERSATIONS
    # ============================================================

    op.create_table(
        "communication_conversations",

        sa.Column("id", sa.Integer(), nullable=False),

        sa.Column(
            "contact_request_id",
            sa.Integer(),
            nullable=False,
        ),

        sa.Column(
            "business_id",
            sa.Integer(),
            nullable=False,
        ),

        sa.Column(
            "client_id",
            sa.Integer(),
            nullable=False,
        ),

        sa.Column(
            "business_owner_id",
            sa.Integer(),
            nullable=False,
        ),

        sa.Column(
            "status",
            sa.String(length=20),
            nullable=False,
        ),

        sa.Column(
            "created_at",
            sa.DateTime(),
            nullable=False,
        ),

        sa.Column(
            "updated_at",
            sa.DateTime(),
            nullable=False,
        ),

        sa.PrimaryKeyConstraint("id"),

        sa.UniqueConstraint(
            "contact_request_id",
            name="uq_communication_conversation_request",
        ),

        sa.CheckConstraint(
            "status IN ('active', 'closed')",
            name="ck_communication_conversation_status",
        ),

        sa.ForeignKeyConstraint(
            ["contact_request_id"],
            ["business_contact_requests.id"],
            ondelete="RESTRICT",
        ),

        sa.ForeignKeyConstraint(
            ["business_id"],
            ["businesses.id"],
            ondelete="RESTRICT",
        ),

        sa.ForeignKeyConstraint(
            ["client_id"],
            ["users.id"],
            ondelete="RESTRICT",
        ),

        sa.ForeignKeyConstraint(
            ["business_owner_id"],
            ["users.id"],
            ondelete="RESTRICT",
        ),
    )

    op.create_index(
        "ix_communication_conversations_contact_request_id",
        "communication_conversations",
        ["contact_request_id"],
        unique=True,
    )

    op.create_index(
        "ix_communication_conversations_business_id",
        "communication_conversations",
        ["business_id"],
    )

    op.create_index(
        "ix_communication_conversations_client_id",
        "communication_conversations",
        ["client_id"],
    )

    op.create_index(
        "ix_communication_conversations_business_owner_id",
        "communication_conversations",
        ["business_owner_id"],
    )

    # ============================================================
    # 2. MESSAGES
    # ============================================================

    op.create_table(
        "communication_messages",

        sa.Column("id", sa.Integer(), nullable=False),

        sa.Column(
            "conversation_id",
            sa.Integer(),
            nullable=False,
        ),

        sa.Column(
            "sender_id",
            sa.Integer(),
            nullable=False,
        ),

        sa.Column(
            "message_type",
            sa.String(length=20),
            nullable=False,
        ),

        sa.Column(
            "content",
            sa.Text(),
            nullable=True,
        ),

        sa.Column(
            "created_at",
            sa.DateTime(),
            nullable=False,
        ),

        sa.Column(
            "edited_at",
            sa.DateTime(),
            nullable=True,
        ),

        sa.Column(
            "deleted_at",
            sa.DateTime(),
            nullable=True,
        ),

        sa.PrimaryKeyConstraint("id"),

        sa.CheckConstraint(
            "message_type IN "
            "('text', 'voice', 'image', 'document', 'system')",
            name="ck_communication_message_type",
        ),

        sa.ForeignKeyConstraint(
            ["conversation_id"],
            ["communication_conversations.id"],
            ondelete="RESTRICT",
        ),

        sa.ForeignKeyConstraint(
            ["sender_id"],
            ["users.id"],
            ondelete="RESTRICT",
        ),
    )

    op.create_index(
        "ix_communication_messages_conversation_id",
        "communication_messages",
        ["conversation_id"],
    )

    op.create_index(
        "ix_communication_messages_sender_id",
        "communication_messages",
        ["sender_id"],
    )

    op.create_index(
        "ix_communication_message_conversation_date",
        "communication_messages",
        ["conversation_id", "created_at"],
    )

    # ============================================================
    # 3. PIECES JOINTES
    # ============================================================

    op.create_table(
        "communication_attachments",

        sa.Column("id", sa.Integer(), nullable=False),

        sa.Column(
            "message_id",
            sa.Integer(),
            nullable=False,
        ),

        sa.Column(
            "storage_provider",
            sa.String(length=30),
            nullable=False,
        ),

        sa.Column(
            "storage_public_id",
            sa.String(length=500),
            nullable=False,
        ),

        sa.Column(
            "resource_type",
            sa.String(length=20),
            nullable=False,
        ),

        sa.Column(
            "original_filename",
            sa.String(length=255),
            nullable=False,
        ),

        sa.Column(
            "mime_type",
            sa.String(length=150),
            nullable=False,
        ),

        sa.Column(
            "file_size",
            sa.BigInteger(),
            nullable=False,
        ),

        sa.Column(
            "created_at",
            sa.DateTime(),
            nullable=False,
        ),

        sa.PrimaryKeyConstraint("id"),

        sa.CheckConstraint(
            "resource_type IN ('image', 'video', 'raw')",
            name="ck_communication_attachment_resource_type",
        ),

        sa.CheckConstraint(
            "file_size > 0",
            name="ck_communication_attachment_size",
        ),

        sa.ForeignKeyConstraint(
            ["message_id"],
            ["communication_messages.id"],
            ondelete="RESTRICT",
        ),
    )

    op.create_index(
        "ix_communication_attachments_message_id",
        "communication_attachments",
        ["message_id"],
    )

    # ============================================================
    # 4. APPELS AUDIO ET VIDEO
    # ============================================================

    op.create_table(
        "communication_calls",

        sa.Column("id", sa.Integer(), nullable=False),

        sa.Column(
            "conversation_id",
            sa.Integer(),
            nullable=False,
        ),

        sa.Column(
            "caller_id",
            sa.Integer(),
            nullable=False,
        ),

        sa.Column(
            "receiver_id",
            sa.Integer(),
            nullable=False,
        ),

        sa.Column(
            "call_type",
            sa.String(length=10),
            nullable=False,
        ),

        sa.Column(
            "status",
            sa.String(length=20),
            nullable=False,
        ),

        sa.Column(
            "started_at",
            sa.DateTime(),
            nullable=False,
        ),

        sa.Column(
            "answered_at",
            sa.DateTime(),
            nullable=True,
        ),

        sa.Column(
            "ended_at",
            sa.DateTime(),
            nullable=True,
        ),

        sa.PrimaryKeyConstraint("id"),

        sa.CheckConstraint(
            "call_type IN ('audio', 'video')",
            name="ck_communication_call_type",
        ),

        sa.CheckConstraint(
            "status IN "
            "('ringing', 'accepted', 'rejected', "
            "'missed', 'ended', 'cancelled')",
            name="ck_communication_call_status",
        ),

        sa.ForeignKeyConstraint(
            ["conversation_id"],
            ["communication_conversations.id"],
            ondelete="RESTRICT",
        ),

        sa.ForeignKeyConstraint(
            ["caller_id"],
            ["users.id"],
            ondelete="RESTRICT",
        ),

        sa.ForeignKeyConstraint(
            ["receiver_id"],
            ["users.id"],
            ondelete="RESTRICT",
        ),
    )

    op.create_index(
        "ix_communication_calls_conversation_id",
        "communication_calls",
        ["conversation_id"],
    )


def downgrade():

    # Suppression limitée aux quatre tables Communication.
    # L'ordre respecte les dépendances des clés étrangères.

    op.drop_index(
        "ix_communication_calls_conversation_id",
        table_name="communication_calls",
    )

    op.drop_table("communication_calls")

    op.drop_index(
        "ix_communication_attachments_message_id",
        table_name="communication_attachments",
    )

    op.drop_table("communication_attachments")

    op.drop_index(
        "ix_communication_message_conversation_date",
        table_name="communication_messages",
    )

    op.drop_index(
        "ix_communication_messages_sender_id",
        table_name="communication_messages",
    )

    op.drop_index(
        "ix_communication_messages_conversation_id",
        table_name="communication_messages",
    )

    op.drop_table("communication_messages")

    op.drop_index(
        "ix_communication_conversations_business_owner_id",
        table_name="communication_conversations",
    )

    op.drop_index(
        "ix_communication_conversations_client_id",
        table_name="communication_conversations",
    )

    op.drop_index(
        "ix_communication_conversations_business_id",
        table_name="communication_conversations",
    )

    op.drop_index(
        "ix_communication_conversations_contact_request_id",
        table_name="communication_conversations",
    )

    op.drop_table("communication_conversations")
