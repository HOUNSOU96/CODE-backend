from typing import Any, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from database import get_db
from dependencies import get_current_user
from models.user import User
from models.universal_learning import (
    LearningDomain,
    LearningSubdomain,
    Learning,
    TeacherLearningAssignment,
    UniversalQuestion,
    UniversalVideo,
    UniversalVideoQuestion,
)

router = APIRouter(prefix="/api/universal", tags=["Moteur universel"])


class DomainInput(BaseModel):
    name: str
    slug: str
    description: Optional[str] = None


class SubdomainInput(DomainInput):
    domain_id: int


class LearningInput(DomainInput):
    subdomain_id: int


class AssignmentInput(BaseModel):
    teacher_id: int
    learning_id: int


class QuestionInput(BaseModel):
    learning_id: int
    question_type: str = "multiple_choice"
    content: Any
    choices: Optional[Any] = None
    correct_answer: Any
    explanation: Optional[str] = None
    difficulty: Optional[str] = None
    points: float = Field(default=1, gt=0)


class VideoInput(BaseModel):
    learning_id: int
    title: str
    description: Optional[str] = None
    video_url: str
    metadata_json: Optional[dict] = None


class VideoQuestionInput(BaseModel):
    question_type: str = "multiple_choice"
    content: Any
    choices: Optional[Any] = None
    correct_answer: Any
    explanation: Optional[str] = None
    points: float = Field(default=1, gt=0)


def verifier_compte(user):
    if not user.is_active or user.is_blocked:
        raise HTTPException(403, "Compte non autorisé.")


def admin_obligatoire(user=Depends(get_current_user)):
    verifier_compte(user)
    if not user.is_admin:
        raise HTTPException(403, "Action réservée à l'administrateur.")
    return user


def verifier_affectation(db, user, learning_id):
    verifier_compte(user)

    if user.is_admin:
        return

    if not user.enseignant or not user.enseignant_actif:
        raise HTTPException(403, "Accès réservé aux enseignants actifs.")

    affectation = db.query(TeacherLearningAssignment).filter_by(
        teacher_id=user.id,
        learning_id=learning_id
    ).first()

    if not affectation:
        raise HTTPException(403, "Apprentissage non affecté à cet enseignant.")


@router.get("/domains")
def lister_domaines(
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user)
):
    verifier_compte(user)
    return db.query(LearningDomain).filter_by(
        is_active=True
    ).order_by(LearningDomain.name).all()


@router.post("/domains")
def creer_domaine(
    data: DomainInput,
    db: Session = Depends(get_db),
    user: User = Depends(admin_obligatoire)
):
    exists = db.query(LearningDomain).filter(
        (LearningDomain.name == data.name) |
        (LearningDomain.slug == data.slug)
    ).first()

    if exists:
        raise HTTPException(409, "Ce domaine existe déjà.")

    item = LearningDomain(**data.model_dump())
    db.add(item)
    db.commit()
    db.refresh(item)
    return item


@router.post("/subdomains")
def creer_sous_domaine(
    data: SubdomainInput,
    db: Session = Depends(get_db),
    user: User = Depends(admin_obligatoire)
):
    parent = db.query(LearningDomain).filter_by(
        id=data.domain_id,
        is_active=True
    ).first()

    if not parent:
        raise HTTPException(404, "Domaine introuvable.")

    item = LearningSubdomain(**data.model_dump())
    db.add(item)
    db.commit()
    db.refresh(item)
    return item


@router.post("/learnings")
def creer_apprentissage(
    data: LearningInput,
    db: Session = Depends(get_db),
    user: User = Depends(admin_obligatoire)
):
    parent = db.query(LearningSubdomain).filter_by(
        id=data.subdomain_id,
        is_active=True
    ).first()

    if not parent:
        raise HTTPException(404, "Sous-domaine introuvable.")

    item = Learning(**data.model_dump())
    db.add(item)
    db.commit()
    db.refresh(item)
    return item


@router.get("/learnings")
def lister_apprentissages(
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user)
):
    verifier_compte(user)

    query = db.query(Learning).filter_by(is_active=True)

    if not user.is_admin:
        if not user.enseignant or not user.enseignant_actif:
            return []

        ids = db.query(
            TeacherLearningAssignment.learning_id
        ).filter_by(teacher_id=user.id).subquery()

        query = query.filter(Learning.id.in_(ids))

    return query.order_by(Learning.name).all()


@router.post("/assignments")
def affecter_enseignant(
    data: AssignmentInput,
    db: Session = Depends(get_db),
    user: User = Depends(admin_obligatoire)
):
    teacher = db.query(User).filter_by(
        id=data.teacher_id,
        enseignant=True,
        enseignant_actif=True
    ).first()

    learning = db.query(Learning).filter_by(
        id=data.learning_id,
        is_active=True
    ).first()

    if not teacher:
        raise HTTPException(404, "Enseignant actif introuvable.")

    if not learning:
        raise HTTPException(404, "Apprentissage introuvable.")

    existing = db.query(TeacherLearningAssignment).filter_by(
        teacher_id=data.teacher_id,
        learning_id=data.learning_id
    ).first()

    if existing:
        raise HTTPException(409, "Affectation déjà existante.")

    item = TeacherLearningAssignment(**data.model_dump())
    db.add(item)
    db.commit()
    db.refresh(item)
    return item


