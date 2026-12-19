import os
import secrets
from io import BytesIO
from datetime import datetime, timezone
from decimal import Decimal
from xml.sax.saxutils import escape

import httpx
import qrcode

from fastapi import (
    APIRouter, Depends, HTTPException, status
)
from fastapi.responses import StreamingResponse
from jose import jwt, JWTError
from pydantic import BaseModel, Field, ConfigDict
from sqlalchemy.orm import Session

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import (
    SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, Image
)
from reportlab.lib.utils import ImageReader

from database import get_db
from dependencies import SECRET_KEY, ALGORITHM, get_current_user
from models.user import User
from models.boutique import Business, Wallet
from models.boutique_receipts import (
    BusinessReceiptRequest,
    BusinessReceipt,
    BusinessReceiptEvent,
)


router = APIRouter(
    prefix="/api/boutique/receipts",
    tags=["Boutique - Reçus commerciaux"]
)



# ==========================================================
# SCHEMAS
# ==========================================================

class ReceiptRequestCreate(BaseModel):
    business_id: int
    customer_name: str = Field(min_length=2, max_length=200)
    customer_email: str | None = Field(default=None, max_length=255)
    customer_phone: str | None = Field(default=None, max_length=50)
    description: str = Field(min_length=3, max_length=5000)
    amount: Decimal = Field(gt=0, max_digits=18, decimal_places=2)
    currency: str = Field(default="FCFA", min_length=1, max_length=10)
    payment_method: str = Field(min_length=2, max_length=80)
    payment_reference: str | None = Field(default=None, max_length=150)
    payment_date: datetime


class ReceiptReject(BaseModel):
    reason: str = Field(min_length=3, max_length=1000)


# ==========================================================
# CONTRÔLES
# ==========================================================

def verifier_compte_proprietaire(user):
    # Pas de privilège spécial pour les administrateurs :
    # seule l'identité du propriétaire réel est acceptée.
    if (
        not user.is_active
        or user.is_blocked
        or not user.is_validated
    ):
        raise HTTPException(
            403,
            "Le compte propriétaire est inactif, bloqué ou non validé."
        )


def obtenir_entreprise_active(db, business_id):
    business = db.query(Business).filter(
        Business.id == business_id,
        Business.status == "approved",
        Business.is_active.is_(True)
    ).first()

    if not business:
        raise HTTPException(
            404,
            "Entreprise approuvée et active introuvable."
        )

    if not business.stamp_url:
        raise HTTPException(
            409,
            "Cette entreprise ne possède pas de cachet enregistré."
        )

    return business


def verifier_proprietaire(db, business_id, user):
    verifier_compte_proprietaire(user)

    business = db.query(Business).filter(
        Business.id == business_id,
        Business.owner_id == user.id,
        Business.status == "approved",
        Business.is_active.is_(True)
    ).first()

    if not business:
        raise HTTPException(
            404,
            "Entreprise introuvable ou accès réservé à son propriétaire."
        )

    return business


def enregistrer_evenement(
    db,
    request_id,
    event_type,
    actor_user_id=None,
    receipt_id=None,
    details=None
):
    db.add(BusinessReceiptEvent(
        request_id=request_id,
        receipt_id=receipt_id,
        actor_user_id=actor_user_id,
        event_type=event_type,
        details=details or {}
    ))


def demande_dict(item):
    return {
        "id": item.id,
        "business_id": item.business_id,
        "customer_user_id": item.customer_user_id,
        "customer_name": item.customer_name,
        "customer_email": item.customer_email,
        "customer_phone": item.customer_phone,
        "description": item.description,
        "amount": str(item.amount),
        "currency": item.currency,
        "payment_method": item.payment_method,
        "payment_reference": item.payment_reference,
        "payment_date": item.payment_date.isoformat(),
        "proof_url": item.proof_url,
        "status": item.status,
        "confirmed_at": (
            item.confirmed_at.isoformat()
            if item.confirmed_at else None
        ),
        "rejection_reason": item.rejection_reason,
        "created_at": item.created_at.isoformat()
    }


