from datetime import datetime, timedelta
from decimal import Decimal
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError

from database import get_db
from dependencies import get_current_user
from models.user import User
from models.boutique import (
    Business, Wallet, BusinessCard, WalletTransaction,
    BoutiqueConnectionPricing, BusinessContactRequest,
)
from utils.email import send_email_sync

router = APIRouter(
    prefix="/api/boutique/mise-en-relation",
    tags=["Boutique - Mise en relation"],
)


def verifier_user(user):
    if not user.is_admin and (
        not user.is_active or user.is_blocked or not user.is_validated
    ):
        raise HTTPException(403, "Compte inactif, non validé ou bloqué.")


def prix_actuel(db):
    config = db.query(BoutiqueConnectionPricing).filter(
        BoutiqueConnectionPricing.id == 1
    ).first()
    if not config:
        raise HTTPException(503, "Le tarif de mise en relation n'est pas encore configuré.")
    return Decimal(config.amount)


def verifier_carte_entreprise_active(db, business, verrouiller_portefeuille=False):
    carte = db.query(BusinessCard).filter(
        BusinessCard.business_id == business.id,
        BusinessCard.status == "active",
    ).with_for_update().first()

    if not carte:
        raise HTTPException(
            403,
            "Cette entreprise doit posséder une carte d'entreprise active."
        )

    requete = db.query(Wallet).filter(
        Wallet.id == carte.wallet_id,
        Wallet.business_id == business.id,
        Wallet.status == "active",
    )

    if verrouiller_portefeuille:
        requete = requete.with_for_update()

    wallet = requete.first()

    if not wallet:
        raise HTTPException(
            403,
            "Le portefeuille associé à la carte d'entreprise est indisponible."
        )

    return wallet


def notifier(email, sujet, message):
    if not email:
        return
    try:
        send_email_sync(email, sujet, message)
    except Exception as exc:
        # Le traitement financier ne doit pas être annulé par une panne email.
        print(f"[BOUTIQUE NOTIFICATION] {exc}")


def crediter_portefeuille_code(db, demande, business, montant, user_id):
    """Crédite le portefeuille institutionnel dans la transaction en cours."""
    if demande.platform_transaction_id is not None:
        raise HTTPException(409, "Le portefeuille CODE a déjà été crédité pour cette demande.")

    portefeuille = db.query(Wallet).filter(
        Wallet.is_platform.is_(True)
    ).with_for_update().first()

    if portefeuille is None:
        raise HTTPException(500, "Le portefeuille institutionnel CODE est introuvable.")

    if portefeuille.status != "active":
        raise HTTPException(503, "Le portefeuille institutionnel CODE est indisponible.")

    avant = Decimal(portefeuille.balance)
    apres = avant + Decimal(montant)

    portefeuille.balance = apres

    transaction_code = WalletTransaction(
        wallet_id=portefeuille.id,
        transaction_type="credit",
        amount=montant,
        balance_before=avant,
        balance_after=apres,
        reference="CONTACT-CODE-" + uuid4().hex.upper(),
        description=f"Commission CODE - Mise en relation n°{demande.id}",
        metadata_json={
            "contact_request_id": demande.id,
            "business_id": business.id,
            "operation": "business_contact_fee",
            "payer": demande.payer,
        },
        created_by=user_id,
    )
    db.add(transaction_code)
    db.flush()

    demande.platform_transaction_id = transaction_code.id


@router.get("/tarif")
def consulter_tarif(db: Session = Depends(get_db)):
    return {"amount": str(prix_actuel(db)), "currency": "CODE"}


