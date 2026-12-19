from datetime import datetime, timedelta
from decimal import Decimal, ROUND_HALF_UP
from secrets import token_hex
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError
from passlib.context import CryptContext

from database import get_db
from dependencies import get_current_user
from models.user import User
from models.boutique import (
    Wallet,
    PersonalCard,
    WalletTransaction,
    WalletRechargeRequest,
)
from schemas.boutique import (
    RechargeRequestSchema,
    RechargeApprovalSchema,
    RejectionSchema,
    WalletPinSetupSchema,
    WalletPinConsultSchema,
)

router = APIRouter(prefix="/api/boutique", tags=["Boutique CODE"])

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")


# ==========================================================
# SÉCURITÉ
# ==========================================================

def verifier_utilisateur(user: User):
    # Les administrateurs conservent l'accès prioritaire,
    # conformément aux règles d'authentification de CODE.
    if user.is_admin:
        return

    if (
        not user.is_active
        or user.is_blocked
        or not user.is_validated
    ):
        raise HTTPException(
            status_code=403,
            detail="Votre compte doit être actif, validé et non bloqué."
        )


def verifier_admin(user: User):
    verifier_utilisateur(user)

    if not user.is_admin:
        raise HTTPException(
            status_code=403,
            detail="Accès réservé aux administrateurs."
        )


def format_montant(value):
    return str(Decimal(value).quantize(Decimal("0.01")))


# ==========================================================
# CRÉATION AUTOMATIQUE DU PORTEFEUILLE PERSONNEL
# ==========================================================

def obtenir_portefeuille_personnel(db: Session, user_id: int):
    wallet = db.query(Wallet).filter(
        Wallet.user_id == user_id
    ).first()

    if wallet:
        return wallet

    wallet = Wallet(
        user_id=user_id,
        business_id=None,
        balance=Decimal("0.00"),
        currency="CODE",
        status="active",
    )

    try:
        with db.begin_nested():
            db.add(wallet)
            db.flush()
        return wallet

    except IntegrityError:
        # Un autre processus a éventuellement créé le portefeuille.
        wallet = db.query(Wallet).filter(
            Wallet.user_id == user_id
        ).first()

        if wallet:
            return wallet

        raise HTTPException(
            status_code=409,
            detail="Impossible de créer le portefeuille."
        )


def obtenir_portefeuille_actif(db: Session, user_id: int):
    wallet = db.query(Wallet).filter(
        Wallet.user_id == user_id
    ).first()

    if not wallet:
        raise HTTPException(
            status_code=404,
            detail="Aucun portefeuille personnel trouvé."
        )

    if wallet.status != "active":
        raise HTTPException(
            status_code=403,
            detail="Votre portefeuille n'est pas actif."
        )

    return wallet


# ==========================================================

# PORTEFEUILLE PERSONNEL
# ==========================================================