def recu_dict(item):
    return {
        "id": item.id,
        "request_id": item.request_id,
        "business_id": item.business_id,
        "receipt_number": item.receipt_number,
        "customer_name": item.customer_name,
        "description": item.description,
        "amount": str(item.amount),
        "currency": item.currency,
        "payment_method": item.payment_method,
        "payment_reference": item.payment_reference,
        "payment_date": item.payment_date.isoformat(),
        "status": item.status,
        "issued_at": item.issued_at.isoformat(),
        "pdf_url": item.pdf_url
    }


# ==========================================================
# 1. LE CLIENT DEMANDE UN REÇU
# ==========================================================

@router.post("/requests", status_code=201)
def creer_demande_recu(
    data: ReceiptRequestCreate,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user)
):
    # Compte obligatoirement actif, non bloqué et validé.
    if not user.is_active or user.is_blocked or not user.is_validated:
        raise HTTPException(
            status_code=403,
            detail="Votre compte doit être actif et validé pour demander un reçu."
        )

    # Lecture seule : aucun portefeuille n'est créé.
    portefeuille = db.query(Wallet).filter(
        Wallet.user_id == user.id,
        Wallet.business_id.is_(None),
        Wallet.is_platform.is_(False),
        Wallet.status == "active"
    ).first()

    if portefeuille is None:
        raise HTTPException(
            status_code=403,
            detail="Vous devez posséder un portefeuille personnel CODE actif pour demander un reçu."
        )

    business = obtenir_entreprise_active(db, data.business_id)

    # Les dates avec fuseau sont converties en UTC.
    # Les dates sans fuseau sont considérées comme UTC.
    payment_date = data.payment_date
    if payment_date.tzinfo is not None and payment_date.utcoffset() is not None:
        payment_date = payment_date.astimezone(timezone.utc).replace(tzinfo=None)

    if payment_date > datetime.utcnow():
        raise HTTPException(
            400,
            "La date du paiement ne peut pas être dans le futur."
        )

    if not data.customer_name.strip() or not data.description.strip():
        raise HTTPException(400, "Informations client et description obligatoires.")

    demande = BusinessReceiptRequest(
        business_id=business.id,
        customer_user_id=user.id if user else None,
        customer_name=data.customer_name.strip(),
        customer_email=data.customer_email.strip() if data.customer_email else None,
        customer_phone=data.customer_phone.strip() if data.customer_phone else None,
        description=data.description.strip(),
        amount=data.amount,
        currency=data.currency.strip().upper(),
        payment_method=data.payment_method.strip(),
        payment_reference=(
            data.payment_reference.strip()
            if data.payment_reference else None
        ),
        payment_date=payment_date,
        status="pending"
    )

    try:
        db.add(demande)
        db.flush()

        enregistrer_evenement(
            db,
            request_id=demande.id,
            event_type="created",
            actor_user_id=user.id if user else None,
            details={
                "origin": "customer_request",
                "payment_method": data.payment_method.strip()
            }
        )

        db.commit()
        db.refresh(demande)

        return {
            "message": "Demande de reçu transmise à l'entreprise.",
            "request": demande_dict(demande)
        }

    except Exception:
        db.rollback()
        raise


# ==========================================================
# 2. LE CLIENT CONSULTE SES DEMANDES
# ==========================================================

@router.get("/requests/mine")
def mes_demandes(
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user)
):
    demandes = db.query(BusinessReceiptRequest).filter(
        BusinessReceiptRequest.customer_user_id == user.id
    ).order_by(
        BusinessReceiptRequest.created_at.desc()
    ).all()

    return [demande_dict(item) for item in demandes]


# ==========================================================
# 3. LE PROPRIETAIRE CONSULTE LES DEMANDES
# ==========================================================

@router.get("/business/{business_id}/requests")
def demandes_entreprise(
    business_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user)
):
    verifier_proprietaire(db, business_id, user)

    demandes = db.query(BusinessReceiptRequest).filter(
        BusinessReceiptRequest.business_id == business_id
    ).order_by(
        BusinessReceiptRequest.created_at.desc()
    ).all()

    return [demande_dict(item) for item in demandes]


