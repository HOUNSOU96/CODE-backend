from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from database import get_db
from models.user import User
from models.boutique import (
    PersonalCard,
    BusinessCard,
    CustomerBusinessCard,
    Business,
    Wallet,
)

router = APIRouter(
    prefix="/api/public/card-verification",
    tags=["Vérification publique des cartes CODE"],
)


def card_not_found():
    raise HTTPException(
        status_code=404,
        detail="Carte introuvable ou non valide.",
    )


def valid_user(user):
    return bool(
        user
        and user.is_active
        and not user.is_blocked
        and user.is_validated
    )


def valid_business(business):
    return bool(
        business
        and business.status == "approved"
        and business.is_active
    )


def valid_wallet(wallet):
    return bool(
        wallet
        and wallet.status == "active"
        and not wallet.is_platform
    )


@router.get("/personal/{card_number}")
def verify_personal_card(
    card_number: str,
    db: Session = Depends(get_db),
):
    result = (
        db.query(PersonalCard, User, Wallet)
        .join(User, User.id == PersonalCard.user_id)
        .join(
            Wallet,
            (Wallet.id == PersonalCard.wallet_id)
            & (Wallet.user_id == PersonalCard.user_id)
            & (Wallet.business_id.is_(None)),
        )
        .filter(
            PersonalCard.card_number == card_number,
            PersonalCard.status == "active",
            Wallet.status == "active",
            Wallet.is_platform.is_(False),
        )
        .first()
    )

    if not result:
        card_not_found()

    card, user, wallet = result

    if not valid_user(user) or not valid_wallet(wallet):
        card_not_found()

    return {
        "verified": True,
        "card_type": "personnelle",
        "card_number": card.card_number,
        "status": "active",
        "holder": {
            "name": user.nom,
            "firstname": user.prenom,
        },
    }


@router.get("/business/{card_number}")
def verify_business_card(
    card_number: str,
    db: Session = Depends(get_db),
):
    result = (
        db.query(BusinessCard, Business, Wallet)
        .join(
            Business,
            Business.id == BusinessCard.business_id,
        )
        .join(
            Wallet,
            (Wallet.id == BusinessCard.wallet_id)
            & (Wallet.business_id == BusinessCard.business_id)
            & (Wallet.user_id.is_(None)),
        )
        .filter(
            BusinessCard.card_number == card_number,
            BusinessCard.status == "active",
            Wallet.status == "active",
            Wallet.is_platform.is_(False),
        )
        .first()
    )

    if not result:
        card_not_found()

    card, business, wallet = result

    if not valid_business(business) or not valid_wallet(wallet):
        card_not_found()

    return {
        "verified": True,
        "card_type": "entreprise",
        "card_number": card.card_number,
        "status": "active",
        "business": {
            "name": business.name,
            "profession": business.profession,
            "city": business.city,
            "country": business.country,
        },
    }


@router.get("/customer/{card_number}")
def verify_customer_card(
    card_number: str,
    db: Session = Depends(get_db),
):
    result = (
        db.query(CustomerBusinessCard, User, Business, Wallet)
        .join(
            User,
            User.id == CustomerBusinessCard.user_id,
        )
        .join(
            Business,
            Business.id == CustomerBusinessCard.business_id,
        )
        .join(
            Wallet,
            (Wallet.id == CustomerBusinessCard.wallet_id)
            & (Wallet.user_id == CustomerBusinessCard.user_id)
            & (Wallet.business_id.is_(None)),
        )
        .filter(
            CustomerBusinessCard.card_number == card_number,
            CustomerBusinessCard.status == "active",
            Wallet.status == "active",
            Wallet.is_platform.is_(False),
        )
        .first()
    )

    if not result:
        card_not_found()

    card, user, business, wallet = result

    if (
        not valid_user(user)
        or not valid_business(business)
        or not valid_wallet(wallet)
    ):
        card_not_found()

    return {
        "verified": True,
        "card_type": "client",
        "card_number": card.card_number,
        "status": "active",
        "holder": {
            "name": user.nom,
            "firstname": user.prenom,
        },
        "business": {
            "name": business.name,
        },
    }
