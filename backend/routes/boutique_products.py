import os
from io import BytesIO
from uuid import uuid4
from decimal import Decimal, InvalidOperation

import cloudinary
import cloudinary.uploader

from fastapi import (
    APIRouter, Depends, HTTPException,
    UploadFile, File, Form
)
from sqlalchemy.orm import Session

from database import get_db
from dependencies import get_current_user
from models.user import User
from models.boutique import Business
from models.boutique_products import (
    BusinessProduct, BusinessProductImage
)


router = APIRouter(
    prefix="/api/boutique/products",
    tags=["Boutique - Produits"]
)

MAX_IMAGE_SIZE = 5 * 1024 * 1024
MAX_IMAGES = 6

ALLOWED_TYPES = {
    "image/jpeg",
    "image/png",
    "image/webp",
}


def verifier_compte(user):
    if user.is_admin:
        return

    if not user.is_active or user.is_blocked or not user.is_validated:
        raise HTTPException(403, "Compte inactif, non validé ou bloqué.")


def verifier_admin(user):
    verifier_compte(user)
    if not user.is_admin:
        raise HTTPException(403, "Accès réservé aux administrateurs.")


def configurer_cloudinary():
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
        secure=True
    )


def produit_dict(product, include_images=True):
    result = {
        "id": product.id,
        "business_id": product.business_id,
        "name": product.name,
        "description": product.description,
        "proposed_price": (
            float(product.proposed_price)
            if product.proposed_price is not None else None
        ),
        "public_price": (
            float(product.public_price)
            if product.public_price is not None else None
        ),
        "currency": product.currency,
        "commercial_terms": product.commercial_terms,
        "status": product.status,
        "is_published": product.is_published,
        "rejection_reason": product.rejection_reason,
        "created_at": (
            product.created_at.isoformat()
            if product.created_at else None
        ),
        "validated_at": (
            product.validated_at.isoformat()
            if product.validated_at else None
        ),
    }

    if include_images:
        result["images"] = [
            {
                "id": image.id,
                "url": image.image_url,
                "position": image.position,
            }
            for image in sorted(
                product.images,
                key=lambda item: item.position
            )
        ]

    return result


def produit_public_dict(product):
    """Informations strictement nécessaires à une vitrine publique."""
    return {
        "id": product.id,
        "name": product.name,
        "description": product.description,
        "public_price": (
            float(product.public_price)
            if product.public_price is not None else None
        ),
        "currency": product.currency,
        "commercial_terms": product.commercial_terms,
        "images": [
            {
                "id": image.id,
                "url": image.image_url,
                "position": image.position,
            }
            for image in sorted(
                product.images,
                key=lambda item: item.position
            )
        ],
    }


def verifier_proprietaire(db, business_id, user):
    business = db.query(Business).filter(
        Business.id == business_id,
        Business.owner_id == user.id,
        Business.status == "approved",
        Business.is_active.is_(True),
    ).first()

    if not business:
        raise HTTPException(
            404,
            "Entreprise approuvée introuvable ou accès interdit."
        )

    return business


# ==========================================================
# SOUMISSION D'UN PRODUIT
# ==========================================================