# ==========================================================
# 4. LE PROPRIETAIRE CONFIRME ET EMET LE REÇU
# ==========================================================

@router.post("/requests/{request_id}/confirm")
def confirmer_demande(
    request_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user)
):
    demande = db.query(BusinessReceiptRequest).filter(
        BusinessReceiptRequest.id == request_id
    ).with_for_update().first()

    if not demande:
        raise HTTPException(404, "Demande de reçu introuvable.")

    business = verifier_proprietaire(
        db,
        demande.business_id,
        user
    )

    if demande.status != "pending":
        raise HTTPException(
            409,
            "Cette demande a déjà été traitée."
        )

    if not business.stamp_url:
        raise HTTPException(
            409,
            "Impossible d'émettre le reçu : cachet de l'entreprise absent."
        )

    maintenant = datetime.utcnow()

    token = secrets.token_urlsafe(32)
    numero = (
        f"CODE-REC-{business.id}-"
        f"{maintenant.strftime('%Y%m%d')}-"
        f"{secrets.token_hex(4).upper()}"
    )

    try:
        demande.status = "confirmed"
        demande.business_confirmed_by = user.id
        demande.confirmed_at = maintenant
        demande.updated_at = maintenant

        db.flush()

        recu = BusinessReceipt(
            request_id=demande.id,
            business_id=business.id,
            receipt_number=numero,
            verification_token=token,
            customer_name=demande.customer_name,
            customer_email=demande.customer_email,
            customer_phone=demande.customer_phone,
            description=demande.description,
            amount=demande.amount,
            currency=demande.currency,
            payment_method=demande.payment_method,
            payment_reference=demande.payment_reference,
            payment_date=demande.payment_date,
            stamp_url_snapshot=business.stamp_url,
            stamp_public_id_snapshot=business.stamp_public_id,
            status="issued",
            issued_at=maintenant
        )

        db.add(recu)
        db.flush()

        enregistrer_evenement(
            db,
            request_id=demande.id,
            receipt_id=recu.id,
            event_type="confirmed",
            actor_user_id=user.id,
            details={
                "confirmation": "Encaissement confirmé par le propriétaire."
            }
        )

        enregistrer_evenement(
            db,
            request_id=demande.id,
            receipt_id=recu.id,
            event_type="issued",
            actor_user_id=user.id,
            details={"receipt_number": numero}
        )

        db.commit()
        db.refresh(recu)

        return {
            "message": "Paiement confirmé. Reçu commercial émis.",
            "receipt": recu_dict(recu),
            "verification_path": (
                f"/api/boutique/receipts/verify/{token}"
            ),
            "pdf_path": (
                f"/api/boutique/receipts/{recu.id}/pdf"
            )
        }

    except Exception:
        db.rollback()
        raise


# ==========================================================
# 5. LE PROPRIETAIRE REJETTE UNE DEMANDE
# ==========================================================

@router.post("/requests/{request_id}/reject")
def rejeter_demande(
    request_id: int,
    data: ReceiptReject,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user)
):
    demande = db.query(BusinessReceiptRequest).filter(
        BusinessReceiptRequest.id == request_id
    ).with_for_update().first()

    if not demande:
        raise HTTPException(404, "Demande introuvable.")

    verifier_proprietaire(db, demande.business_id, user)

    if demande.status != "pending":
        raise HTTPException(409, "Cette demande a déjà été traitée.")

    demande.status = "rejected"
    demande.rejection_reason = data.reason.strip()
    demande.updated_at = datetime.utcnow()

    enregistrer_evenement(
        db,
        request_id=demande.id,
        event_type="rejected",
        actor_user_id=user.id,
        details={"reason": data.reason.strip()}
    )

    db.commit()

    return {"message": "Demande rejetée.", "request_id": demande.id}


# ==========================================================
# 6. LE PROPRIETAIRE CONSULTE LES RECUS
# ==========================================================