@router.post("/questions")
def creer_question(
    data: QuestionInput,
    db: Session = Depends(get_db),
    user: User = Depends(admin_obligatoire)
):
    learning = db.query(Learning).filter_by(
        id=data.learning_id
    ).first()

    if not learning:
        raise HTTPException(404, "Apprentissage introuvable.")

    item = UniversalQuestion(
        **data.model_dump(),
        created_by=user.id
    )

    db.add(item)
    db.commit()
    db.refresh(item)
    return item


@router.get("/questions/{learning_id}")
def lister_questions(
    learning_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user)
):
    verifier_affectation(db, user, learning_id)

    return db.query(UniversalQuestion).filter_by(
        learning_id=learning_id,
        is_active=True
    ).all()


@router.post("/videos")
def creer_video(
    data: VideoInput,
    db: Session = Depends(get_db),
    user: User = Depends(admin_obligatoire)
):
    learning = db.query(Learning).filter_by(
        id=data.learning_id
    ).first()

    if not learning:
        raise HTTPException(404, "Apprentissage introuvable.")

    item = UniversalVideo(
        **data.model_dump(),
        created_by=user.id
    )

    db.add(item)
    db.commit()
    db.refresh(item)
    return item


@router.get("/videos/{learning_id}")
def lister_videos(
    learning_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user)
):
    verifier_affectation(db, user, learning_id)

    return db.query(UniversalVideo).filter_by(
        learning_id=learning_id,
        is_active=True
    ).all()


@router.post("/videos/{video_id}/questions")
def creer_question_video(
    video_id: int,
    data: VideoQuestionInput,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user)
):
    verifier_compte(user)

    video = db.query(UniversalVideo).filter_by(
        id=video_id,
        is_active=True
    ).first()

    if not video:
        raise HTTPException(404, "Vidéo introuvable ou inactive.")

    verifier_affectation(db, user, video.learning_id)

    item = UniversalVideoQuestion(
        **data.model_dump(),
        video_id=video_id,
        created_by=user.id
    )

    db.add(item)
    db.commit()
    db.refresh(item)
    return item


# CRUD QUESTIONS VIDEO ENSEIGNANTS

def obtenir_question_video(db, question_id):
    question = db.query(UniversalVideoQuestion).filter_by(
        id=question_id
    ).first()

    if not question:
        raise HTTPException(404, "Question vidéo introuvable.")

    video = db.query(UniversalVideo).filter_by(
        id=question.video_id
    ).first()

    if not video:
        raise HTTPException(404, "Vidéo associée introuvable.")

    return question, video


def verifier_droit_question_video(db, user, question, video):
    verifier_compte(user)

    if user.is_admin:
        return

    verifier_affectation(db, user, video.learning_id)

    if question.created_by != user.id:
        raise HTTPException(
            403,
            "Vous ne pouvez modifier que vos propres questions vidéo."
        )


@router.get("/videos/{video_id}/questions")
def lister_questions_video(
    video_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user)
):
    verifier_compte(user)

    video = db.query(UniversalVideo).filter_by(
        id=video_id,
        is_active=True
    ).first()

    if not video:
        raise HTTPException(404, "Vidéo introuvable.")

    query = db.query(UniversalVideoQuestion).filter_by(
        video_id=video_id
    )

    if user.is_admin:
        return query.order_by(UniversalVideoQuestion.id).all()

    if user.enseignant and user.enseignant_actif:
        verifier_affectation(db, user, video.learning_id)
        return query.order_by(UniversalVideoQuestion.id).all()

    return query.filter_by(
        is_active=True
    ).order_by(UniversalVideoQuestion.id).all()


@router.put("/video-questions/{question_id}")
def modifier_question_video(
    question_id: int,
    data: VideoQuestionInput,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user)
):
    question, video = obtenir_question_video(db, question_id)

    verifier_droit_question_video(
        db, user, question, video
    )

    if not video.is_active or not question.is_active:
        raise HTTPException(
            409,
            "Impossible de modifier une question ou vidéo inactive."
        )

    for key, value in data.model_dump().items():
        setattr(question, key, value)

    db.commit()
    db.refresh(question)
    return question


@router.patch("/video-questions/{question_id}/deactivate")
def desactiver_question_video(
    question_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user)
):
    question, video = obtenir_question_video(db, question_id)

    verifier_droit_question_video(
        db, user, question, video
    )

    question.is_active = False

    db.commit()
    db.refresh(question)

    return {
        "message": "Question vidéo désactivée.",
        "question_id": question.id,
        "is_active": question.is_active
    }


@router.patch("/video-questions/{question_id}/activate")
def reactiver_question_video(
    question_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user)
):
    question, video = obtenir_question_video(db, question_id)

    verifier_droit_question_video(
        db, user, question, video
    )

    if not video.is_active:
        raise HTTPException(409, "La vidéo est inactive.")

    question.is_active = True

    db.commit()
    db.refresh(question)

    return {
        "message": "Question vidéo réactivée.",
        "question_id": question.id,
        "is_active": question.is_active
    }


@router.get("/video-questions")
def lister_toutes_questions_video(
    db: Session = Depends(get_db),
    user: User = Depends(admin_obligatoire)
):
    return db.query(UniversalVideoQuestion).order_by(
        UniversalVideoQuestion.created_at.desc()
    ).all()
