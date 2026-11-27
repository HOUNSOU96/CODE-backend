from datetime import datetime

from sqlalchemy import Column, String, Integer, Boolean, DateTime, ForeignKey, JSON

from database import Base


class TestEnCours(Base):
    __tablename__ = "tests_en_cours"

    test_id = Column(String(36), primary_key=True, index=True)

    user_id = Column(
        Integer,
        ForeignKey("users.id"),
        nullable=False,
        index=True
    )

    matiere = Column(String(100), nullable=True)
    niveau = Column(String(50), nullable=False)
    serie = Column(String(50), nullable=True)

    niveaux_evalues = Column(JSON, nullable=True)
    exclure_niveau_actuel = Column(Boolean, default=False)

    questions_ids = Column(JSON, nullable=False)
    questions = Column(JSON, nullable=False)

    date = Column(DateTime, default=datetime.utcnow, nullable=False)
