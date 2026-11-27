from datetime import datetime

from sqlalchemy import (
    Column,
    Integer,
    String,
    DateTime,
    ForeignKey,
    Text,
)

from database import Base


class ProjectMedia(Base):
    __tablename__ = "project_media"

    id = Column(Integer, primary_key=True, index=True)

    project_id = Column(
        Integer,
        ForeignKey("project_ideas.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    media_type = Column(
        String(20),
        nullable=False,
    )

    url = Column(
        Text,
        nullable=False,
    )

    public_id = Column(
        String(255),
        nullable=False,
    )

    caption = Column(
        String(255),
        nullable=True,
    )

    display_order = Column(
        Integer,
        nullable=False,
        default=0,
    )

    created_at = Column(
        DateTime,
        nullable=False,
        default=datetime.utcnow,
    )
