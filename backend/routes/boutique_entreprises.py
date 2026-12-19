from datetime import datetime
from secrets import token_hex
from io import BytesIO
from uuid import uuid4
import os
import re
import unicodedata

import cloudinary
import cloudinary.uploader

from fastapi import (
    APIRouter, Depends, HTTPException,
    UploadFile, File, Form
)
from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError

from database import get_db
from dependencies import get_current_user
from models.user import User
from models.boutique import Business, Wallet, BusinessCard


router = APIRouter(
    prefix="/api/boutique/businesses",
    tags=["Boutique - Entreprises"]
)


def verifier_compte(user: User):
    if user.is_admin:
        return

    if not user.is_active or user.is_blocked or not user.is_validated:
        raise HTTPException(
            status_code=403,
            detail="Compte inactif, non validé ou bloqué."
        )


def verifier_admin(user: User):
    verifier_compte(user)
    if not user.is_admin:
        raise HTTPException(403, "Accès réservé aux administrateurs.")


def creer_slug(nom: str):
    texte = unicodedata.normalize("NFKD", nom)
    texte = texte.encode("ascii", "ignore").decode("ascii")
    texte = re.sub(r"[^a-zA-Z0-9]+", "-", texte.lower()).strip("-")
    return texte[:180] or "entreprise"


def entreprise_dict(b, inclure_coordonnees=True):
    resultat = {
        "id": b.id,
        "owner_id": b.owner_id,
        "name": b.name,
        "slug": b.slug,
        "description": b.description,
        "profession": b.profession,
        "city": b.city,
        "country": b.country,
        "logo_url": b.logo_url,
        "status": b.status,
        "is_active": b.is_active,
        "accept_connection_fees": getattr(b, "accept_connection_fees", False),
        "created_at": b.created_at.isoformat() if b.created_at else None,
    }
    if inclure_coordonnees:
        resultat.update({
            "address": b.address,
            "telephone": b.telephone,
            "email": b.email,
        })
    return resultat


# ==========================================================
# INSCRIPTION D'UNE ENTREPRISE
# ==========================================================

MAX_STAMP_SIZE = 5 * 1024 * 1024

STAMP_TYPES = {
    "image/jpeg",
    "image/png",
    "image/webp",
}


def configurer_cloudinary_cachet():
    cloud_name = os.getenv("CLOUDINARY_CLOUD_NAME")
    api_key = os.getenv("CLOUDINARY_API_KEY")
    api_secret = os.getenv("CLOUDINARY_API_SECRET")

    if not all([cloud_name, api_key, api_secret]):
        raise HTTPException(
            500,
            "Configuration Cloudinary incomplète."
        )

    cloudinary.config(
        cloud_name=cloud_name,
        api_key=api_key,
        api_secret=api_secret,
        secure=True,
    )


def verifier_image_cachet(contenu, content_type):
    if content_type not in STAMP_TYPES:
        raise HTTPException(
            400,
            "Le cachet doit être une image JPEG, PNG ou WEBP."
        )

    valide = (
        (content_type == "image/jpeg" and contenu.startswith(b"\xff\xd8\xff"))
        or (content_type == "image/png" and contenu.startswith(b"\x89PNG\r\n\x1a\n"))
        or (
            content_type == "image/webp"
            and contenu.startswith(b"RIFF")
            and contenu[8:12] == b"WEBP"
        )
    )

    if not valide:
        raise HTTPException(
            400,
            "Le contenu du fichier ne correspond pas à une image valide."
        )


