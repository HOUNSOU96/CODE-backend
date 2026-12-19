from datetime import datetime
from secrets import token_hex

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError

from database import get_db
from dependencies import get_current_user
from models.user import User
from models.boutique import (
    Business,
    Wallet,
    PersonalCard,
    CustomerBusinessCard,
)


router = APIRouter(
    prefix="/api/boutique/customer-cards",
    tags=["Boutique - Cartes clients"],
)


def verifier_compte(user):
    if user.is_admin:
        return

    if not user.is_active or user.is_blocked or not user.is_validated:
        raise HTTPException(
            403,
            "Compte inactif, non validé ou bloqué."
        )


def verifier_admin(user):
    verifier_compte(user)

    if not user.is_admin:
        raise HTTPException(403, "Accès réservé aux administrateurs.")


def carte_dict(card, business=None):
    return {
        "id": card.id,
        "user_id": card.user_id,
        "business_id": card.business_id,
        "business_name": business.name if business else None,
        "wallet_id": card.wallet_id,
        "card_number": card.card_number,
        "status": card.status,
        "requested_at": (
            card.requested_at.isoformat()
            if card.requested_at else None
        ),
        "validated_at": (
            card.validated_at.isoformat()
            if card.validated_at else None
        ),
        "symbol": "C̸",
    }


# =====================================================
# DEMANDE DE CARTE CLIENT
# =====================================================

@router.post("/request/{business_id}")
def demander_carte_client(
    business_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    verifier_compte(user)

    # Verrouillage pour éviter les demandes simultanées.
    utilisateur = db.query(User).filter(
        User.id == user.id
    ).with_for_update().first()

    if not utilisateur:
        raise HTTPException(404, "Utilisateur introuvable.")

    entreprise = db.query(Business).filter(
        Business.id == business_id,
        Business.status == "approved",
        Business.is_active.is_(True),
    ).first()

    if not entreprise:
        raise HTTPException(404, "Entreprise indisponible.")

    # Un client ne peut pas demander sa propre carte.
    if entreprise.owner_id == user.id:
        raise HTTPException(
            400,
            "Vous ne pouvez pas demander une carte client de votre entreprise."
        )

    wallet = db.query(Wallet).filter(
        Wallet.user_id == user.id
    ).with_for_update().first()

    if not wallet or wallet.status != "active":
        raise HTTPException(
            403,
            "Vous devez disposer d'un portefeuille personnel actif."
        )

    # Vérification de la carte personnelle.
    carte_personnelle = db.query(PersonalCard).filter(
        PersonalCard.user_id == user.id,
        PersonalCard.status == "active",
    ).first()

    if not carte_personnelle:
        raise HTTPException(
            403,
            "Votre carte personnelle doit être active avant cette demande."
        )

    carte = db.query(CustomerBusinessCard).filter(
        CustomerBusinessCard.user_id == user.id,
        CustomerBusinessCard.business_id == business_id,
    ).with_for_update().first()

    if carte:
        if carte.status == "rejected":
            carte.status = "pending"
            carte.card_number = None
            carte.wallet_id = wallet.id
            carte.requested_at = datetime.utcnow()
            carte.validated_at = None
            carte.validated_by = None

            db.commit()
            db.refresh(carte)

            return {
                "message": "Nouvelle demande de carte enregistrée.",
                "card": carte_dict(carte, entreprise),
            }

        return {
            "message": "Une carte existe déjà pour cette entreprise.",
            "card": carte_dict(carte, entreprise),
        }

    carte = CustomerBusinessCard(
        user_id=user.id,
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
        raise HTTPException(
            409,
            "Une demande existe déjà pour cette entreprise."
        )

    return {
        "message": "Demande de carte client enregistrée.",
        "card": carte_dict(carte, entreprise),
    }


# =====================================================
# MES CARTES CLIENTS
# =====================================================

@router.get("/mine")
def mes_cartes_clients(
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    verifier_compte(user)

    cartes = db.query(CustomerBusinessCard).filter(
        CustomerBusinessCard.user_id == user.id
    ).order_by(
        CustomerBusinessCard.created_at.desc()
    ).all()

    result = []

    for carte in cartes:
        entreprise = db.query(Business).filter(
            Business.id == carte.business_id
        ).first()

        result.append(carte_dict(carte, entreprise))

    return {
        "total": len(result),
        "cards": result,
    }


# =====================================================
# ADMIN : CARTES EN ATTENTE
# =====================================================

@router.get("/admin/pending")
def cartes_clients_en_attente(
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    verifier_admin(user)

    cartes = db.query(CustomerBusinessCard).filter(
        CustomerBusinessCard.status == "pending"
    ).order_by(
        CustomerBusinessCard.requested_at.asc()
    ).all()

    result = []

    for carte in cartes:
        entreprise = db.query(Business).filter(
            Business.id == carte.business_id
        ).first()

        result.append(carte_dict(carte, entreprise))

    return {
        "total": len(result),
        "cards": result,
    }


# =====================================================
# ADMIN : APPROBATION
# =====================================================

@router.post("/admin/{card_id}/approve")
def approuver_carte_client(
    card_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    verifier_admin(user)

    carte = db.query(CustomerBusinessCard).filter(
        CustomerBusinessCard.id == card_id
    ).with_for_update().first()

    if not carte:
        raise HTTPException(404, "Carte introuvable.")

    if carte.status != "pending":
        raise HTTPException(
            409,
            "Cette demande a déjà été traitée."
        )

    entreprise = db.query(Business).filter(
        Business.id == carte.business_id
    ).first()

    if (
        not entreprise
        or entreprise.status != "approved"
        or not entreprise.is_active
    ):
        raise HTTPException(
            409,
            "Cette entreprise n'est plus disponible."
        )

    wallet = db.query(Wallet).filter(
        Wallet.id == carte.wallet_id,
        Wallet.user_id == carte.user_id,
        Wallet.status == "active",
    ).with_for_update().first()

    if not wallet:
        raise HTTPException(
            409,
            "Le portefeuille personnel associé est indisponible."
        )

    carte.status = "active"
    carte.card_number = "CD-C-" + token_hex(8).upper()
    carte.validated_at = datetime.utcnow()
    carte.validated_by = user.id

    try:
        db.commit()
        db.refresh(carte)

    except IntegrityError:
        db.rollback()
        raise HTTPException(
            409,
            "Impossible d'activer cette carte."
        )

    return {
        "message": "Carte client activée.",
        "card": carte_dict(carte, entreprise),
    }


# =====================================================
# ADMIN : REJET
# =====================================================

@router.post("/admin/{card_id}/reject")
def rejeter_carte_client(
    card_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    verifier_admin(user)

    carte = db.query(CustomerBusinessCard).filter(
        CustomerBusinessCard.id == card_id
    ).with_for_update().first()

    if not carte:
        raise HTTPException(404, "Carte introuvable.")

    if carte.status != "pending":
        raise HTTPException(
            409,
            "Cette demande a déjà été traitée."
        )

    carte.status = "rejected"
    carte.validated_at = datetime.utcnow()
    carte.validated_by = user.id

    db.commit()

    return {
        "message": "Demande de carte client rejetée.",
        "card_id": carte.id,
        "status": carte.status,
    }
