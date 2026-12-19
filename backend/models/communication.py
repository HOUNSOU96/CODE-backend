from datetime import datetime

from sqlalchemy import (
    Column, Integer, String, Text, DateTime, ForeignKey,
    BigInteger, CheckConstraint, UniqueConstraint, Index
)
from database import Base


class CommunicationConversation(Base):
    __tablename__ = "communication_conversations"

    id = Column(Integer, primary_key=True)

    contact_request_id = Column(
        Integer,
        ForeignKey("business_contact_requests.id", ondelete="RESTRICT"),
        nullable=False,
        unique=True,
        index=True,
    )

    business_id = Column(
        Integer,
        ForeignKey("businesses.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )

    client_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )

    business_owner_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )

    status = Column(String(20), nullable=False, default="active")
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)
    updated_at = Column(
        DateTime,
        nullable=False,
        default=datetime.utcnow,
        onupdate=datetime.utcnow,
    )

    __table_args__ = (
        CheckConstraint(
            "status IN ('active', 'closed')",
            name="ck_communication_conversation_status",
        ),
        UniqueConstraint(
            "contact_request_id",
            name="uq_communication_conversation_request",
        ),
    )


class CommunicationMessage(Base):
    __tablename__ = "communication_messages"

    id = Column(Integer, primary_key=True)

    conversation_id = Column(
        Integer,
        ForeignKey("communication_conversations.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )

    sender_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )

    message_type = Column(String(20), nullable=False, default="text")
    content = Column(Text, nullable=True)

    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)
    edited_at = Column(DateTime, nullable=True)
    deleted_at = Column(DateTime, nullable=True)

    __table_args__ = (
        CheckConstraint(
            "message_type IN ('text', 'voice', 'image', 'document', 'system')",
            name="ck_communication_message_type",
        ),
        Index(
            "ix_communication_message_conversation_date",
            "conversation_id",
            "created_at",
        ),
    )


class CommunicationAttachment(Base):
    __tablename__ = "communication_attachments"

    id = Column(Integer, primary_key=True)

    message_id = Column(
        Integer,
        ForeignKey("communication_messages.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )

    storage_provider = Column(String(30), nullable=False, default="cloudinary")
    storage_public_id = Column(String(500), nullable=False)
    resource_type = Column(String(20), nullable=False)
    original_filename = Column(String(255), nullable=False)
    mime_type = Column(String(150), nullable=False)
    file_size = Column(BigInteger, nullable=False)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)

    __table_args__ = (
        CheckConstraint(
            "resource_type IN ('image', 'video', 'raw')",
            name="ck_communication_attachment_resource_type",
        ),
        CheckConstraint(
            "file_size > 0",
            name="ck_communication_attachment_size",
        ),
    )


class CommunicationCall(Base):
    __tablename__ = "communication_calls"

    id = Column(Integer, primary_key=True)

    conversation_id = Column(
        Integer,
        ForeignKey("communication_conversations.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )

    caller_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )

    receiver_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )

    call_type = Column(String(10), nullable=False)
    status = Column(String(20), nullable=False, default="ringing")

    started_at = Column(DateTime, nullable=False, default=datetime.utcnow)
    answered_at = Column(DateTime, nullable=True)
    ended_at = Column(DateTime, nullable=True)

    __table_args__ = (
        CheckConstraint(
            "call_type IN ('audio', 'video')",
            name="ck_communication_call_type",
        ),
        CheckConstraint(
            "status IN ('ringing', 'accepted', 'rejected', 'missed', "
            "'ended', 'cancelled')",
            name="ck_communication_call_status",
        ),
    )