@router.get("/business/{business_id}")
def recus_entreprise(
    business_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user)
):
    verifier_proprietaire(db, business_id, user)

    recus = db.query(BusinessReceipt).filter(
        BusinessReceipt.business_id == business_id
    ).order_by(
        BusinessReceipt.issued_at.desc()
    ).all()

    return [recu_dict(item) for item in recus]


# ==========================================================
# 7. ANNULATION D'UN REÇU : HISTORIQUE CONSERVE
# ==========================================================

@router.post("/{receipt_id}/void")
def annuler_recu(
    receipt_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user)
):
    recu = db.query(BusinessReceipt).filter(
        BusinessReceipt.id == receipt_id
    ).with_for_update().first()

    if not recu:
        raise HTTPException(404, "Reçu introuvable.")

    verifier_proprietaire(db, recu.business_id, user)

    if recu.status != "issued":
        raise HTTPException(409, "Ce reçu n'est plus actif.")

    recu.status = "void"

    enregistrer_evenement(
        db,
        request_id=recu.request_id,
        receipt_id=recu.id,
        event_type="voided",
        actor_user_id=user.id,
        details={"reason": "Annulation par le propriétaire."}
    )

    db.commit()

    return {
        "message": "Reçu annulé. Son historique est conservé.",
        "receipt_number": recu.receipt_number,
        "status": recu.status
    }


# ==========================================================
# 8. VERIFICATION PUBLIQUE PAR QR CODE
# ==========================================================

@router.get("/verify/{token}")
def verifier_recu(
    token: str,
    db: Session = Depends(get_db)
):
    recu = db.query(BusinessReceipt).filter(
        BusinessReceipt.verification_token == token
    ).first()

    if not recu:
        raise HTTPException(404, "Reçu inexistant ou code invalide.")

    business = db.query(Business).filter(
        Business.id == recu.business_id
    ).first()

    return {
        "authentic": recu.status == "issued",
        "status": recu.status,
        "receipt_number": recu.receipt_number,
        "business_name": business.name if business else "Entreprise",
        "description": recu.description,
        "amount": str(recu.amount),
        "currency": recu.currency,
        "issued_at": recu.issued_at.isoformat(),
        "message": (
            "Reçu commercial authentique."
            if recu.status == "issued"
            else "Ce reçu a été annulé."
        )
    }


# ==========================================================
# 9. GENERATION PDF ET QR CODE
# ==========================================================