@router.get("/wallet/status")
def statut_portefeuille(
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    verifier_utilisateur(user)
    wallet = obtenir_portefeuille_personnel(db, user.id)
    db.commit()

    return {
        "exists": True,
        "has_pin": bool(wallet.pin_hash),
        "status": wallet.status,
    }


@router.post("/wallet/set-pin")
def definir_pin_portefeuille(
    data: WalletPinSetupSchema,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    verifier_utilisateur(user)

    if data.pin != data.confirmation:
        raise HTTPException(400, "Les codes PIN ne correspondent pas.")

    wallet = db.query(Wallet).filter(
        Wallet.user_id == user.id,
        Wallet.business_id.is_(None),
        Wallet.is_platform.is_(False),
    ).with_for_update().first()

    if not wallet:
        wallet = obtenir_portefeuille_personnel(db, user.id)

    if wallet.pin_hash:
        raise HTTPException(
            409,
            "Un PIN existe déjà. Une procédure sécurisée de modification sera nécessaire."
        )

    wallet.pin_hash = pwd_context.hash(data.pin)
    wallet.pin_set_at = datetime.utcnow()
    wallet.pin_failed_attempts = 0
    wallet.pin_locked_until = None

    db.commit()

    return {"message": "PIN créé avec succès.", "has_pin": True}


def verifier_pin_portefeuille(db: Session, user_id: int, pin: str):
    wallet = db.query(Wallet).filter(
        Wallet.user_id == user_id,
        Wallet.business_id.is_(None),
        Wallet.is_platform.is_(False),
    ).with_for_update().first()

    if not wallet:
        raise HTTPException(404, "Portefeuille personnel introuvable.")

    if wallet.status != "active":
        raise HTTPException(403, "Portefeuille non actif.")

    if not wallet.pin_hash:
        raise HTTPException(428, "Vous devez d'abord créer votre PIN.")

    now = datetime.utcnow()

    if wallet.pin_locked_until and wallet.pin_locked_until > now:
        remaining = int((wallet.pin_locked_until - now).total_seconds())
        raise HTTPException(
            423,
            f"Portefeuille verrouillé. Réessayez dans {remaining} secondes."
        )

    if not pwd_context.verify(pin, wallet.pin_hash):
        wallet.pin_failed_attempts = (wallet.pin_failed_attempts or 0) + 1

        if wallet.pin_failed_attempts >= 5:
            wallet.pin_failed_attempts = 0
            wallet.pin_locked_until = now + timedelta(minutes=15)

        locked = wallet.pin_locked_until is not None
        db.commit()

        if locked:
            raise HTTPException(423, "Cinq tentatives incorrectes. PIN verrouillé pendant 15 minutes.")

        raise HTTPException(
            401,
            f"PIN incorrect. Tentative {wallet.pin_failed_attempts}/5."
        )

    wallet.pin_failed_attempts = 0
    wallet.pin_locked_until = None
    db.commit()

    return wallet


@router.post("/wallet/consult")
def consulter_portefeuille_securise(
    data: WalletPinConsultSchema,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    verifier_utilisateur(user)
    wallet = verifier_pin_portefeuille(db, user.id, data.pin)

    transactions = db.query(WalletTransaction).filter(
        WalletTransaction.wallet_id == wallet.id
    ).order_by(
        WalletTransaction.created_at.desc()
    ).limit(100).all()

    return {
        "id": wallet.id,
        "balance": format_montant(wallet.balance),
        "currency": wallet.currency,
        "symbol": "C̸",
        "status": wallet.status,
        "transactions": [
            {
                "id": t.id,
                "type": t.transaction_type,
                "amount": format_montant(t.amount),
                "balance_before": format_montant(t.balance_before),
                "balance_after": format_montant(t.balance_after),
                "description": t.description,
                "reference": t.reference,
                "created_at": t.created_at.isoformat(),
            }
            for t in transactions
        ],
    }


@router.get("/wallet")
def consulter_portefeuille_legacy():
    raise HTTPException(
        405,
        "Consultation protégée. Utilisez POST /wallet/consult."
    )


# ==========================================================

# CARTE PERSONNELLE
# ==========================================================

@router.post("/personal-card/request")
def demander_carte_personnelle(
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    verifier_utilisateur(user)

    # Verrouille l'utilisateur pour empêcher les demandes simultanées
    # de créer plusieurs cartes personnelles.
    utilisateur_verrouille = db.query(User).filter(
        User.id == user.id
    ).with_for_update().first()

    if not utilisateur_verrouille:
        raise HTTPException(404, "Utilisateur introuvable.")

    wallet = obtenir_portefeuille_personnel(db, user.id)

    existing = db.query(PersonalCard).filter(
        PersonalCard.user_id == user.id,
        PersonalCard.status.in_(["pending", "active"])
    ).first()

    if existing:
        db.commit()
        return {
            "message": "Vous possédez déjà une carte en attente ou active.",
            "card_id": existing.id,
            "status": existing.status,
        }

    card = PersonalCard(
        user_id=user.id,
        wallet_id=wallet.id,
        status="pending",
    )

    db.add(card)
    db.commit()
    db.refresh(card)

    return {
        "message": "Demande de carte personnelle envoyée.",
        "card_id": card.id,
        "status": card.status,
        "wallet_id": wallet.id,
    }


@router.get("/personal-card")
def consulter_carte_personnelle(
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    verifier_utilisateur(user)

    cards = db.query(PersonalCard).filter(
        PersonalCard.user_id == user.id
    ).order_by(PersonalCard.created_at.desc()).all()

    return [
        {
            "id": card.id,
            "card_number": card.card_number,
            "status": card.status,
            "requested_at": card.requested_at.isoformat(),
            "validated_at": (
                card.validated_at.isoformat()
                if card.validated_at else None
            ),
        }
        for card in cards
    ]


# ==========================================================
# ADMIN : CARTES PERSONNELLES
# ==========================================================

@router.get("/admin/personal-cards/pending")
def cartes_personnelles_en_attente(
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    verifier_admin(user)

    cards = db.query(PersonalCard).filter(
        PersonalCard.status == "pending"
    ).order_by(PersonalCard.requested_at.asc()).all()

    return [
        {
            "id": card.id,
            "user_id": card.user_id,
            "wallet_id": card.wallet_id,
            "card_number": card.card_number,
            "status": card.status,
            "requested_at": card.requested_at.isoformat(),
        }
        for card in cards
    ]


@router.post("/admin/personal-cards/{card_id}/approve")
def approuver_carte_personnelle(
    card_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    verifier_admin(user)

    card = db.query(PersonalCard).filter(
        PersonalCard.id == card_id
    ).with_for_update().first()

    if not card:
        raise HTTPException(404, "Carte introuvable.")

    if card.status != "pending":
        raise HTTPException(
            409,
            "Cette demande a déjà été traitée."
        )

    wallet = db.query(Wallet).filter(
        Wallet.id == card.wallet_id
    ).with_for_update().first()

    if not wallet or wallet.status != "active":
        raise HTTPException(
            409,
            "Le portefeuille associé n'est pas actif."
        )

    card.status = "active"
    card.card_number = "CD-P-" + token_hex(8).upper()
    card.validated_at = datetime.utcnow()
    card.validated_by = user.id

    db.commit()

    return {
        "message": "Carte personnelle approuvée.",
        "card_id": card.id,
        "card_number": card.card_number,
        "status": card.status,
        "symbol": "C̸",
    }


@router.post("/admin/personal-cards/{card_id}/reject")
def rejeter_carte_personnelle(
    card_id: int,
    data: RejectionSchema,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    verifier_admin(user)

    card = db.query(PersonalCard).filter(
        PersonalCard.id == card_id
    ).with_for_update().first()

    if not card:
        raise HTTPException(404, "Carte introuvable.")

    if card.status != "pending":
        raise HTTPException(
            409,
            "Cette demande a déjà été traitée."
        )

    card.status = "rejected"
    card.validated_at = datetime.utcnow()
    card.validated_by = user.id

    db.commit()

    return {
        "message": "Demande de carte rejetée.",
        "card_id": card.id,
        "reason": data.reason,
    }


# ==========================================================

# CONSULTATION DES TRANSACTIONS
# ==========================================================

@router.post("/transactions/consult")
def historique_transactions_securise(
    data: WalletPinConsultSchema,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    verifier_utilisateur(user)

    wallet = verifier_pin_portefeuille(db, user.id, data.pin)

    transactions = db.query(WalletTransaction).filter(
        WalletTransaction.wallet_id == wallet.id
    ).order_by(
        WalletTransaction.created_at.desc()
    ).limit(100).all()

    return [
        {
            "id": t.id,
            "type": t.transaction_type,
            "amount": format_montant(t.amount),
            "balance_before": format_montant(t.balance_before),
            "balance_after": format_montant(t.balance_after),
            "description": t.description,
            "reference": t.reference,
            "created_at": t.created_at.isoformat(),
        }
        for t in transactions
    ]


@router.get("/transactions")
def historique_transactions_legacy():
    raise HTTPException(
        405,
        "Historique protégé. Utilisez POST /transactions/consult."
    )


# ==========================================================

# CLIENT : DEMANDE DE RECHARGE
# ==========================================================

@router.post("/recharges/request")
def demander_recharge(
    data: RechargeRequestSchema,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    verifier_utilisateur(user)

    wallet = obtenir_portefeuille_personnel(db, user.id)

    if wallet.status != "active":
        raise HTTPException(
            403,
            "Votre portefeuille n'est pas actif."
        )

    request = WalletRechargeRequest(
        wallet_id=wallet.id,
        requested_amount=data.requested_amount,
        approved_amount=None,
        status="pending",
        payment_method=data.payment_method,
        payment_reference=data.payment_reference,
        notes=data.notes,
    )

    db.add(request)
    db.commit()
    db.refresh(request)

    return {
        "message": "Demande de recharge envoyée.",
        "request_id": request.id,
        "requested_amount": format_montant(
            request.requested_amount
        ),
        "status": request.status,
    }


@router.get("/recharges/my-requests")
def mes_demandes_recharge(
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    verifier_utilisateur(user)

    wallet = obtenir_portefeuille_personnel(db, user.id)

    requests = db.query(WalletRechargeRequest).filter(
        WalletRechargeRequest.wallet_id == wallet.id
    ).order_by(
        WalletRechargeRequest.requested_at.desc()
    ).all()

    db.commit()

    return [
        {
            "id": item.id,
            "requested_amount": format_montant(
                item.requested_amount
            ),
            "approved_amount": (
                format_montant(item.approved_amount)
                if item.approved_amount is not None else None
            ),
            "status": item.status,
            "payment_method": item.payment_method,
            "payment_reference": item.payment_reference,
            "notes": item.notes,
            "requested_at": item.requested_at.isoformat(),
            "reviewed_at": (
                item.reviewed_at.isoformat()
                if item.reviewed_at else None
            ),
        }
        for item in requests
    ]


# ==========================================================
# ADMIN : DEMANDES DE RECHARGE
# ==========================================================

@router.get("/admin/recharges/pending")
def recharges_en_attente(
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    verifier_admin(user)

    requests = db.query(WalletRechargeRequest).filter(
        WalletRechargeRequest.status == "pending"
    ).order_by(
        WalletRechargeRequest.requested_at.asc()
    ).all()

    return [
        {
            "id": item.id,
            "wallet_id": item.wallet_id,
            "requested_amount": format_montant(
                item.requested_amount
            ),
            "payment_method": item.payment_method,
            "payment_reference": item.payment_reference,
            "notes": item.notes,
            "requested_at": item.requested_at.isoformat(),
        }
        for item in requests
    ]


# ==========================================================
# ADMIN : APPROBATION ET CRÉDIT
# ==========================================================

@router.post("/admin/recharges/{request_id}/approve")
def approuver_recharge(
    request_id: int,
    data: RechargeApprovalSchema,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    verifier_admin(user)

    request = db.query(WalletRechargeRequest).filter(
        WalletRechargeRequest.id == request_id
    ).with_for_update().first()

    if not request:
        raise HTTPException(404, "Demande de recharge introuvable.")

    if request.status != "pending":
        raise HTTPException(
            409,
            "Cette demande a déjà été traitée. Aucun nouveau crédit."
        )

    wallet = db.query(Wallet).filter(
        Wallet.id == request.wallet_id
    ).with_for_update().first()

    if not wallet:
        raise HTTPException(404, "Portefeuille introuvable.")

    if wallet.status != "active":
        raise HTTPException(403, "Portefeuille non actif.")

    amount = data.approved_amount.quantize(
        Decimal("0.01"),
        rounding=ROUND_HALF_UP
    )

    if amount <= 0:
        raise HTTPException(400, "Montant invalide.")

    if amount > request.requested_amount:
        raise HTTPException(
            400,
            "Le montant approuvé ne peut pas dépasser le montant demandé."
        )

    before = wallet.balance
    after = before + amount

    wallet.balance = after

    transaction = WalletTransaction(
        wallet_id=wallet.id,
        transaction_type="recharge",
        amount=amount,
        balance_before=before,
        balance_after=after,
        reference="RECH-" + uuid4().hex.upper(),
        description="Recharge approuvée par l'administration",
        metadata_json={
            "recharge_request_id": request.id,
            "requested_amount": str(request.requested_amount),
            "approved_amount": str(amount),
        },
        created_by=user.id,
    )

    request.approved_amount = amount
    request.status = "approved"
    request.reviewed_at = datetime.utcnow()
    request.reviewed_by = user.id

    if data.notes:
        request.notes = data.notes

    db.add(transaction)

    try:
        db.commit()
    except Exception:
        db.rollback()
        raise HTTPException(
            500,
            "Échec du crédit. Aucune validation confirmée."
        )

    return {
        "message": "Recharge approuvée et portefeuille crédité.",
        "request_id": request.id,
        "transaction_id": transaction.id,
        "approved_amount": format_montant(amount),
        "balance_before": format_montant(before),
        "balance_after": format_montant(after),
        "symbol": "C̸",
    }


# ==========================================================
# ADMIN : REJET DE RECHARGE
# ==========================================================

@router.post("/admin/recharges/{request_id}/reject")
def rejeter_recharge(
    request_id: int,
    data: RejectionSchema,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    verifier_admin(user)

    request = db.query(WalletRechargeRequest).filter(
        WalletRechargeRequest.id == request_id
    ).with_for_update().first()

    if not request:
        raise HTTPException(404, "Demande introuvable.")

    if request.status != "pending":
        raise HTTPException(
            409,
            "Cette demande a déjà été traitée."
        )

    request.status = "rejected"
    request.reviewed_at = datetime.utcnow()
    request.reviewed_by = user.id

    if data.reason:
        request.notes = data.reason

    db.commit()

    return {
        "message": "Demande de recharge rejetée.",
        "request_id": request.id,
        "status": request.status,
    }
