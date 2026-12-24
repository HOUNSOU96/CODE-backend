from datetime import datetime
from typing import Optional, Literal

from pydantic import BaseModel, Field, ConfigDict


class ConversationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    contact_request_id: int
    business_id: int
    client_id: int
    business_owner_id: int
    status: str
    created_at: datetime


class MessageCreate(BaseModel):
    content: str = Field(min_length=1, max_length=10000)


class AttachmentResponse(BaseModel):
    id: int
    url: str
    filename: str
    mime_type: str
    file_size: int


class MessageResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    conversation_id: int
    sender_id: int
    message_type: str
    content: Optional[str] = None
    created_at: datetime
    attachment: Optional[AttachmentResponse] = None


class CallCreate(BaseModel):
    call_type: Literal["audio", "video"]


class CallResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    conversation_id: int
    caller_id: int
    receiver_id: int
    call_type: str
    status: str
    started_at: datetime
    answered_at: Optional[datetime] = None
    ended_at: Optional[datetime] = None
