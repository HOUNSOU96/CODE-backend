from datetime import datetime
from typing import List, Optional

import os
import json
import logging
from io import BytesIO
from uuid import uuid4

import cloudinary
import cloudinary.uploader

from fastapi import (
    APIRouter, Depends, HTTPException, status,
    File, Form, UploadFile
)
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from database import get_db
from dependencies import get_current_user
from models.user import User
from models.project_idea import ProjectIdea
from models.project_media import ProjectMedia


logger = logging.getLogger(__name__)


# ==========================================================
# ROUTER
# ==========================================================

router = APIRouter(
    prefix="/api/projets",
    tags=["Projets"]
)


# ==========================================================
# SCHÉMAS PYDANTIC
# ==========================================================

class ProjectIdeaCreate(BaseModel):
    """
    Données envoyées par une personne qui souhaite
    soumettre une idée à CODE.
    """

    nom: str = Field(..., min_length=1, max_length=100)
    prenom: str = Field(..., min_length=1, max_length=100)

    email: str = Field(..., min_length=3, max_length=255)
    telephone: str = Field(..., min_length=1, max_length=50)

    pays: str = Field(..., min_length=1, max_length=100)

    titre: str = Field(..., min_length=1, max_length=255)

    description: str = Field(..., min_length=1)

    # ------------------------------------------------------
    # Problème / Solution / Vision / Impact
    # ------------------------------------------------------

    probleme: Optional[str] = None

    solution: Optional[str] = None

    vision: Optional[str] = None

    impact: Optional[str] = None

    categorie: Optional[str] = Field(
        default=None,
        max_length=100
    )

    consentement_publication: bool = False
    declaration_droits: bool = False


class ProjectMediaPublic(BaseModel):
    id: int
    media_type: str
    url: str
    caption: Optional[str] = None
    display_order: int


class ProjectIdeaPublic(BaseModel):
    """
    Informations publiques d'une idée publiée.

    Les coordonnées privées du déposant ne sont jamais
    exposées dans ce schéma.
    """

    id: int

    nom: str
    prenom: str
    pays: str

    titre: str
    description: str

    probleme: Optional[str]
    solution: Optional[str]
    vision: Optional[str]
    impact: Optional[str]

    categorie: Optional[str]

    date_publication: Optional[datetime]
    medias: List[ProjectMediaPublic] = Field(default_factory=list)


class ProjectIdeaAdmin(BaseModel):
    """
    Informations complètes destinées à l'administration CODE.
    """

    model_config = ConfigDict(from_attributes=True)

    id: int

    nom: str
    prenom: str

    email: str
    telephone: str
    pays: str

    titre: str
    description: str

    probleme: Optional[str]
    solution: Optional[str]
    vision: Optional[str]
    impact: Optional[str]

    categorie: Optional[str]

    statut: str

    consentement_publication: bool
    declaration_droits: bool

    date_soumission: datetime
    date_examen: Optional[datetime]
    date_publication: Optional[datetime]

    medias: List[ProjectMediaPublic] = Field(default_factory=list)


class ProjectStatusUpdate(BaseModel):
    statut: str


# ==========================================================
# FONCTION UTILITAIRE
# ==========================================================

STATUTS_AUTORISES = {
    "pending",
    "reviewing",
    "accepted",
    "rejected",
    "published",
}


def verifier_admin(current_user: User):
    """
    Vérifie que l'utilisateur connecté est administrateur.
    """

    if not current_user.is_admin:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Accès réservé aux administrateurs"
        )


def obtenir_medias_publics(db: Session, project_id: int):
    medias = (
        db.query(ProjectMedia)
        .filter(ProjectMedia.project_id == project_id)
        .order_by(ProjectMedia.display_order.asc(), ProjectMedia.id.asc())
        .all()
    )

    return [
        ProjectMediaPublic(
            id=media.id,
            media_type=media.media_type,
            url=media.url,
            caption=media.caption,
            display_order=media.display_order,
        )
        for media in medias
    ]


# ==========================================================
# SOUMISSION D'UNE IDÉE
# ==========================================================