@router.post("/business/{business_id}")
async def soumettre_produit(
    business_id: int,
    name: str = Form(...),
    description: str = Form(...),
    proposed_price: str = Form(None),
    images: list[UploadFile] = File(...),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    verifier_compte(user)
    verifier_proprietaire(db, business_id, user)

    name = name.strip()
    description = description.strip()

    if not name or len(name) > 200:
        raise HTTPException(400, "Nom du produit invalide.")

    if not description:
        raise HTTPException(400, "Description obligatoire.")

    if not images or len(images) > MAX_IMAGES:
        raise HTTPException(
            400,
            f"Le produit doit avoir entre 1 et {MAX_IMAGES} photos."
        )

    prix = None

    if proposed_price:
        try:
            prix = Decimal(proposed_price)
            if not prix.is_finite() or prix <= 0:
                raise ValueError()
        except (InvalidOperation, ValueError):
            raise HTTPException(400, "Prix proposé invalide.")

    fichiers = []

    for image in images:
        if image.content_type not in ALLOWED_TYPES:
            raise HTTPException(
                400,
                "Formats acceptés : JPEG, PNG et WEBP."
            )

        contenu = await image.read()

        if not contenu or len(contenu) > MAX_IMAGE_SIZE:
            raise HTTPException(
                400,
                "Chaque photo doit peser au maximum 5 Mo."
            )

        fichiers.append(contenu)

    configurer_cloudinary()

    product = BusinessProduct(
        business_id=business_id,
        name=name,
        description=description,
        proposed_price=prix,
        public_price=None,
        currency="FCFA",
        status="pending",
        is_published=False,
    )

    uploaded = []

    try:
        db.add(product)
        db.flush()

        for position, contenu in enumerate(fichiers):
            public_id = (
                f"CODE/boutique/produits/"
                f"{business_id}/{uuid4().hex}"
            )

            result = cloudinary.uploader.upload(
                BytesIO(contenu),
                public_id=public_id,
                resource_type="image",
                overwrite=False,
            )

            image_url = result.get("secure_url")

            if not image_url:
                raise RuntimeError("URL Cloudinary absente.")

            uploaded.append(public_id)

            db.add(
                BusinessProductImage(
                    product_id=product.id,
                    image_url=image_url,
                    public_id=public_id,
                    position=position,
                )
            )

        db.commit()
        db.refresh(product)

    except Exception as exc:
        db.rollback()

        for public_id in uploaded:
            try:
                cloudinary.uploader.destroy(
                    public_id,
                    resource_type="image",
                    invalidate=True
                )
            except Exception:
                pass

        if isinstance(exc, HTTPException):
            raise exc

        raise HTTPException(
            500,
            "Impossible d'enregistrer le produit."
        ) from exc

    return {
        "message": "Produit soumis. En attente de validation.",
        "product": produit_dict(product),
    }


# ==========================================================
# PRODUITS DE L'ENTREPRISE
# ==========================================================

@router.get("/mine/{business_id}")
def mes_produits(
    business_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    verifier_compte(user)
    verifier_proprietaire(db, business_id, user)

    produits = db.query(BusinessProduct).filter(
        BusinessProduct.business_id == business_id
    ).order_by(BusinessProduct.created_at.desc()).all()

    return [produit_dict(p) for p in produits]


# ==========================================================
# PRODUITS PUBLICS D'UNE ENTREPRISE
# ==========================================================

@router.get("/business/{business_id}")
def produits_publics(
    business_id: int,
    db: Session = Depends(get_db),
):
    business = db.query(Business).filter(
        Business.id == business_id,
        Business.status == "approved",
        Business.is_active.is_(True),
    ).first()

    if not business:
        raise HTTPException(404, "Entreprise introuvable.")

    produits = db.query(BusinessProduct).filter(
        BusinessProduct.business_id == business_id,
        BusinessProduct.status == "approved",
        BusinessProduct.is_published.is_(True),
    ).order_by(BusinessProduct.created_at.desc()).all()

    return [produit_public_dict(p) for p in produits]


# ==========================================================
# ADMINISTRATION
# ==========================================================

@router.get("/admin/pending")
def produits_en_attente(
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    verifier_admin(user)

    produits = db.query(BusinessProduct).filter(
        BusinessProduct.status == "pending"
    ).order_by(BusinessProduct.created_at.asc()).all()

    resultat = []

    for product in produits:
        data = produit_dict(product)
        business = db.query(Business).filter(
            Business.id == product.business_id
        ).first()

        data["business_name"] = business.name if business else None
        resultat.append(data)

    return resultat


@router.post("/admin/{product_id}/approve")
def approuver_produit(
    product_id: int,
    data: dict,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    verifier_admin(user)

    product = db.query(BusinessProduct).filter(
        BusinessProduct.id == product_id
    ).with_for_update().first()

    if not product:
        raise HTTPException(404, "Produit introuvable.")

    if product.status != "pending":
        raise HTTPException(409, "Produit déjà traité.")

    try:
        prix = Decimal(str(data.get("public_price", "")))

        if not prix.is_finite() or prix <= 0:
            raise ValueError()

    except (InvalidOperation, ValueError):
        raise HTTPException(400, "Prix public invalide.")

    currency = str(data.get("currency", "FCFA")).strip().upper()

    if currency not in ("FCFA", "CODE"):
        raise HTTPException(400, "Devise non autorisée.")

    product.public_price = prix
    product.currency = currency
    product.commercial_terms = (
        str(data.get("commercial_terms", "")).strip() or None
    )
    product.status = "approved"
    product.rejection_reason = None
    product.validated_by = user.id
    product.validated_at = __import__("datetime").datetime.utcnow()

    db.commit()
    db.refresh(product)

    return {
        "message": "Produit approuvé. Il peut maintenant être publié.",
        "product": produit_dict(product),
    }


@router.post("/admin/{product_id}/reject")
def rejeter_produit(
    product_id: int,
    data: dict,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    verifier_admin(user)

    product = db.query(BusinessProduct).filter(
        BusinessProduct.id == product_id
    ).with_for_update().first()

    if not product:
        raise HTTPException(404, "Produit introuvable.")

    if product.status != "pending":
        raise HTTPException(409, "Produit déjà traité.")

    raison = str(data.get("reason", "")).strip()

    if not raison:
        raise HTTPException(400, "Le motif du rejet est obligatoire.")

    product.status = "rejected"
    product.is_published = False
    product.rejection_reason = raison
    product.validated_by = user.id

    from datetime import datetime
    product.validated_at = datetime.utcnow()

    db.commit()

    return {"message": "Produit rejeté.", "reason": raison}


@router.post("/admin/{product_id}/publish")
def publier_produit(
    product_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    verifier_admin(user)

    product = db.query(BusinessProduct).filter(
        BusinessProduct.id == product_id
    ).with_for_update().first()

    if not product:
        raise HTTPException(404, "Produit introuvable.")

    if product.status != "approved" or product.public_price is None:
        raise HTTPException(
            409,
            "Le produit doit être approuvé et avoir un prix public."
        )

    product.is_published = True
    db.commit()

    return {"message": "Produit publié."}


@router.post("/admin/{product_id}/unpublish")
def retirer_publication(
    product_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    verifier_admin(user)

    product = db.query(BusinessProduct).filter(
        BusinessProduct.id == product_id
    ).with_for_update().first()

    if not product:
        raise HTTPException(404, "Produit introuvable.")

    product.is_published = False
    db.commit()

    return {"message": "Produit retiré de la vitrine."}
