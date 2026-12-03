from sqlalchemy import (
    Column, Integer, String, Text, Boolean, DateTime, ForeignKey,
    Float, JSON, UniqueConstraint, CheckConstraint, func
)
from database import Base


class LearningDomain(Base):
    __tablename__ = "learning_domains"

    id = Column(Integer, primary_key=True)
    name = Column(String(200), nullable=False, unique=True)
    slug = Column(String(220), nullable=False, unique=True)
    description = Column(Text)
    is_active = Column(Boolean, default=True, nullable=False)
    created_at = Column(DateTime, server_default=func.now(), nullable=False)


class LearningSubdomain(Base):
    __tablename__ = "learning_subdomains"

    id = Column(Integer, primary_key=True)
    domain_id = Column(Integer, ForeignKey("learning_domains.id", ondelete="CASCADE"), nullable=False, index=True)
    name = Column(String(200), nullable=False)
    slug = Column(String(220), nullable=False)
    description = Column(Text)
    is_active = Column(Boolean, default=True, nullable=False)
    created_at = Column(DateTime, server_default=func.now(), nullable=False)

    __table_args__ = (
        UniqueConstraint("domain_id", "slug", name="uq_learning_subdomain_slug"),
    )


class Learning(Base):
    __tablename__ = "learnings"

    id = Column(Integer, primary_key=True)
    subdomain_id = Column(Integer, ForeignKey("learning_subdomains.id", ondelete="CASCADE"), nullable=False, index=True)
    name = Column(String(250), nullable=False)
    slug = Column(String(270), nullable=False)
    description = Column(Text)
    is_active = Column(Boolean, default=True, nullable=False)
    created_at = Column(DateTime, server_default=func.now(), nullable=False)

    __table_args__ = (
        UniqueConstraint("subdomain_id", "slug", name="uq_learning_slug"),
    )


class TeacherLearningAssignment(Base):
    __tablename__ = "teacher_learning_assignments"

    id = Column(Integer, primary_key=True)
    teacher_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    learning_id = Column(Integer, ForeignKey("learnings.id", ondelete="CASCADE"), nullable=False, index=True)
    assigned_at = Column(DateTime, server_default=func.now(), nullable=False)

    __table_args__ = (
        UniqueConstraint("teacher_id", "learning_id", name="uq_teacher_learning"),
    )


class UniversalQuestion(Base):
    __tablename__ = "universal_questions"

    id = Column(Integer, primary_key=True)
    learning_id = Column(Integer, ForeignKey("learnings.id", ondelete="CASCADE"), nullable=False, index=True)
    question_type = Column(String(50), nullable=False, default="multiple_choice")
    content = Column(JSON, nullable=False)
    choices = Column(JSON)
    correct_answer = Column(JSON, nullable=False)
    explanation = Column(Text)
    difficulty = Column(String(30))
    points = Column(Float, default=1, nullable=False)
    is_active = Column(Boolean, default=True, nullable=False)
    created_by = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"))
    created_at = Column(DateTime, server_default=func.now(), nullable=False)


class UniversalVideo(Base):
    __tablename__ = "universal_videos"

    id = Column(Integer, primary_key=True)
    learning_id = Column(Integer, ForeignKey("learnings.id", ondelete="CASCADE"), nullable=False, index=True)
    title = Column(String(250), nullable=False)
    description = Column(Text)
    video_url = Column(String(1000), nullable=False)
    metadata_json = Column(JSON)
    is_active = Column(Boolean, default=True, nullable=False)
    created_by = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"))
    created_at = Column(DateTime, server_default=func.now(), nullable=False)


class UniversalVideoQuestion(Base):
    __tablename__ = "universal_video_questions"

    id = Column(Integer, primary_key=True)
    video_id = Column(Integer, ForeignKey("universal_videos.id", ondelete="CASCADE"), nullable=False, index=True)
    question_type = Column(String(50), nullable=False, default="multiple_choice")
    content = Column(JSON, nullable=False)
    choices = Column(JSON)
    correct_answer = Column(JSON, nullable=False)
    explanation = Column(Text)
    points = Column(Float, default=1, nullable=False)
    is_active = Column(Boolean, default=True, nullable=False)
    created_by = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"))
    created_at = Column(DateTime, server_default=func.now(), nullable=False)


class UniversalEvaluation(Base):
    __tablename__ = "universal_evaluations"

    id = Column(Integer, primary_key=True)
    learner_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), index=True)
    learning_id = Column(Integer, ForeignKey("learnings.id", ondelete="SET NULL"), index=True)
    title = Column(String(250))
    status = Column(String(30), nullable=False, default="in_progress")
    started_at = Column(DateTime, server_default=func.now(), nullable=False)
    completed_at = Column(DateTime)


class UniversalAnswer(Base):
    __tablename__ = "universal_answers"

    id = Column(Integer, primary_key=True)
    evaluation_id = Column(Integer, ForeignKey("universal_evaluations.id", ondelete="CASCADE"), nullable=False, index=True)
    question_id = Column(Integer, ForeignKey("universal_questions.id", ondelete="SET NULL"))
    video_question_id = Column(Integer, ForeignKey("universal_video_questions.id", ondelete="SET NULL"))
    answer = Column(JSON)
    is_correct = Column(Boolean)
    points_awarded = Column(Float, default=0, nullable=False)
    answered_at = Column(DateTime, server_default=func.now(), nullable=False)

    __table_args__ = (
        CheckConstraint(
            "(question_id IS NOT NULL AND video_question_id IS NULL) OR "
            "(question_id IS NULL AND video_question_id IS NOT NULL)",
            name="ck_universal_answer_one_question"
        ),
    )


class UniversalResult(Base):
    __tablename__ = "universal_results"

    id = Column(Integer, primary_key=True)
    evaluation_id = Column(Integer, ForeignKey("universal_evaluations.id", ondelete="CASCADE"), nullable=False, unique=True)
    learner_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), index=True)
    score = Column(Float, nullable=False, default=0)
    total_points = Column(Float, nullable=False, default=0)
    total_questions = Column(Integer, nullable=False, default=0)
    correct_answers = Column(Integer, nullable=False, default=0)
    details = Column(JSON)
    created_at = Column(DateTime, server_default=func.now(), nullable=False)