@router.post(
    "/soumettre",
    status_code=status.HTTP_201_CREATED
)
def soumettre_projet(
    project_data: ProjectIdeaCreate,
    db: Session = Depends(get_db)
):
    """
    Permet à une personne de soumettre une idée à CODE.

    L'idée est enregistrée avec le statut 'pending'.

    Les deux déclarations sont obligatoires.
    """

    # ------------------------------------------------------
    # Vérification du consentement
    # ------------------------------------------------------

    if not project_data.consentement_publication:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                "Vous devez autoriser CODE à publier votre idée "
                "après examen."
            )
        )

    if not project_data.declaration_droits:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                "Vous devez accepter la déclaration relative "
                "à l'exploitation libre de l'idée."
            )
        )

    # ------------------------------------------------------
    # Création
    # ------------------------------------------------------

    nouvelle_idee = ProjectIdea(
        nom=project_data.nom.strip(),
        prenom=project_data.prenom.strip(),

        email=project_data.email.strip(),
        telephone=project_data.telephone.strip(),
        pays=project_data.pays.strip(),

        titre=project_data.titre.strip(),
        description=project_data.description.strip(),

        # --------------------------------------------------
        # PROBLÈME
        # --------------------------------------------------

        probleme=(
            project_data.probleme.strip()
            if project_data.probleme
            else None
        ),

        # --------------------------------------------------
        # SOLUTION
        # --------------------------------------------------

        solution=(
            project_data.solution.strip()
            if project_data.solution
            else None
        ),

        # --------------------------------------------------
        # VISION
        # --------------------------------------------------

        vision=(
            project_data.vision.strip()
            if project_data.vision
            else None
        ),

        # --------------------------------------------------
        # IMPACT
        # --------------------------------------------------

        impact=(
            project_data.impact.strip()
            if project_data.impact
            else None
        ),

        # --------------------------------------------------
        # CATÉGORIE
        # --------------------------------------------------

        categorie=(
            project_data.categorie.strip()
            if project_data.categorie
            else None
        ),

        statut="pending",

        consentement_publication=True,
        declaration_droits=True,

        date_soumission=datetime.utcnow()
    )

    db.add(nouvelle_idee)
    db.commit()
    db.refresh(nouvelle_idee)

    return {
        "message": (
            "Votre idée a bien été soumise à l'équipe CODE "
            "pour examen."
        ),
        "id": nouvelle_idee.id,
        "statut": nouvelle_idee.statut
    }



# ==========================================================
# SOUMISSION D'UN PROJET AVEC IMAGES ET VIDÉOS
# ==========================================================

