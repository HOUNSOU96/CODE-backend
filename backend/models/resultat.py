from datetime import datetime

from sqlalchemy import (
    Column,
    Integer,
    String,
    Float,
    DateTime,
    ForeignKey,
    JSON
)

from database import Base


class Resultat(Base):
    __tablename__ = "resultats"

    id = Column(Integer, primary_key=True, index=True)

    user_id = Column(
        Integer,
        ForeignKey("users.id"),
        nullable=True,
        index=True
    )

    test_id = Column(String(36), nullable=True, index=True)

    matiere = Column(String(100), nullable=True)
    niveau = Column(String(50), nullable=False)
    serie = Column(String(50), nullable=True)

    note = Column(Integer, nullable=False)
    note_exacte = Column(Float, nullable=True)
    mention = Column(String(50), nullable=False)

    nombre_questions = Column(Integer, nullable=True)
    nombre_correctes = Column(Integer, nullable=True)
    nombre_erreurs = Column(Integer, nullable=True)
    nombre_reponses_recues = Column(Integer, nullable=True)

    questions_sans_reponse = Column(JSON, nullable=True)
    notions_non_acquises = Column(JSON, nullable=True)
    questions_remediation = Column(JSON, nullable=True)

    date = Column(DateTime, default=datetime.utcnow, nullable=False)