@router.post("")
async def inscrire_entreprise(
    name: str = Form(...),
    profession: str = Form(...),
    description: str = Form(""),
    address: str = Form(""),
    city: str = Form(""),
    country: str = Form("Bénin"),
    telephone: str = Form(""),
    email: str = Form(""),
    stamp: UploadFile = File(...),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    verifier_compte(user)

    nom = name.strip()
    metier = profession.strip()

    if not nom or len(nom) > 200 or not metier or len(metier) > 150:
        raise HTTPException(
            400,
            "Le nom de l'entreprise et le métier sont obligatoires et doivent être valides."
        )

    contenu = await stamp.read(MAX_STAMP_SIZE + 1)

    if not contenu or len(contenu) > MAX_STAMP_SIZE:
        raise HTTPException(
            400,
            "Le cachet est obligatoire et ne doit pas dépasser 5 Mo."
        )

    verifier_image_cachet(contenu, stamp.content_type)

    configurer_cloudinary_cachet()

    base_slug = creer_slug(nom)
    slug = base_slug

    if db.query(Business).filter(Business.slug == slug).first():
        slug = f"{base_slug}-{token_hex(3)}"

    public_id = f"CODE/boutique/cachets/{uuid4().hex}"
    uploaded = False

    try:
        resultat = cloudinary.uploader.upload(
            BytesIO(contenu),
            public_id=public_id,
            resource_type="image",
            overwrite=False,
        )

        stamp_url = resultat.get("secure_url")
        uploaded = bool(resultat.get("public_id"))

        if not stamp_url or not uploaded:
            raise RuntimeError("Le stockage du cachet a échoué.")

        entreprise = Business(
            owner_id=user.id,
            name=nom,
            slug=slug,
            description=description.strip() or None,
            profession=metier,
            address=address.strip() or None,
            city=city.strip() or None,
            country=country.strip() or "Bénin",
            telephone=telephone.strip() or None,
            email=email.strip() or None,
            stamp_url=stamp_url,
            stamp_public_id=public_id,
            status="pending",
            is_active=False,
        )

        db.add(entreprise)
        db.commit()
        db.refresh(entreprise)

    except Exception as exc:
        db.rollback()

        if uploaded:
            try:
                cloudinary.uploader.destroy(
                    public_id,
                    resource_type="image",
                    invalidate=True,
                )
            except Exception:
                pass

        if isinstance(exc, HTTPException):
            raise exc

        raise HTTPException(
            500,
            "Impossible d'enregistrer l'entreprise et son cachet."
        ) from exc

    return {
        "message": "Demande d'inscription enregistrée avec son cachet. En attente de validation.",
        "business": entreprise_dict(entreprise),
    }


# ==========================================================
# ENTREPRISES PUBLIQUES
# ==========================================================

@router.get("/professions")
def lister_metiers(
    db: Session = Depends(get_db),
):
    """Catalogue dynamique des métiers des entreprises approuvées."""

    entreprises = db.query(Business.profession).filter(
        Business.status == "approved",
        Business.is_active.is_(True),
    ).all()

    catalogue = {}

    for ligne in entreprises:
        profession = (ligne[0] or "").strip()

        if not profession:
            continue

        cle = profession.casefold()

        if cle not in catalogue:
            catalogue[cle] = {
                "profession": profession,
                "business_count": 0,
            }

        catalogue[cle]["business_count"] += 1

    return sorted(
        catalogue.values(),
        key=lambda item: item["profession"].casefold()
    )


@router.get("")
def lister_entreprises(
    profession: str = None,
    city: str = None,
    db: Session = Depends(get_db),
):
    query = db.query(Business).filter(
        Business.status == "approved",
        Business.is_active.is_(True),
    )

    if profession:
        query = query.filter(Business.profession.ilike(f"%{profession}%"))

    if city:
        query = query.filter(Business.city.ilike(f"%{city}%"))

    return [entreprise_dict(b, inclure_coordonnees=False) for b in query.order_by(Business.name).all()]


@router.get("/mine")
def mes_entreprises(
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    verifier_compte(user)

    entreprises = db.query(Business).filter(
        Business.owner_id == user.id
    ).order_by(Business.created_at.desc()).all()

    return [entreprise_dict(b) for b in entreprises]


@router.get("/slug/{slug}")
def consulter_entreprise(
    slug: str,
    db: Session = Depends(get_db),
):
    entreprise = db.query(Business).filter(
        Business.slug == slug,
        Business.status == "approved",
        Business.is_active.is_(True),
    ).first()

    if not entreprise:
        raise HTTPException(404, "Entreprise introuvable.")

    return entreprise_dict(entreprise, inclure_coordonnees=False)


# ==========================================================
# ADMINISTRATION DES ENTREPRISES
# ==========================================================

@router.get("/admin/pending")
def entreprises_en_attente(
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    verifier_admin(user)

    entreprises = db.query(Business).filter(
        Business.status == "pending"
    ).order_by(Business.created_at.asc()).all()

    return [entreprise_dict(b) for b in entreprises]


@router.post("/admin/{business_id}/approve")
def approuver_entreprise(
    business_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    verifier_admin(user)

    entreprise = db.query(Business).filter(
        Business.id == business_id
    ).with_for_update().first()

    if not entreprise:
        raise HTTPException(404, "Entreprise introuvable.")

    if entreprise.status != "pending":
        raise HTTPException(409, "Cette demande a déjà été traitée.")

    try:
        wallet = db.query(Wallet).filter(
            Wallet.business_id == entreprise.id
        ).first()

        if not wallet:
            wallet = Wallet(
                user_id=None,
                business_id=entreprise.id,
                balance=0,
                currency="CODE",
                status="active",
            )
            db.add(wallet)
            db.flush()

        entreprise.status = "approved"
        entreprise.is_active = True
        entreprise.validated_by = user.id
        entreprise.validated_at = datetime.utcnow()

        db.commit()
        db.refresh(entreprise)

    except IntegrityError:
        db.rollback()
        raise HTTPException(
            409,
            "Le portefeuille de cette entreprise existe déjà ou présente un conflit."
        )

    return {
        "message": "Entreprise approuvée. Son portefeuille est créé.",
        "business": entreprise_dict(entreprise),
        "wallet_id": wallet.id,
    }


@router.post("/admin/{business_id}/reject")
def rejeter_entreprise(
    business_id: int,
    data: dict = None,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    verifier_admin(user)

    entreprise = db.query(Business).filter(
        Business.id == business_id
    ).with_for_update().first()

    if not entreprise:
        raise HTTPException(404, "Entreprise introuvable.")

    if entreprise.status != "pending":
        raise HTTPException(409, "Cette demande a déjà été traitée.")

    entreprise.status = "rejected"
    entreprise.is_active = False
    entreprise.validated_by = user.id
    entreprise.validated_at = datetime.utcnow()

    db.commit()

    return {"message": "Demande d'entreprise rejetée."}


# ==========================================================
# CARTE D'ENTREPRISE
# ==========================================================

@router.post("/{business_id}/card/request")
def demander_carte_entreprise(
    business_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    verifier_compte(user)

    entreprise = db.query(Business).filter(
        Business.id == business_id,
        Business.owner_id == user.id,
        Business.status == "approved",
        Business.is_active.is_(True),
    ).first()

    if not entreprise:
        raise HTTPException(
            404,
            "Entreprise approuvée introuvable ou accès non autorisé."
        )

    carte = db.query(BusinessCard).filter(
        BusinessCard.business_id == business_id
    ).first()

    if carte:
        return {
            "message": "Une carte existe déjà pour cette entreprise.",
            "card_id": carte.id,
            "status": carte.status,
        }

    wallet = db.query(Wallet).filter(
        Wallet.business_id == business_id
    ).first()

    if not wallet or wallet.status != "active":
        raise HTTPException(403, "Portefeuille de l'entreprise indisponible.")

    carte = BusinessCard(
        business_id=business_id,
        wallet_id=wallet.id,
        status="pending",
    )

    try:
        db.add(carte)
        db.commit()
        db.refresh(carte)
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Une carte existe déjà pour cette entreprise.")

    return {
        "message": "Demande de carte d'entreprise enregistrée.",
        "card_id": carte.id,
        "status": carte.status,
    }


@router.get("/{business_id}/card")
def consulter_carte_entreprise(
    business_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    verifier_compte(user)

    entreprise = db.query(Business).filter(
        Business.id == business_id
    ).first()

    if not entreprise:
        raise HTTPException(404, "Entreprise introuvable.")

    if entreprise.owner_id != user.id and not user.is_admin:
        raise HTTPException(403, "Accès non autorisé.")

    carte = db.query(BusinessCard).filter(
        BusinessCard.business_id == business_id
    ).first()

    if not carte:
        raise HTTPException(404, "Aucune carte créée.")

    return {
        "id": carte.id,
        "business_id": carte.business_id,
        "wallet_id": carte.wallet_id,
        "card_number": carte.card_number,
        "status": carte.status,
        "requested_at": carte.requested_at,
        "validated_at": carte.validated_at,
    }


@router.get("/admin/cards/pending")
def cartes_entreprises_en_attente(
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    verifier_admin(user)

    cartes = db.query(BusinessCard).filter(
        BusinessCard.status == "pending"
    ).order_by(BusinessCard.requested_at.asc()).all()

    return [
        {
            "id": c.id,
            "business_id": c.business_id,
            "business_name": c.business.name if c.business else None,
            "wallet_id": c.wallet_id,
            "status": c.status,
            "requested_at": c.requested_at,
        }
        for c in cartes
    ]


@router.post("/admin/cards/{card_id}/approve")
def approuver_carte_entreprise(
    card_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    verifier_admin(user)

    carte = db.query(BusinessCard).filter(
        BusinessCard.id == card_id
    ).with_for_update().first()

    if not carte:
        raise HTTPException(404, "Carte introuvable.")

    if carte.status != "pending":
        raise HTTPException(409, "Cette carte a déjà été traitée.")

    wallet = db.query(Wallet).filter(
        Wallet.id == carte.wallet_id,
        Wallet.business_id == carte.business_id,
    ).with_for_update().first()

    if not wallet or wallet.status != "active":
        raise HTTPException(
            409,
            "Le portefeuille associé à cette entreprise est indisponible."
        )

    carte.status = "active"
    carte.card_number = "CD-E-" + token_hex(8).upper()
    carte.validated_by = user.id
    carte.validated_at = datetime.utcnow()

    db.commit()
    db.refresh(carte)

    return {
        "message": "Carte d'entreprise activée.",
        "card_id": carte.id,
        "card_number": carte.card_number,
        "status": carte.status,
    }


@router.post("/admin/cards/{card_id}/reject")
def rejeter_carte_entreprise(
    card_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    verifier_admin(user)

    carte = db.query(BusinessCard).filter(
        BusinessCard.id == card_id
    ).with_for_update().first()

    if not carte:
        raise HTTPException(404, "Carte introuvable.")

    if carte.status != "pending":
        raise HTTPException(409, "Cette carte a déjà été traitée.")

    carte.status = "rejected"
    carte.validated_by = user.id
    carte.validated_at = datetime.utcnow()

    db.commit()

    return {"message": "Demande de carte rejetée."}