@router.post(
    "/soumettre-multimedia",
    status_code=status.HTTP_201_CREATED
)
async def soumettre_projet_multimedia(
    nom: str = Form(...),
    prenom: str = Form(...),
    email: str = Form(...),
    telephone: str = Form(...),
    pays: str = Form(...),
    titre: str = Form(...),
    description: str = Form(...),
    probleme: Optional[str] = Form(None),
    solution: Optional[str] = Form(None),
    vision: Optional[str] = Form(None),
    impact: Optional[str] = Form(None),
    categorie: Optional[str] = Form(None),
    consentement_publication: bool = Form(...),
    declaration_droits: bool = Form(...),
    medias: List[UploadFile] = File(...),
    db: Session = Depends(get_db),
):
    if not consentement_publication:
        raise HTTPException(
            status_code=400,
            detail="Vous devez autoriser CODE à publier votre idée après examen."
        )

    if not declaration_droits:
        raise HTTPException(
            status_code=400,
            detail="Vous devez accepter la déclaration relative à l'exploitation libre de l'idée."
        )

    if not medias or len(medias) > 5:
        raise HTTPException(
            status_code=400,
            detail="Vous devez joindre entre 1 et 5 fichiers."
        )

    cloud_name = os.getenv("CLOUDINARY_CLOUD_NAME")
    api_key = os.getenv("CLOUDINARY_API_KEY")
    api_secret = os.getenv("CLOUDINARY_API_SECRET")

    if not all([cloud_name, api_key, api_secret]):
        raise HTTPException(
            status_code=503,
            detail="Le service de stockage des médias n'est pas configuré."
        )

    cloudinary.config(
        cloud_name=cloud_name,
        api_key=api_key,
        api_secret=api_secret,
        secure=True,
    )

    types_autorises = {
        "image/jpeg": ("image", 8 * 1024 * 1024),
        "image/png": ("image", 8 * 1024 * 1024),
        "image/webp": ("image", 8 * 1024 * 1024),
        "image/gif": ("image", 8 * 1024 * 1024),
        "video/mp4": ("video", 50 * 1024 * 1024),
        "video/webm": ("video", 50 * 1024 * 1024),
        "video/quicktime": ("video", 50 * 1024 * 1024),
    }

    nouvelle_idee = ProjectIdea(
        nom=nom.strip(),
        prenom=prenom.strip(),
        email=email.strip(),
        telephone=telephone.strip(),
        pays=pays.strip(),
        titre=titre.strip(),
        description=description.strip(),
        probleme=probleme.strip() if probleme and probleme.strip() else None,
        solution=solution.strip() if solution and solution.strip() else None,
        vision=vision.strip() if vision and vision.strip() else None,
        impact=impact.strip() if impact and impact.strip() else None,
        categorie=categorie.strip() if categorie and categorie.strip() else None,
        statut="pending",
        consentement_publication=True,
        declaration_droits=True,
        date_soumission=datetime.utcnow(),
    )

    ressources_televersees = []

    try:
        db.add(nouvelle_idee)
        db.flush()

        for ordre, fichier in enumerate(medias):
            configuration = types_autorises.get(fichier.content_type or "")

            if not configuration:
                raise HTTPException(
                    status_code=400,
                    detail=f"Format non accepté : {fichier.filename}"
                )

            type_ressource, taille_max = configuration
            # Lire au maximum la limite autorisée + 1 octet.
            contenu = await fichier.read(taille_max + 1)

            if len(contenu) > taille_max:
                limite = "8 Mo" if type_ressource == "image" else "50 Mo"
                raise HTTPException(
                    status_code=413,
                    detail=f"{fichier.filename} dépasse la limite de {limite}."
                )

            if not contenu:
                raise HTTPException(
                    status_code=400,
                    detail=f"Le fichier {fichier.filename} est vide."
                )

            public_id = f"CODE/projets/{uuid4().hex}"

            resultat = cloudinary.uploader.upload(
                BytesIO(contenu),
                public_id=public_id,
                resource_type=type_ressource,
                overwrite=False,
                invalidate=True,
            )

            vrai_public_id = resultat.get("public_id") or public_id
            url = resultat.get("secure_url")

            # Enregistrer immédiatement la ressource pour permettre
            # son nettoyage si la réponse Cloudinary est incomplète.
            ressources_televersees.append(
                (vrai_public_id, type_ressource)
            )

            if not resultat.get("public_id") or not url:
                raise RuntimeError(
                    "Cloudinary n'a pas retourné les informations du média."
                )

            db.add(ProjectMedia(
                project_id=nouvelle_idee.id,
                media_type=type_ressource,
                url=url,
                public_id=vrai_public_id,
                caption=None,
                display_order=ordre,
            ))

        db.commit()
        db.refresh(nouvelle_idee)

        return {
            "message": "Votre projet et ses médias ont été soumis à l'équipe CODE pour examen.",
            "id": nouvelle_idee.id,
            "statut": nouvelle_idee.statut,
            "nombre_medias": len(ressources_televersees),
        }

    except HTTPException:
        db.rollback()
        for public_id, resource_type in ressources_televersees:
            try:
                cloudinary.uploader.destroy(
                    public_id,
                    resource_type=resource_type,
                    invalidate=True,
                )
            except Exception:
                logger.exception(
                    "Échec du nettoyage Cloudinary pour %s",
                    public_id
                )
        raise

    except Exception as exc:
        db.rollback()
        for public_id, resource_type in ressources_televersees:
            try:
                cloudinary.uploader.destroy(
                    public_id,
                    resource_type=resource_type,
                    invalidate=True,
                )
            except Exception:
                logger.exception(
                    "Échec du nettoyage Cloudinary pour %s",
                    public_id
                )

        raise HTTPException(
            status_code=500,
            detail="Une erreur est survenue pendant l'enregistrement du projet multimédia."
        ) from exc


# ==========================================================
# PROJETS PUBLIÉS — PUBLIC

# ==========================================================

@router.get(
    "",
    response_model=List[ProjectIdeaPublic]
)
def get_projets_publics(
    db: Session = Depends(get_db)
):
    """
    Retourne uniquement les idées publiées.

    Les coordonnées privées du déposant ne sont jamais
    retournées ici.
    """

    projets = (
        db.query(ProjectIdea)
        .filter(
            ProjectIdea.statut == "published"
        )
        .order_by(
            ProjectIdea.date_publication.desc(),
            ProjectIdea.id.desc()
        )
        .all()
    )

    return [
        ProjectIdeaPublic(
            id=projet.id,

            nom=projet.nom,
            prenom=projet.prenom,
            pays=projet.pays,

            titre=projet.titre,
            description=projet.description,

            probleme=projet.probleme,
            solution=projet.solution,
            vision=projet.vision,
            impact=projet.impact,

            categorie=projet.categorie,

            date_publication=projet.date_publication,
            medias=obtenir_medias_publics(db, projet.id),
        )
        for projet in projets
    ]


