from datetime import datetime, timedelta
from decimal import Decimal, InvalidOperation
from uuid import uuid4
import re

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError

from database import get_db
from dependencies import get_current_user
from models.user import User
from models.boutique import (
    Business, Wallet, BusinessCard, WalletTransaction
)
from models.boutique_music import (
    BoutiqueMusicVideo, BusinessMusicSelection, BoutiqueMusicPricing, BoutiqueMusicSettings
)

router = APIRouter(
    prefix="/api/boutique/musique",
    tags=["Boutique - Musique"],
)

DUREE_JOURS = 7


class VideoInput(BaseModel):
    title: str
    description: str | None = None
    youtube_video_id: str
    sort_order: int = 0
    is_active: bool = True


class PricingInput(BaseModel):
    amount: Decimal


class DefaultMusicInput(BaseModel):
    video_id: int


class SelectionInput(BaseModel):
    video_id: int
    idempotency_key: str = Field(min_length=8, max_length=80)


def verifier_user(user):
    if not user.is_admin and (
        not user.is_active or user.is_blocked or not user.is_validated
    ):
        raise HTTPException(403, "Compte inactif, non validé ou bloqué.")


def verifier_admin(user):
    verifier_user(user)
    if not user.is_admin:
        raise HTTPException(403, "Accès réservé à l'administration CODE.")


def verifier_entreprise(db, business_id, user, verrouiller=False):
    requete = db.query(Business).filter(Business.id == business_id)
    if verrouiller:
        requete = requete.with_for_update()

    business = requete.first()

    if not business:
        raise HTTPException(404, "Entreprise introuvable.")

    if not user.is_admin and business.owner_id != user.id:
        raise HTTPException(403, "Vous ne gérez pas cette entreprise.")

    if business.status != "approved" or not business.is_active:
        raise HTTPException(403, "Cette entreprise n'est pas encore active.")

    return business


def verifier_carte_et_wallet(db, business, verrouiller=True):
    requete_carte = db.query(BusinessCard).filter(
        BusinessCard.business_id == business.id,
        BusinessCard.status == "active",
    )

    if verrouiller:
        requete_carte = requete_carte.with_for_update()

    carte = requete_carte.first()

    if not carte:
        raise HTTPException(
            403, "Une carte d'entreprise active est nécessaire."
        )

    requete_wallet = db.query(Wallet).filter(
        Wallet.id == carte.wallet_id,
        Wallet.business_id == business.id,
        Wallet.status == "active",
        Wallet.is_platform.is_(False),
    )

    if verrouiller:
        requete_wallet = requete_wallet.with_for_update()

    wallet = requete_wallet.first()

    if not wallet:
        raise HTTPException(403, "Portefeuille entreprise indisponible.")

    return wallet


def desactiver_selections_expirees(db, business_id):
    maintenant = datetime.utcnow()

    selections = db.query(BusinessMusicSelection).filter(
        BusinessMusicSelection.business_id == business_id,
        BusinessMusicSelection.is_active.is_(True),
        BusinessMusicSelection.is_free.is_(False),
        BusinessMusicSelection.expires_at <= maintenant,
    ).with_for_update().all()

    for selection in selections:
        selection.is_active = False

    return bool(selections)


def selection_dict(selection, video):
    return {
        "id": selection.id,
        "business_id": selection.business_id,
        "video_id": video.id,
        "title": video.title,
        "description": video.description,
        "youtube_video_id": video.youtube_video_id,
        "is_active": selection.is_active,
        "is_free": selection.is_free,
        "amount_paid": str(selection.amount_paid),
        "started_at": selection.started_at.isoformat(),
        "expires_at": selection.expires_at.isoformat(),
        "wallet_transaction_id": selection.wallet_transaction_id,
    }


@router.get("/tarif")
def consulter_tarif(db: Session = Depends(get_db)):
    config = db.query(BoutiqueMusicPricing).filter(
        BoutiqueMusicPricing.id == 1
    ).first()

    if not config:
        raise HTTPException(503, "Tarif musical non configuré.")

    return {
        "amount": str(config.amount),
        "currency": "CODE",
        "duration_days": DUREE_JOURS,
    }