@router.put("/admin/tarif")
def modifier_tarif(
    data: dict,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    verifier_user(user)
    if not user.is_admin:
        raise HTTPException(403, "Accès réservé aux administrateurs.")
    try:
        montant = Decimal(str(data.get("amount", "")))
    except Exception:
        raise HTTPException(400, "Montant invalide.")
    if not montant.is_finite() or montant <= 0:
        raise HTTPException(400, "Le tarif doit être supérieur à zéro.")

    config = db.query(BoutiqueConnectionPricing).filter(
        BoutiqueConnectionPricing.id == 1
    ).with_for_update().first()
    if not config:
        config = BoutiqueConnectionPricing(id=1, amount=montant, updated_by=user.id)
        db.add(config)
    else:
        config.amount = montant
        config.updated_by = user.id
        config.updated_at = datetime.utcnow()
    db.commit()
    return {"message": "Tarif mis à jour.", "amount": str(montant)}


@router.put("/entreprise/{business_id}/prise-en-charge")
def configurer_prise_en_charge(
    business_id: int,
    data: dict,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    verifier_user(user)
    business = db.query(Business).filter(Business.id == business_id).first()
    if not business:
        raise HTTPException(404, "Entreprise introuvable.")
    if business.owner_id != user.id and not user.is_admin:
        raise HTTPException(403, "Seul le responsable de l'entreprise peut modifier cette option.")

    enabled = data.get("enabled", False)
    if not isinstance(enabled, bool):
        raise HTTPException(400, "Le champ enabled doit être un booléen.")

    business.accept_connection_fees = enabled
    db.commit()
    return {
        "message": "Préférence enregistrée.",
        "accept_connection_fees": business.accept_connection_fees,
    }


@router.post("/entreprise/{business_id}/demander")
def demander_mise_en_relation(
    business_id: int,
    data: dict,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    verifier_user(user)
    business = db.query(Business).filter(
        Business.id == business_id,
        Business.status == "approved",
        Business.is_active.is_(True),
    ).with_for_update().first()
    if not business:
        raise HTTPException(404, "Entreprise introuvable ou inactive.")
    if business.owner_id == user.id:
        raise HTTPException(400, "Vous ne pouvez pas demander vos propres coordonnées.")

    payer = data.get("payer", "client")
    if payer not in ("client", "business"):
        raise HTTPException(400, "Mode de paiement invalide.")

    # Expirer les demandes en attente dont le délai est dépassé.
    maintenant = datetime.utcnow()
    db.query(BusinessContactRequest).filter(
        BusinessContactRequest.business_id == business.id,
        BusinessContactRequest.requester_id == user.id,
        BusinessContactRequest.status == "pending",
        BusinessContactRequest.expires_at <= maintenant,
    ).update(
        {"status": "expired", "processed_at": maintenant},
        synchronize_session=False,
    )
    db.flush()

    # Une demande déjà payée déverrouille durablement les coordonnées :
    # ne jamais débiter une seconde fois le même utilisateur pour cette entreprise.
    existante = db.query(BusinessContactRequest).filter(
        BusinessContactRequest.business_id == business.id,
        BusinessContactRequest.requester_id == user.id,
        BusinessContactRequest.status.in_(("pending", "paid")),
    ).order_by(BusinessContactRequest.created_at.desc()).first()

    if existante:
        if existante.status == "paid":
            return {
                "message": "Cette mise en relation est déjà payée. Les coordonnées sont accessibles.",
                "request_id": existante.id,
                "status": "paid",
                "amount": str(existante.amount),
                "already_paid": True,
            }
        if existante.payer != payer:
            raise HTTPException(
                409,
                "Une demande est déjà en attente pour cette entreprise. Attendez sa décision ou son expiration."
            )
        return {
            "message": "Une demande est déjà en attente pour cette entreprise.",
            "request_id": existante.id,
            "status": existante.status,
            "expires_at": existante.expires_at.isoformat(),
            "already_pending": True,
        }

    # La carte entreprise active autorise le parcours de mise en relation.
    # La carte personnelle du client n'est pas obligatoire.
    verifier_carte_entreprise_active(db, business)

    montant = prix_actuel(db)
    maintenant = datetime.utcnow()

    demande = BusinessContactRequest(
        business_id=business.id,
        requester_id=user.id,
        amount=montant,
        payer=payer,
        status="pending",
        expires_at=maintenant + timedelta(hours=24),
    )

    if payer == "business":
        if not business.accept_connection_fees:
            raise HTTPException(400, "Cette entreprise ne prend pas en charge les frais.")
        db.add(demande)
        db.commit()
        db.refresh(demande)

        notifier(
            business.email or business.owner.email,
            "CODE - Validation d'une mise en relation",
            f"Une personne souhaite vous contacter. Demande n°{demande.id}. "
            f"Frais à valider : {montant} CODE. "
            "Connectez-vous à votre espace Boutique CODE pour accepter ou refuser. "
            "Cette demande expire dans 24 heures."
        )
        return {
            "message": "Demande envoyée à l'entreprise pour validation du prélèvement.",
            "request_id": demande.id,
            "status": demande.status,
            "expires_at": demande.expires_at.isoformat(),
        }

    wallet = db.query(Wallet).filter(
        Wallet.user_id == user.id
    ).with_for_update().first()
    if not wallet or wallet.status != "active":
        raise HTTPException(403, "Un portefeuille personnel actif est nécessaire.")

    if Decimal(wallet.balance) < montant:
        raise HTTPException(400, "Solde insuffisant.")

    before = Decimal(wallet.balance)
    after = before - montant
    wallet.balance = after
    db.add(demande)
    db.flush()

    transaction = WalletTransaction(
        wallet_id=wallet.id,
        transaction_type="payment",
        amount=montant,
        balance_before=before,
        balance_after=after,
        reference="CONTACT-" + uuid4().hex.upper(),
        description=f"Mise en relation avec {business.name}",
        metadata_json={"contact_request_id": demande.id, "business_id": business.id},
        created_by=user.id,
    )
    db.add(transaction)
    db.flush()
    demande.transaction_id = transaction.id
    crediter_portefeuille_code(db, demande, business, montant, user.id)
    demande.status = "paid"
    demande.processed_at = maintenant
    try:
        db.commit()
        db.refresh(demande)
    except Exception:
        db.rollback()
        raise

    return {
        "message": "Paiement effectué. Les coordonnées sont maintenant accessibles.",
        "request_id": demande.id,
        "status": demande.status,
        "amount": str(montant),
    }



@router.get("/mes-demandes")
def mes_demandes(
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    verifier_user(user)

    maintenant = datetime.utcnow()

    # Expiration atomique : seules les demandes encore pending sont modifiées.
    db.query(BusinessContactRequest).filter(
        BusinessContactRequest.requester_id == user.id,
        BusinessContactRequest.status == "pending",
        BusinessContactRequest.expires_at <= maintenant,
    ).update(
        {
            "status": "expired",
            "processed_at": maintenant,
        },
        synchronize_session=False,
    )

    demandes = db.query(BusinessContactRequest).filter(
        BusinessContactRequest.requester_id == user.id
    ).order_by(BusinessContactRequest.created_at.desc()).all()

    resultat = [{
        "id": d.id,
        "business_id": d.business_id,
        "amount": str(d.amount),
        "payer": d.payer,
        "status": d.status,
        "expires_at": d.expires_at.isoformat(),
        "created_at": d.created_at.isoformat(),
    } for d in demandes]

    db.commit()
    return resultat


@router.get("/entreprise/{business_id}/demandes")
def demandes_entreprise(
    business_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    verifier_user(user)

    business = db.query(Business).filter(
        Business.id == business_id
    ).first()

    if not business:
        raise HTTPException(404, "Entreprise introuvable.")

    if business.owner_id != user.id and not user.is_admin:
        raise HTTPException(403, "Accès interdit.")

    maintenant = datetime.utcnow()

    # Même protection contre les modifications concurrentes.
    db.query(BusinessContactRequest).filter(
        BusinessContactRequest.business_id == business_id,
        BusinessContactRequest.payer == "business",
        BusinessContactRequest.status == "pending",
        BusinessContactRequest.expires_at <= maintenant,
    ).update(
        {
            "status": "expired",
            "processed_at": maintenant,
        },
        synchronize_session=False,
    )

    demandes = db.query(BusinessContactRequest).filter(
        BusinessContactRequest.business_id == business_id,
        BusinessContactRequest.payer == "business",
    ).order_by(BusinessContactRequest.created_at.desc()).all()

    resultat = [{
        "id": d.id,
        "requester_id": d.requester_id,
        "requester_name": f"{d.requester.prenom} {d.requester.nom}",
        "amount": str(d.amount),
        "status": d.status,
        "expires_at": d.expires_at.isoformat(),
    } for d in demandes]

    db.commit()
    return resultat


@router.post("/demande/{request_id}/decision")
def decider_demande(
    request_id: int,
    data: dict,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    verifier_user(user)
    demande = db.query(BusinessContactRequest).filter(
        BusinessContactRequest.id == request_id
    ).with_for_update().first()
    if not demande:
        raise HTTPException(404, "Demande introuvable.")

    business = db.query(Business).filter(Business.id == demande.business_id).first()
    if business.owner_id != user.id and not user.is_admin:
        raise HTTPException(403, "Accès réservé au responsable de l'entreprise.")
    if demande.payer != "business":
        raise HTTPException(400, "Cette demande est à la charge du client.")
    if demande.status != "pending":
        raise HTTPException(409, "Cette demande a déjà été traitée.")
    if demande.expires_at <= datetime.utcnow():
        demande.status = "expired"
        demande.processed_at = datetime.utcnow()
        db.commit()
        raise HTTPException(410, "Cette demande a expiré.")

    decision = data.get("decision")
    if decision == "reject":
        demande.status = "rejected"
        demande.processed_at = datetime.utcnow()
        db.commit()

        notifier(
            demande.requester.email,
            "CODE - Demande de mise en relation refusée",
            f"L'entreprise {business.name} a refusé votre demande de mise en relation. "
            "Aucun frais ne vous a été facturé. Vous pouvez consulter d'autres entreprises "
            "dans la Boutique CODE."
        )
        return {"message": "Demande refusée. Le client a été informé.", "status": demande.status}

    if decision != "approve":
        raise HTTPException(400, "Décision attendue : approve ou reject.")

    wallet = verifier_carte_entreprise_active(
        db, business, verrouiller_portefeuille=True
    )
    montant = Decimal(demande.amount)
    before = Decimal(wallet.balance)
    if before < montant:
        raise HTTPException(400, "Solde insuffisant dans le portefeuille entreprise.")

    after = before - montant
    wallet.balance = after
    transaction = WalletTransaction(
        wallet_id=wallet.id,
        transaction_type="payment",
        amount=montant,
        balance_before=before,
        balance_after=after,
        reference="CONTACT-BIZ-" + uuid4().hex.upper(),
        description=f"Prise en charge de la mise en relation n°{demande.id}",
        metadata_json={"contact_request_id": demande.id, "business_id": business.id},
        created_by=user.id,
    )
    db.add(transaction)
    db.flush()
    demande.transaction_id = transaction.id
    crediter_portefeuille_code(db, demande, business, montant, user.id)
    demande.status = "paid"
    demande.processed_at = datetime.utcnow()
    try:
        db.commit()
    except Exception:
        db.rollback()
        raise

    notifier(
        demande.requester.email,
        "CODE - Mise en relation validée",
        f"L'entreprise {business.name} a accepté de prendre en charge les frais. "
        "Vous pouvez maintenant consulter ses coordonnées dans votre espace Boutique CODE."
    )
    return {"message": "Prélèvement validé. Les coordonnées sont accessibles au client.", "status": "paid"}


@router.get("/demande/{request_id}/coordonnees")
def obtenir_coordonnees(
    request_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    verifier_user(user)
    demande = db.query(BusinessContactRequest).filter(
        BusinessContactRequest.id == request_id
    ).first()
    if not demande:
        raise HTTPException(404, "Demande introuvable.")

    business = db.query(Business).filter(Business.id == demande.business_id).first()
    autorise = (
        demande.status == "paid"
        and (demande.requester_id == user.id or business.owner_id == user.id or user.is_admin)
    )
    if not autorise:
        raise HTTPException(403, "Coordonnées verrouillées : mise en relation non payée.")

    return {
        "business_id": business.id,
        "name": business.name,
        "address": business.address,
        "city": business.city,
        "country": business.country,
        "telephone": business.telephone,
        "email": business.email,
    }