# ==========================================================
# ADMIN — LISTE DE TOUTES LES IDÉES
# ==========================================================

@router.get(
    "/admin/toutes",
    response_model=List[ProjectIdeaAdmin]
)
def get_toutes_les_idees(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """
    Retourne toutes les idées à l'administration CODE.
    """

    verifier_admin(current_user)

    projets = (
        db.query(ProjectIdea)
        .order_by(
            ProjectIdea.date_soumission.desc(),
            ProjectIdea.id.desc()
        )
        .all()
    )

    return [
        ProjectIdeaAdmin(
            **{
                field: getattr(projet, field)
                for field in ProjectIdeaAdmin.model_fields
                if field != "medias"
            },
            medias=obtenir_medias_publics(db, projet.id),
        )
        for projet in projets
    ]


# ==========================================================
# ADMIN — CONSULTER UNE IDÉE
# ==========================================================

@router.get(
    "/admin/idee/{project_id}",
    response_model=ProjectIdeaAdmin
)
def get_idee_admin(
    project_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """
    Retourne les informations complètes d'une idée
    à l'administrateur.
    """

    verifier_admin(current_user)

    projet = (
        db.query(ProjectIdea)
        .filter(ProjectIdea.id == project_id)
        .first()
    )

    if not projet:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Idée introuvable"
        )

    return ProjectIdeaAdmin(
        **{
            field: getattr(projet, field)
            for field in ProjectIdeaAdmin.model_fields
            if field != "medias"
        },
        medias=obtenir_medias_publics(db, projet.id),
    )


# ==========================================================
# ADMIN — EXAMINER
# ==========================================================

@router.put(
    "/admin/{project_id}/examiner"
)
def examiner_projet(
    project_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """
    Place une idée en cours d'examen.
    """

    verifier_admin(current_user)

    projet = (
        db.query(ProjectIdea)
        .filter(ProjectIdea.id == project_id)
        .first()
    )

    if not projet:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Idée introuvable"
        )

    if projet.statut != "pending":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                "Cette idée ne peut plus être placée "
                "en attente d'examen."
            )
        )

    projet.statut = "reviewing"
    projet.date_examen = datetime.utcnow()

    db.commit()
    db.refresh(projet)

    return {
        "message": "Idée placée en cours d'examen.",
        "id": projet.id,
        "statut": projet.statut
    }


# ==========================================================
# ADMIN — ACCEPTER
# ==========================================================

@router.put(
    "/admin/{project_id}/accepter"
)
def accepter_projet(
    project_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """
    Accepte une idée après examen.

    L'idée n'est pas encore publique.
    """

    verifier_admin(current_user)

    projet = (
        db.query(ProjectIdea)
        .filter(ProjectIdea.id == project_id)
        .first()
    )

    if not projet:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Idée introuvable"
        )

    if projet.statut not in {"pending", "reviewing"}:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                "Cette idée ne peut pas être acceptée "
                "dans son état actuel."
            )
        )

    if not projet.consentement_publication:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Le consentement de publication est absent."
        )

    if not projet.declaration_droits:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                "La déclaration relative aux droits est absente."
            )
        )

    projet.statut = "accepted"

    if not projet.date_examen:
        projet.date_examen = datetime.utcnow()

    db.commit()
    db.refresh(projet)

    return {
        "message": "Idée acceptée.",
        "id": projet.id,
        "statut": projet.statut
    }


# ==========================================================
# ADMIN — REFUSER
# ==========================================================

@router.put(
    "/admin/{project_id}/refuser"
)
def refuser_projet(
    project_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """
    Refuse une idée.
    """

    verifier_admin(current_user)

    projet = (
        db.query(ProjectIdea)
        .filter(ProjectIdea.id == project_id)
        .first()
    )

    if not projet:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Idée introuvable"
        )

    projet.statut = "rejected"

    if not projet.date_examen:
        projet.date_examen = datetime.utcnow()

    db.commit()
    db.refresh(projet)

    return {
        "message": "Idée refusée.",
        "id": projet.id,
        "statut": projet.statut
    }