def generer_pdf(recu, business):
    buffer = BytesIO()

    document = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        rightMargin=22 * mm,
        leftMargin=22 * mm,
        topMargin=20 * mm,
        bottomMargin=20 * mm
    )

    styles = getSampleStyleSheet()

    # Échapper les données dynamiques avant leur insertion dans Paragraph.
    safe = lambda value: escape(str(value if value is not None else ""))

    titre = ParagraphStyle(
        "ReceiptTitle",
        parent=styles["Title"],
        fontSize=20,
        textColor=colors.HexColor("#17365D"),
        spaceAfter=12
    )

    alerte_annulation = ParagraphStyle(
        "ReceiptCancelled",
        parent=styles["Normal"],
        fontSize=16,
        leading=20,
        alignment=1,
        textColor=colors.white,
        backColor=colors.HexColor("#B00020"),
        borderPadding=10,
        spaceAfter=15
    )

    normal = styles["Normal"]
    elements = []

    if recu.status == "void":
        elements.append(
            Paragraph(
                "ANNULÉ — DOCUMENT NON VALABLE",
                alerte_annulation
            )
        )

    elements.extend([
        Paragraph("REÇU COMMERCIAL", titre),
        Paragraph(
            f"<b>{safe(business.name)}</b>",
            styles["Heading2"]
        ),
        Paragraph(
            f"{safe(business.profession)}<br/>"
            f"{safe(business.address)} "
            f"{safe(business.city)}<br/>"
            f"Téléphone : {safe(business.telephone or 'Non renseigné')}",
            normal
        ),
        Spacer(1, 12),
        Paragraph(
            f"<b>Numéro du reçu :</b> {safe(recu.receipt_number)}",
            normal
        ),
        Paragraph(
            f"<b>Date d'émission :</b> "
            f"{recu.issued_at.strftime('%d/%m/%Y %H:%M')}",
            normal
        ),
        Spacer(1, 15)
    ])

    lignes = [
        ("DÉSIGNATION", recu.description),
        ("Client", recu.customer_name),
        ("Date du paiement", recu.payment_date.strftime("%d/%m/%Y %H:%M")),
        ("Mode de paiement", recu.payment_method),
        ("Référence du paiement", recu.payment_reference or "Non renseignée"),
        ("Montant encaissé", f"{recu.amount} {recu.currency}"),
    ]

    donnees = [
        [
            Paragraph(f"<b>{safe(libelle)}</b>", normal),
            Paragraph(safe(valeur), normal)
        ]
        for libelle, valeur in lignes
    ]

    tableau = Table(donnees, colWidths=[48 * mm, 105 * mm])
    tableau.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (0, -1), colors.HexColor("#EAF0F6")),
        ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#B7C9D6")),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("PADDING", (0, 0), (-1, -1), 9),
    ]))

    elements.extend([tableau, Spacer(1, 20)])

    # Cachet obligatoire : le PDF ne doit pas être émis sans lui.
    if not recu.stamp_url_snapshot:
        raise HTTPException(503, "Cachet indisponible pour ce reçu.")

    try:
        response = httpx.get(
            recu.stamp_url_snapshot,
            timeout=15,
            follow_redirects=True
        )
        response.raise_for_status()

        stamp = Image(
            BytesIO(response.content),
            width=38 * mm,
            height=38 * mm,
            kind="proportional"
        )
        elements.append(stamp)

    except Exception:
        raise HTTPException(
            503,
            "Impossible de récupérer le cachet de l'entreprise."
        )

    base_url = os.getenv("PUBLIC_API_BASE_URL", "").rstrip("/")

    if not base_url:
        raise HTTPException(
            503,
            "PUBLIC_API_BASE_URL doit être configurée pour générer le QR code."
        )

    verification_url = (
        f"{base_url}/api/boutique/receipts/verify/"
        f"{recu.verification_token}"
    )

    qr = qrcode.make(verification_url)
    qr_buffer = BytesIO()
    qr.save(qr_buffer, format="PNG")
    qr_buffer.seek(0)

    elements.extend([
        Spacer(1, 12),
        Paragraph(
            "Scannez ce QR code pour vérifier l'authenticité du reçu.",
            normal
        ),
        Image(qr_buffer, width=35 * mm, height=35 * mm),
        Spacer(1, 12),
        Paragraph(
            (
                "ATTENTION : ce reçu a été annulé et ne constitue plus "
                "une preuve de validité."
                if recu.status == "void"
                else "Ce document confirme un encaissement déclaré et "
                     "confirmé par le propriétaire de l'entreprise."
            ),
            styles["Italic"]
        )
    ])

    document.build(elements)
    buffer.seek(0)

    return buffer


@router.get("/{receipt_id}/pdf")
def telecharger_pdf(
    receipt_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user)
):
    recu = db.query(BusinessReceipt).filter(
        BusinessReceipt.id == receipt_id
    ).first()

    if not recu:
        raise HTTPException(404, "Reçu introuvable.")

    autorise = (
        recu.request_id is not None
        and db.query(BusinessReceiptRequest).filter(
            BusinessReceiptRequest.id == recu.request_id,
            BusinessReceiptRequest.customer_user_id == user.id
        ).first() is not None
    )

    if not autorise:
        business = db.query(Business).filter(
            Business.id == recu.business_id,
            Business.owner_id == user.id
        ).first()
        autorise = business is not None

    if not autorise:
        raise HTTPException(403, "Accès interdit à ce reçu.")

    business = db.query(Business).filter(
        Business.id == recu.business_id
    ).first()

    if not business:
        raise HTTPException(404, "Entreprise introuvable.")

    pdf = generer_pdf(recu, business)

    filename = f"{recu.receipt_number}.pdf"

    return StreamingResponse(
        pdf,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"'
        }
    )
