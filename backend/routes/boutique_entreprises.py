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
    APIRouter, Depends, HTTPException, Body,
    UploadFile, File, Form
)
from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError

from database import get_db
from dependencies import get_current_user
from models.user import User
from models.boutique import (
    Business, Wallet, BusinessCard,
    BusinessProfession, BusinessProfessionFamily,
)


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
    metier = getattr(b, "profession_record", None)
    famille = getattr(metier, "family", None) if metier else None
    resultat.update({
        "profession_id": b.profession_id,
        "family_id": famille.id if famille else None,
        "family_name": famille.name if famille else None,
    })

    if inclure_coordonnees:
        resultat.update({
            "address": b.address,
            "telephone": b.telephone,
            "email": b.email,
        })
    return resultat


def entreprise_publique_dict(b):
    """Informations strictement nécessaires à une vitrine publique."""
    metier = getattr(b, "profession_record", None)
    famille = getattr(metier, "family", None) if metier else None

    return {
        "id": b.id,
        "name": b.name,
        "slug": b.slug,
        "description": b.description,
        "profession": b.profession,
        "profession_id": b.profession_id,
        "family_id": famille.id if famille else None,
        "family_name": famille.name if famille else None,
        "city": b.city,
        "country": b.country,
        "logo_url": b.logo_url,
    }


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
    profession_id: int = Form(...),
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

    if not nom or len(nom) > 200:
        raise HTTPException(
            400,
            "Le nom de l'entreprise est obligatoire et doit être valide."
        )

    metier_officiel = db.query(BusinessProfession).filter(
        BusinessProfession.id == profession_id,
        BusinessProfession.is_active.is_(True),
    ).first()

    if metier_officiel and (
        metier_officiel.family is None
        or not metier_officiel.family.is_active
    ):
        metier_officiel = None

    if not metier_officiel:
        raise HTTPException(
            400,
            "Le métier sélectionné est inexistant ou n'est plus disponible."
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
            profession=metier_officiel.name,
            profession_id=metier_officiel.id,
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

@router.get("/profession-families")
def lister_familles_metiers(
    db: Session = Depends(get_db),
):
    """Retourne les familles actives du catalogue public."""
    familles = db.query(BusinessProfessionFamily).filter(
        BusinessProfessionFamily.is_active.is_(True)
    ).order_by(
        BusinessProfessionFamily.sort_order.asc(),
        BusinessProfessionFamily.name.asc(),
    ).all()

    resultat = []

    for famille in familles:
        nombre = db.query(BusinessProfession).filter(
            BusinessProfession.family_id == famille.id,
            BusinessProfession.is_active.is_(True),
        ).count()

        resultat.append({
            "id": famille.id,
            "name": famille.name,
            "description": famille.description,
            "is_active": famille.is_active,
            "sort_order": famille.sort_order,
            "profession_count": nombre,
        })

    return resultat


@router.get("/professions")
def lister_metiers(
    db: Session = Depends(get_db),
):
    """Retourne les métiers actifs appartenant à une famille active."""
    lignes = db.query(BusinessProfession).join(
        BusinessProfessionFamily,
        BusinessProfession.family_id == BusinessProfessionFamily.id,
    ).filter(
        BusinessProfession.is_active.is_(True),
        BusinessProfessionFamily.is_active.is_(True),
    ).order_by(
        BusinessProfessionFamily.sort_order.asc(),
        BusinessProfession.name.asc(),
    ).all()

    resultat = []

    for metier in lignes:
        nombre = db.query(Business).filter(
            Business.profession_id == metier.id,
            Business.status == "approved",
            Business.is_active.is_(True),
        ).count()

        resultat.append({
            "id": metier.id,
            "name": metier.name,
            "profession": metier.name,
            "description": metier.description,
            "is_active": metier.is_active,
            "family_id": metier.family_id,
            "family_name": metier.family.name,
            "family_is_active": metier.family.is_active,
            "business_count": nombre,
        })

    return resultat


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

    return entreprise_publique_dict(entreprise)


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


# ==========================================================
# ADMINISTRATION DES FAMILLES ET DU CATALOGUE DES METIERS
# ==========================================================

def famille_dict(famille, profession_count=None):
    resultat = {
        "id": famille.id,
        "name": famille.name,
        "description": famille.description,
        "is_active": famille.is_active,
        "sort_order": famille.sort_order,
        "created_at": famille.created_at.isoformat() if famille.created_at else None,
    }

    if profession_count is not None:
        resultat["profession_count"] = profession_count

    return resultat


def profession_dict(metier, business_count=None):
    famille = metier.family

    resultat = {
        "id": metier.id,
        "name": metier.name,
        "profession": metier.name,
        "description": metier.description,
        "is_active": metier.is_active,
        "family_id": metier.family_id,
        "family_name": famille.name if famille else None,
        "family_is_active": famille.is_active if famille else False,
        "created_at": metier.created_at.isoformat() if metier.created_at else None,
    }

    if business_count is not None:
        resultat["business_count"] = business_count

    return resultat


@router.get("/admin/profession-families")
def admin_lister_familles(
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    verifier_admin(user)

    familles = db.query(BusinessProfessionFamily).order_by(
        BusinessProfessionFamily.sort_order.asc(),
        BusinessProfessionFamily.name.asc(),
    ).all()

    resultat = []

    for famille in familles:
        nombre = db.query(BusinessProfession).filter(
            BusinessProfession.family_id == famille.id
        ).count()

        resultat.append(famille_dict(famille, nombre))

    return resultat


@router.post("/admin/profession-families")
def admin_creer_famille(
    payload: dict = Body(...),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    verifier_admin(user)

    nom = str(payload.get("name") or "").strip()
    description = str(payload.get("description") or "").strip() or None
    sort_order = payload.get("sort_order", 0)

    if not nom or len(nom) > 150:
        raise HTTPException(
            400,
            "Le nom de la famille est obligatoire et limité à 150 caractères."
        )

    if isinstance(sort_order, bool) or not isinstance(sort_order, int):
        raise HTTPException(400, "sort_order doit être un entier.")

    normalise = nom.casefold()

    if db.query(BusinessProfessionFamily).filter(
        BusinessProfessionFamily.normalized_name == normalise
    ).first():
        raise HTTPException(409, "Cette famille existe déjà.")

    famille = BusinessProfessionFamily(
        name=nom,
        normalized_name=normalise,
        description=description,
        is_active=True,
        sort_order=sort_order,
    )

    try:
        db.add(famille)
        db.commit()
        db.refresh(famille)
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Cette famille existe déjà.")

    return famille_dict(famille, 0)


@router.patch("/admin/profession-families/{family_id}")
def admin_modifier_famille(
    family_id: int,
    payload: dict = Body(...),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    verifier_admin(user)

    famille = db.query(BusinessProfessionFamily).filter(
        BusinessProfessionFamily.id == family_id
    ).first()

    if not famille:
        raise HTTPException(404, "Famille introuvable.")

    if "name" in payload:
        nom = str(payload.get("name") or "").strip()

        if not nom or len(nom) > 150:
            raise HTTPException(400, "Nom de famille invalide.")

        normalise = nom.casefold()

        doublon = db.query(BusinessProfessionFamily).filter(
            BusinessProfessionFamily.normalized_name == normalise,
            BusinessProfessionFamily.id != family_id,
        ).first()

        if doublon:
            raise HTTPException(409, "Cette famille existe déjà.")

        famille.name = nom
        famille.normalized_name = normalise

    if "description" in payload:
        famille.description = (
            str(payload.get("description") or "").strip() or None
        )

    if "sort_order" in payload:
        valeur = payload["sort_order"]
        if isinstance(valeur, bool) or not isinstance(valeur, int):
            raise HTTPException(400, "sort_order doit être un entier.")
        famille.sort_order = valeur

    if "is_active" in payload:
        if not isinstance(payload["is_active"], bool):
            raise HTTPException(400, "is_active doit être un booléen.")
        famille.is_active = payload["is_active"]

    try:
        db.commit()
        db.refresh(famille)
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Modification de famille impossible.")

    nombre = db.query(BusinessProfession).filter(
        BusinessProfession.family_id == famille.id
    ).count()

    return famille_dict(famille, nombre)


@router.get("/admin/professions")
def admin_lister_metiers(
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    verifier_admin(user)

    metiers = db.query(BusinessProfession).order_by(
        BusinessProfession.name.asc()
    ).all()

    resultat = []

    for metier in metiers:
        nombre = db.query(Business).filter(
            Business.profession_id == metier.id
        ).count()

        resultat.append(profession_dict(metier, nombre))

    return resultat


@router.post("/admin/professions")
def admin_creer_metier(
    payload: dict = Body(...),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    verifier_admin(user)

    nom = str(payload.get("name", "")).strip()
    description = str(payload.get("description") or "").strip() or None
    family_id = payload.get("family_id")

    if not nom or len(nom) > 150:
        raise HTTPException(
            400,
            "Le nom du métier est obligatoire et limité à 150 caractères."
        )

    if isinstance(family_id, bool) or not isinstance(family_id, int):
        raise HTTPException(400, "Une famille valide est obligatoire.")

    famille = db.query(BusinessProfessionFamily).filter(
        BusinessProfessionFamily.id == family_id,
        BusinessProfessionFamily.is_active.is_(True),
    ).first()

    if not famille:
        raise HTTPException(400, "La famille sélectionnée est inexistante ou inactive.")

    normalise = nom.casefold()

    if db.query(BusinessProfession).filter(
        BusinessProfession.normalized_name == normalise
    ).first():
        raise HTTPException(409, "Ce métier existe déjà.")

    metier = BusinessProfession(
        family_id=famille.id,
        name=nom,
        normalized_name=normalise,
        description=description,
        is_active=True,
    )

    try:
        db.add(metier)
        db.commit()
        db.refresh(metier)
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Ce métier existe déjà.")

    return profession_dict(metier, 0)


@router.patch("/admin/professions/{profession_id}")
def admin_modifier_metier(
    profession_id: int,
    payload: dict = Body(...),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    verifier_admin(user)

    metier = db.query(BusinessProfession).filter(
        BusinessProfession.id == profession_id
    ).first()

    if not metier:
        raise HTTPException(404, "Métier introuvable.")

    if "name" in payload:
        nom = str(payload.get("name") or "").strip()

        if not nom or len(nom) > 150:
            raise HTTPException(400, "Nom de métier invalide.")

        normalise = nom.casefold()

        doublon = db.query(BusinessProfession).filter(
            BusinessProfession.normalized_name == normalise,
            BusinessProfession.id != profession_id,
        ).first()

        if doublon:
            raise HTTPException(409, "Ce métier existe déjà.")

        metier.name = nom
        metier.normalized_name = normalise

        # Conserver la cohérence du champ historique des entreprises.
        db.query(Business).filter(
            Business.profession_id == profession_id
        ).update(
            {Business.profession: nom},
            synchronize_session=False,
        )

    if "description" in payload:
        metier.description = (
            str(payload.get("description") or "").strip() or None
        )

    if "family_id" in payload:
        family_id = payload["family_id"]

        if isinstance(family_id, bool) or not isinstance(family_id, int):
            raise HTTPException(400, "Identifiant de famille invalide.")

        famille = db.query(BusinessProfessionFamily).filter(
            BusinessProfessionFamily.id == family_id,
            BusinessProfessionFamily.is_active.is_(True),
        ).first()

        if not famille:
            raise HTTPException(400, "La famille sélectionnée est inexistante ou inactive.")

        metier.family_id = famille.id

    if "is_active" in payload:
        if not isinstance(payload["is_active"], bool):
            raise HTTPException(400, "is_active doit être un booléen.")
        metier.is_active = payload["is_active"]

    try:
        db.commit()
        db.refresh(metier)
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Modification impossible : métier déjà existant.")

    nombre = db.query(Business).filter(
        Business.profession_id == profession_id
    ).count()

    return profession_dict(metier, nombre)