# ==========================================================
# ADMIN — PUBLIER
# ==========================================================

@router.put(
    "/admin/{project_id}/publier"
)
def publier_projet(
    project_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """
    Rend une idée acceptée publiquement visible.
    """

    verifier_admin(current_user)

    projet = (
        db.query(ProjectIdea)
        .filter(ProjectIdea.id == project_id)
        .first()
    )

    if not projet:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Idée introuvable"
        )

    if projet.statut != "accepted":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                "Seule une idée acceptée peut être publiée."
            )
        )

    if not projet.consentement_publication:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Le consentement de publication est absent."
        )

    if not projet.declaration_droits:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                "La déclaration relative aux droits est absente."
            )
        )

    projet.statut = "published"
    projet.date_publication = datetime.utcnow()

    db.commit()
    db.refresh(projet)

    return {
        "message": "Idée publiée avec succès.",
        "id": projet.id,
        "statut": projet.statut,
        "date_publication": (
            projet.date_publication.isoformat()
            if projet.date_publication
            else None
        )
    }


# ==========================================================
# ADMIN — SUPPRIMER
# ==========================================================

@router.delete(
    "/admin/{project_id}"
)
def supprimer_projet(
    project_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """
    Supprime définitivement une idée.
    """

    verifier_admin(current_user)

    projet = (
        db.query(ProjectIdea)
        .filter(ProjectIdea.id == project_id)
        .first()
    )

    if not projet:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Idée introuvable"
        )

    medias_associes = (
        db.query(ProjectMedia)
        .filter(ProjectMedia.project_id == project_id)
        .all()
    )

    # Capturer les identifiants avant la suppression SQL.
    ressources_a_supprimer = [
        (media.public_id, media.media_type)
        for media in medias_associes
    ]

    for media in medias_associes:
        db.delete(media)

    db.delete(projet)
    db.commit()

    # Configuration Cloudinary avant le nettoyage des fichiers distants.
    cloudinary.config(
        cloud_name=os.getenv("CLOUDINARY_CLOUD_NAME"),
        api_key=os.getenv("CLOUDINARY_API_KEY"),
        api_secret=os.getenv("CLOUDINARY_API_SECRET"),
        secure=True,
    )

    # Nettoyage Cloudinary après validation de la suppression en base.
    for public_id, resource_type in ressources_a_supprimer:
        try:
            cloudinary.uploader.destroy(
                public_id,
                resource_type=resource_type,
                invalidate=True,
            )
        except Exception:
            logger.exception(
                "Échec de la suppression Cloudinary pour %s",
                public_id
            )

    return {
        "message": "Idée supprimée définitivement.",
        "id": project_id
    }


# ==========================================================


# ==========================================================
# ADMIN — OUTILS DE GESTION DES MÉDIAS
# ==========================================================

def configurer_cloudinary_admin():
    cloud_name = os.getenv("CLOUDINARY_CLOUD_NAME")
    api_key = os.getenv("CLOUDINARY_API_KEY")
    api_secret = os.getenv("CLOUDINARY_API_SECRET")

    if not all([cloud_name, api_key, api_secret]):
        raise HTTPException(
            status_code=503,
            detail="Le stockage des médias n'est pas configuré."
        )

    cloudinary.config(
        cloud_name=cloud_name,
        api_key=api_key,
        api_secret=api_secret,
        secure=True,
    )