@router.put("/admin/tarif")
def modifier_tarif(
    payload: PricingInput,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    verifier_admin(user)

    try:
        montant = Decimal(payload.amount)
    except (InvalidOperation, TypeError):
        raise HTTPException(400, "Montant invalide.")

    if not montant.is_finite() or montant <= 0:
        raise HTTPException(400, "Le tarif doit être strictement positif.")

    if montant != montant.quantize(Decimal("0.01")):
        raise HTTPException(
            400,
            "Le tarif doit comporter au maximum deux chiffres après la virgule."
        )

    if montant > Decimal("9999999999999999.99"):
        raise HTTPException(400, "Montant trop élevé.")

    try:
        config = db.query(BoutiqueMusicPricing).filter(
            BoutiqueMusicPricing.id == 1
        ).with_for_update().first()

        if not config:
            config = BoutiqueMusicPricing(id=1, amount=montant)

        config.amount = montant
        config.updated_by = user.id
        db.add(config)
        db.commit()

        return {
            "message": "Tarif musical mis à jour.",
            "amount": str(montant),
            "currency": "CODE",
            "duration_days": DUREE_JOURS,
        }
    except Exception:
        db.rollback()
        raise


@router.get("/videos")
def lister_videos(db: Session = Depends(get_db)):
    videos = db.query(BoutiqueMusicVideo).filter(
        BoutiqueMusicVideo.is_active.is_(True)
    ).order_by(
        BoutiqueMusicVideo.sort_order.asc(),
        BoutiqueMusicVideo.id.desc(),
    ).all()

    return [
        {
            "id": v.id,
            "title": v.title,
            "description": v.description,
            "youtube_video_id": v.youtube_video_id,
        }
        for v in videos
    ]


@router.get("/admin/videos")
def lister_toutes_videos(
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    verifier_admin(user)

    videos = db.query(BoutiqueMusicVideo).order_by(
        BoutiqueMusicVideo.sort_order.asc(),
        BoutiqueMusicVideo.id.desc(),
    ).all()

    return [
        {
            "id": v.id,
            "title": v.title,
            "description": v.description,
            "youtube_video_id": v.youtube_video_id,
            "is_active": v.is_active,
            "sort_order": v.sort_order,
        }
        for v in videos
    ]


@router.post("/admin/videos")
def creer_video(
    payload: VideoInput,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    verifier_admin(user)

    titre = payload.title.strip()
    video_id = payload.youtube_video_id.strip()

    if not titre:
        raise HTTPException(400, "Le titre est obligatoire.")

    if not re.fullmatch(r"[A-Za-z0-9_-]{11}", video_id):
        raise HTTPException(400, "Identifiant YouTube invalide.")

    video = BoutiqueMusicVideo(
        title=titre,
        description=payload.description,
        youtube_video_id=video_id,
        sort_order=payload.sort_order,
        is_active=payload.is_active,
        created_by=user.id,
    )

    try:
        db.add(video)
        db.commit()
        db.refresh(video)
        return {"message": "Vidéo ajoutée.", "id": video.id}
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Cette vidéo YouTube existe déjà.")


@router.put("/admin/videos/{video_id}")
def modifier_video(
    video_id: int,
    payload: VideoInput,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    verifier_admin(user)

    video = db.query(BoutiqueMusicVideo).filter(
        BoutiqueMusicVideo.id == video_id
    ).first()

    if not video:
        raise HTTPException(404, "Vidéo introuvable.")

    titre = payload.title.strip()
    youtube_id = payload.youtube_video_id.strip()

    if not titre or not re.fullmatch(r"[A-Za-z0-9_-]{11}", youtube_id):
        raise HTTPException(400, "Titre ou identifiant YouTube invalide.")

    video.title = titre
    video.description = payload.description
    video.youtube_video_id = youtube_id
    video.sort_order = payload.sort_order
    video.is_active = payload.is_active

    try:
        db.commit()
        return {"message": "Vidéo mise à jour."}
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Cet identifiant YouTube est déjà utilisé.")


@router.delete("/admin/videos/{video_id}")
def desactiver_video(
    video_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    verifier_admin(user)

    video = db.query(BoutiqueMusicVideo).filter(
        BoutiqueMusicVideo.id == video_id
    ).first()

    if not video:
        raise HTTPException(404, "Vidéo introuvable.")

    # Désactivation douce : l'historique reste intact.
    video.is_active = False
    db.commit()

    return {"message": "Vidéo désactivée."}


@router.get("/entreprises/{business_id}/historique")
def historique_musique(
    business_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    verifier_user(user)
    business = verifier_entreprise(db, business_id, user)

    try:
        if desactiver_selections_expirees(db, business.id):
            db.commit()

        rows = db.query(
            BusinessMusicSelection, BoutiqueMusicVideo
        ).join(
            BoutiqueMusicVideo,
            BoutiqueMusicVideo.id == BusinessMusicSelection.video_id,
        ).filter(
            BusinessMusicSelection.business_id == business.id
        ).order_by(
            BusinessMusicSelection.created_at.desc()
        ).all()

        return [
            selection_dict(selection, video)
            for selection, video in rows
        ]
    except Exception:
        db.rollback()
        raise


@router.get("/entreprises/{business_id}/selection")
def selection_actuelle(
    business_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    verifier_user(user)
    business = verifier_entreprise(db, business_id, user)

    try:
        if desactiver_selections_expirees(db, business.id):
            db.commit()

        row = db.query(
            BusinessMusicSelection, BoutiqueMusicVideo
        ).join(
            BoutiqueMusicVideo,
            BoutiqueMusicVideo.id == BusinessMusicSelection.video_id,
        ).filter(
            BusinessMusicSelection.business_id == business.id,
            BusinessMusicSelection.is_active.is_(True),
            BusinessMusicSelection.is_free.is_(False),
        ).order_by(
            BusinessMusicSelection.expires_at.asc()
        ).first()

        if not row:
            return {"selection": None}

        return {"selection": selection_dict(*row)}
    except Exception:
        db.rollback()
        raise




@router.get("/admin/musique-gratuite")
def consulter_musique_gratuite(
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    verifier_admin(user)

    config = db.query(BoutiqueMusicSettings).filter(
        BoutiqueMusicSettings.id == 1
    ).first()

    if not config or not config.default_video_id:
        return {"default_music": None}

    video = db.query(BoutiqueMusicVideo).filter(
        BoutiqueMusicVideo.id == config.default_video_id
    ).first()

    return {
        "default_music": {
            "video_id": video.id,
            "title": video.title,
            "youtube_video_id": video.youtube_video_id,
        } if video else None
    }


@router.put("/admin/musique-gratuite")
def definir_musique_gratuite(
    payload: DefaultMusicInput,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    verifier_admin(user)

    video = db.query(BoutiqueMusicVideo).filter(
        BoutiqueMusicVideo.id == payload.video_id,
        BoutiqueMusicVideo.is_active.is_(True),
    ).first()

    if not video:
        raise HTTPException(404, "Vidéo active introuvable.")

    try:
        config = db.query(BoutiqueMusicSettings).filter(
            BoutiqueMusicSettings.id == 1
        ).with_for_update().first()

        if not config:
            config = BoutiqueMusicSettings(
                id=1,
                default_video_id=video.id,
                updated_by=user.id,
            )
            db.add(config)
        else:
            config.default_video_id = video.id
            config.updated_by = user.id
            config.updated_at = datetime.utcnow()

        db.commit()

        return {
            "message": "Musique gratuite commune mise à jour.",
            "default_music": {
                "video_id": video.id,
                "title": video.title,
                "youtube_video_id": video.youtube_video_id,
            },
        }
    except Exception:
        db.rollback()
        raise




@router.get("/public/entreprises/{business_id}/playlist")
def consulter_playlist_publique(
    business_id: int,
    db: Session = Depends(get_db),
):
    """
    Playlist publique d'une vitrine d'entreprise.
    Ne retourne aucune donnée financière ou privée.
    Ne modifie jamais les sélections expirées.
    """

    business = db.query(Business).filter(
        Business.id == business_id,
        Business.status == "approved",
        Business.is_active.is_(True),
    ).first()

    if not business:
        raise HTTPException(404, "Vitrine indisponible.")

    maintenant = datetime.utcnow()

    rows = db.query(
        BusinessMusicSelection,
        BoutiqueMusicVideo,
    ).join(
        BoutiqueMusicVideo,
        BoutiqueMusicVideo.id == BusinessMusicSelection.video_id,
    ).filter(
        BusinessMusicSelection.business_id == business.id,
        BusinessMusicSelection.is_active.is_(True),
        BusinessMusicSelection.is_free.is_(False),
        BusinessMusicSelection.expires_at > maintenant,
        BoutiqueMusicVideo.is_active.is_(True),
    ).order_by(
        BusinessMusicSelection.expires_at.asc(),
        BusinessMusicSelection.id.asc(),
    ).all()

    selections = [
        {
            "video_id": video.id,
            "title": video.title,
            "description": video.description,
            "youtube_video_id": video.youtube_video_id,
        }
        for selection, video in rows
    ]

    if selections:
        return {
            "mode": "paid",
            "selections": selections,
            "default_music": None,
        }

    config = db.query(BoutiqueMusicSettings).filter(
        BoutiqueMusicSettings.id == 1
    ).first()

    video = None

    if config and config.default_video_id:
        video = db.query(BoutiqueMusicVideo).filter(
            BoutiqueMusicVideo.id == config.default_video_id,
            BoutiqueMusicVideo.is_active.is_(True),
        ).first()

    return {
        "mode": "free",
        "selections": [],
        "default_music": {
            "video_id": video.id,
            "title": video.title,
            "description": video.description,
            "youtube_video_id": video.youtube_video_id,
        } if video else None,
    }


@router.get("/entreprises/{business_id}/playlist")
def consulter_playlist(
    business_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    verifier_user(user)
    business = verifier_entreprise(db, business_id, user)

    try:
        if desactiver_selections_expirees(db, business.id):
            db.commit()

        rows = db.query(
            BusinessMusicSelection, BoutiqueMusicVideo
        ).join(
            BoutiqueMusicVideo,
            BoutiqueMusicVideo.id == BusinessMusicSelection.video_id,
        ).filter(
            BusinessMusicSelection.business_id == business.id,
            BusinessMusicSelection.is_active.is_(True),
            BusinessMusicSelection.is_free.is_(False),
            BusinessMusicSelection.expires_at > datetime.utcnow(),
        ).order_by(
            BusinessMusicSelection.expires_at.asc()
        ).all()

        selections = [
            selection_dict(selection, video)
            for selection, video in rows
        ]

        if selections:
            return {
                "mode": "paid",
                "selections": selections,
                "default_music": None,
            }

        config = db.query(BoutiqueMusicSettings).filter(
            BoutiqueMusicSettings.id == 1
        ).first()

        video = None
        if config and config.default_video_id:
            video = db.query(BoutiqueMusicVideo).filter(
                BoutiqueMusicVideo.id == config.default_video_id,
                BoutiqueMusicVideo.is_active.is_(True),
            ).first()

        return {
            "mode": "free",
            "selections": [],
            "default_music": {
                "video_id": video.id,
                "title": video.title,
                "description": video.description,
                "youtube_video_id": video.youtube_video_id,
            } if video else None,
        }

    except Exception:
        db.rollback()
        raise


@router.post("/entreprises/{business_id}/selection")
def choisir_musique(
    business_id: int,
    payload: SelectionInput,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    verifier_user(user)

    if not re.fullmatch(r"[A-Za-z0-9_-]{8,80}", payload.idempotency_key):
        raise HTTPException(400, "Clé d'idempotence invalide.")

    reference_debit = (
        f"MUSIC-BIZ-{business_id}-{payload.idempotency_key}"
    )

    try:
        # Verrou de l'entreprise : sérialise les paiements de cette entreprise.
        business = verifier_entreprise(
            db, business_id, user, verrouiller=True
        )

        # Une répétition de la même requête ne doit jamais débiter deux fois.
        ancienne_transaction = db.query(WalletTransaction).filter(
            WalletTransaction.reference == reference_debit
        ).first()

        if ancienne_transaction:
            ancienne_selection = db.query(
                BusinessMusicSelection
            ).filter(
                BusinessMusicSelection.wallet_transaction_id
                == ancienne_transaction.id
            ).first()

            if not ancienne_selection:
                raise HTTPException(
                    409, "Paiement déjà enregistré, sélection à vérifier."
                )

            ancienne_video = db.query(BoutiqueMusicVideo).filter(
                BoutiqueMusicVideo.id == ancienne_selection.video_id
            ).first()

            return {
                "message": "Cette demande a déjà été traitée.",
                "selection": selection_dict(
                    ancienne_selection, ancienne_video
                ),
                "idempotent": True,
            }

        video = db.query(BoutiqueMusicVideo).filter(
            BoutiqueMusicVideo.id == payload.video_id,
            BoutiqueMusicVideo.is_active.is_(True),
        ).first()

        if not video:
            raise HTTPException(404, "Vidéo indisponible.")

        config = db.query(BoutiqueMusicPricing).filter(
            BoutiqueMusicPricing.id == 1
        ).with_for_update().first()

        if not config or Decimal(config.amount) <= 0:
            raise HTTPException(503, "Tarif musical indisponible.")

        montant = Decimal(config.amount)

        wallet = verifier_carte_et_wallet(db, business, verrouiller=True)

        portefeuille_code = db.query(Wallet).filter(
            Wallet.is_platform.is_(True),
            Wallet.status == "active",
        ).with_for_update().first()

        if not portefeuille_code:
            raise HTTPException(
                503, "Portefeuille institutionnel CODE indisponible."
            )

        solde_avant = Decimal(wallet.balance)
        if solde_avant < montant:
            raise HTTPException(
                400,
                f"Solde insuffisant. Solde : {solde_avant} CODE ; "
                f"tarif : {montant} CODE."
            )

        # Chaque abonnement payant conserve sa propre période de validité.
        maintenant = datetime.utcnow()

        deja_active = db.query(BusinessMusicSelection).filter(
            BusinessMusicSelection.business_id == business.id,
            BusinessMusicSelection.video_id == video.id,
            BusinessMusicSelection.is_active.is_(True),
            BusinessMusicSelection.is_free.is_(False),
            BusinessMusicSelection.expires_at > maintenant,
        ).first()

        if deja_active:
            raise HTTPException(
                409, "Cette musique est déjà active pour votre entreprise."
            )

        # Débit du portefeuille entreprise.
        solde_apres = solde_avant - montant
        wallet.balance = solde_apres

        transaction_debit = WalletTransaction(
            wallet_id=wallet.id,
            transaction_type="payment",
            amount=montant,
            balance_before=solde_avant,
            balance_after=solde_apres,
            reference=reference_debit,
            description=f"Abonnement musique Boutique - {video.title}",
            metadata_json={
                "operation": "business_music_selection",
                "business_id": business.id,
                "video_id": video.id,
                "duration_days": DUREE_JOURS,
                "payer": "business",
            },
            created_by=user.id,
        )
        db.add(transaction_debit)
        db.flush()

        # Crédit du portefeuille institutionnel CODE.
        code_avant = Decimal(portefeuille_code.balance)
        code_apres = code_avant + montant
        portefeuille_code.balance = code_apres

        transaction_code = WalletTransaction(
            wallet_id=portefeuille_code.id,
            transaction_type="credit",
            amount=montant,
            balance_before=code_avant,
            balance_after=code_apres,
            reference="MUSIC-CODE-" + uuid4().hex.upper(),
            description=f"Revenu CODE - Musique entreprise {business.id}",
            metadata_json={
                "operation": "business_music_selection",
                "business_id": business.id,
                "video_id": video.id,
                "debit_transaction_id": transaction_debit.id,
            },
            created_by=user.id,
        )
        db.add(transaction_code)
        db.flush()

        transaction_debit.metadata_json = {
            **(transaction_debit.metadata_json or {}),
            "platform_transaction_id": transaction_code.id,
        }

        selection = BusinessMusicSelection(
            business_id=business.id,
            video_id=video.id,
            is_active=True,
            is_free=False,
            amount_paid=montant,
            started_at=maintenant,
            expires_at=maintenant + timedelta(days=DUREE_JOURS),
            wallet_transaction_id=transaction_debit.id,
            selected_by=user.id,
        )
        db.add(selection)
        db.flush()

        db.commit()
        db.refresh(selection)

        return {
            "message": "Musique activée avec succès.",
            "selection": selection_dict(selection, video),
            "amount_paid": str(montant),
            "currency": "CODE",
            "duration_days": DUREE_JOURS,
            "expires_at": selection.expires_at.isoformat(),
            "idempotent": False,
        }

    except HTTPException:
        db.rollback()
        raise
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            409,
            "Conflit lors de la sélection. Vérifiez l'historique avant de réessayer."
        )
    except Exception:
        db.rollback()
        raise