async def televerser_medias_admin(fichiers, project_id):
    types_autorises = {
        "image/jpeg": ("image", 8 * 1024 * 1024),
        "image/png": ("image", 8 * 1024 * 1024),
        "image/webp": ("image", 8 * 1024 * 1024),
        "image/gif": ("image", 8 * 1024 * 1024),
        "video/mp4": ("video", 50 * 1024 * 1024),
        "video/webm": ("video", 50 * 1024 * 1024),
        "video/quicktime": ("video", 50 * 1024 * 1024),
    }

    ressources = []
    medias_db = []

    for ordre, fichier in enumerate(fichiers):
        configuration = types_autorises.get(fichier.content_type or "")

        if not configuration:
            raise HTTPException(
                status_code=400,
                detail=f"Format non accepté : {fichier.filename}"
            )

        type_ressource, taille_max = configuration
        contenu = await fichier.read(taille_max + 1)

        if not contenu:
            raise HTTPException(
                status_code=400,
                detail=f"Le fichier {fichier.filename} est vide."
            )

        if len(contenu) > taille_max:
            limite = "8 Mo" if type_ressource == "image" else "50 Mo"
            raise HTTPException(
                status_code=413,
                detail=f"{fichier.filename} dépasse la limite de {limite}."
            )

        public_id = f"CODE/projets/{uuid4().hex}"

        resultat = cloudinary.uploader.upload(
            BytesIO(contenu),
            public_id=public_id,
            resource_type=type_ressource,
            overwrite=False,
            invalidate=True,
        )

        vrai_public_id = resultat.get("public_id") or public_id
        ressources.append((vrai_public_id, type_ressource))

        url = resultat.get("secure_url")
        if not url:
            raise RuntimeError("URL Cloudinary absente.")

        medias_db.append({
            "media_type": type_ressource,
            "url": url,
            "public_id": vrai_public_id,
            "caption": None,
            "display_order": ordre,
        })

    return medias_db, ressources


def nettoyer_medias_cloudinary(ressources):
    for public_id, resource_type in ressources:
        try:
            cloudinary.uploader.destroy(
                public_id,
                resource_type=resource_type,
                invalidate=True,
            )
        except Exception:
            logger.exception(
                "Nettoyage Cloudinary impossible : %s",
                public_id
            )


# ==========================================================
# ADMIN — CRÉER DIRECTEMENT UN PROJET PUBLIÉ
# ==========================================================

@router.post("/admin/creer", status_code=status.HTTP_201_CREATED)
async def creer_projet_admin(
    titre: str = Form(...),
    description: str = Form(...),
    pays: str = Form(...),
    categorie: Optional[str] = Form(None),
    probleme: Optional[str] = Form(None),
    solution: Optional[str] = Form(None),
    vision: Optional[str] = Form(None),
    impact: Optional[str] = Form(None),
    medias: Optional[List[UploadFile]] = File(None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    verifier_admin(current_user)

    if not titre.strip() or not description.strip() or not pays.strip():
        raise HTTPException(
            status_code=400,
            detail="Le titre, la description et le pays sont obligatoires."
        )

    fichiers = medias or []
    if len(fichiers) > 5:
        raise HTTPException(
            status_code=400,
            detail="Vous pouvez joindre au maximum 5 médias."
        )

    ressources = []

    try:
        projet = ProjectIdea(
            nom=current_user.nom,
            prenom=current_user.prenom,
            email=current_user.email,
            telephone=current_user.telephone or "Non renseigné",
            pays=pays.strip(),
            titre=titre.strip(),
            description=description.strip(),
            probleme=probleme.strip() if probleme and probleme.strip() else None,
            solution=solution.strip() if solution and solution.strip() else None,
            vision=vision.strip() if vision and vision.strip() else None,
            impact=impact.strip() if impact and impact.strip() else None,
            categorie=categorie.strip() if categorie and categorie.strip() else None,
            statut="published",
            consentement_publication=False,
            declaration_droits=False,
            date_soumission=datetime.utcnow(),
            date_publication=datetime.utcnow(),
        )

        db.add(projet)
        db.flush()

        if fichiers:
            configurer_cloudinary_admin()
            donnees_medias, ressources = await televerser_medias_admin(
                fichiers, projet.id
            )

            for media in donnees_medias:
                db.add(ProjectMedia(project_id=projet.id, **media))

        db.commit()
        db.refresh(projet)

        return {
            "message": "Projet créé et publié.",
            "id": projet.id,
            "statut": projet.statut,
            "medias": obtenir_medias_publics(db, projet.id),
        }

    except Exception as exc:
        db.rollback()
        nettoyer_medias_cloudinary(ressources)

        if isinstance(exc, HTTPException):
            raise

        logger.exception("Erreur création projet administrateur")
        raise HTTPException(
            status_code=500,
            detail="Impossible de créer le projet."
        ) from exc


# ==========================================================
# ADMIN — MODIFIER UN PROJET ET SA GALERIE
# ==========================================================

@router.put("/admin/{project_id}/modifier")
async def modifier_projet_admin(
    project_id: int,
    titre: str = Form(...),
    description: str = Form(...),
    pays: str = Form(...),
    categorie: Optional[str] = Form(None),
    probleme: Optional[str] = Form(None),
    solution: Optional[str] = Form(None),
    vision: Optional[str] = Form(None),
    impact: Optional[str] = Form(None),
    conserver_medias: Optional[str] = Form(None),
    medias: Optional[List[UploadFile]] = File(None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    verifier_admin(current_user)

    projet = db.query(ProjectIdea).filter(
        ProjectIdea.id == project_id
    ).first()

    if not projet:
        raise HTTPException(status_code=404, detail="Projet introuvable.")

    if not titre.strip() or not description.strip() or not pays.strip():
        raise HTTPException(
            status_code=400,
            detail="Le titre, la description et le pays sont obligatoires."
        )

    try:
        ids_conserves = None
        if conserver_medias is not None:
            ids_conserves = json.loads(conserver_medias)
            if not isinstance(ids_conserves, list):
                raise ValueError("Liste de médias invalide.")
            ids_conserves = [int(x) for x in ids_conserves]

        medias_existants = db.query(ProjectMedia).filter(
            ProjectMedia.project_id == project_id
        ).all()

        if ids_conserves is None:
            ids_conserves = [m.id for m in medias_existants]

        ids_existants = {m.id for m in medias_existants}
        if not set(ids_conserves).issubset(ids_existants):
            raise HTTPException(
                status_code=400,
                detail="Un média sélectionné n'appartient pas à ce projet."
            )

        fichiers = medias or []
        if len(ids_conserves) + len(fichiers) > 5:
            raise HTTPException(
                status_code=400,
                detail="Un projet ne peut pas contenir plus de 5 médias."
            )

    except (ValueError, TypeError, json.JSONDecodeError) as exc:
        raise HTTPException(
            status_code=400,
            detail="La liste des médias conservés est invalide."
        ) from exc

    ressources_nouvelles = []
    ressources_a_supprimer = []

    try:
        projet.titre = titre.strip()
        projet.description = description.strip()
        projet.pays = pays.strip()
        projet.categorie = categorie.strip() if categorie and categorie.strip() else None
        projet.probleme = probleme.strip() if probleme and probleme.strip() else None
        projet.solution = solution.strip() if solution and solution.strip() else None
        projet.vision = vision.strip() if vision and vision.strip() else None
        projet.impact = impact.strip() if impact and impact.strip() else None

        for media in medias_existants:
            if media.id not in ids_conserves:
                ressources_a_supprimer.append(
                    (media.public_id, media.media_type)
                )
                db.delete(media)

        if fichiers:
            configurer_cloudinary_admin()
            donnees_medias, ressources_nouvelles = await televerser_medias_admin(
                fichiers, projet.id
            )

            ordre_depart = len(ids_conserves)
            for index, donnees in enumerate(donnees_medias):
                donnees["display_order"] = ordre_depart + index
                db.add(ProjectMedia(project_id=projet.id, **donnees))

        db.commit()
        db.refresh(projet)

        # Les fichiers distants ne sont supprimés qu'après validation SQL.
        nettoyer_medias_cloudinary(ressources_a_supprimer)

        return {
            "message": "Projet modifié.",
            "id": projet.id,
            "medias": obtenir_medias_publics(db, projet.id),
        }

    except Exception as exc:
        db.rollback()
        nettoyer_medias_cloudinary(ressources_nouvelles)

        if isinstance(exc, HTTPException):
            raise

        logger.exception("Erreur modification projet administrateur")
        raise HTTPException(
            status_code=500,
            detail="Impossible de modifier le projet."
        ) from exc



# PROJET PUBLIÉ — PUBLIC
# ==========================================================

@router.get(
    "/{project_id}",
    response_model=ProjectIdeaPublic
)
def get_projet_public(
    project_id: int,
    db: Session = Depends(get_db)
):
    """
    Retourne une seule idée si elle est publiée.
    """

    projet = (
        db.query(ProjectIdea)
        .filter(
            ProjectIdea.id == project_id,
            ProjectIdea.statut == "published"
        )
        .first()
    )

    if not projet:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Projet publié introuvable"
        )

    return ProjectIdeaPublic(
        id=projet.id,

        nom=projet.nom,
        prenom=projet.prenom,
        pays=projet.pays,

        titre=projet.titre,
        description=projet.description,

        probleme=projet.probleme,
        solution=projet.solution,
        vision=projet.vision,
        impact=projet.impact,

        categorie=projet.categorie,

        date_publication=projet.date_publication,
        medias=obtenir_medias_publics(db, projet.id),
    )