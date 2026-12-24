import asyncio
from datetime import datetime, timedelta
from typing import Dict, Set
import json
import os
import re
import httpx
from io import BytesIO
from uuid import uuid4

import cloudinary
import cloudinary.uploader
from fastapi import UploadFile, File, Form

from fastapi import (
    APIRouter, Depends, HTTPException, WebSocket,
    WebSocketDisconnect, status
)
from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError

from database import get_db, SessionLocal
from dependencies import get_current_user, SECRET_KEY, ALGORITHM
from jose import jwt, JWTError

from models.user import User
from models.boutique import BusinessContactRequest
from models.communication import (
    CommunicationConversation,
    CommunicationMessage,
    CommunicationCall,
    CommunicationAttachment,
)
from schemas.communication import (
    ConversationResponse,
    MessageCreate,
    MessageResponse,
    CallCreate,
    CallResponse,
)

router = APIRouter(
    prefix="/api/communication",
    tags=["CODE Communication"],
)


# ============================================================
# CONNEXIONS WEBSOCKET
# ============================================================

class CommunicationConnectionManager:
    def __init__(self):
        self.connections: Dict[int, Set[WebSocket]] = {}

    async def connect(self, conversation_id: int, websocket: WebSocket):
        self.connections.setdefault(conversation_id, set()).add(websocket)

    def disconnect(self, conversation_id: int, websocket: WebSocket):
        self.connections.get(conversation_id, set()).discard(websocket)

    async def broadcast(self, conversation_id: int, event: dict):
        sockets = list(self.connections.get(conversation_id, set()))

        for socket in sockets:
            try:
                await socket.send_json(event)
            except Exception:
                self.disconnect(conversation_id, socket)

    async def send_to_others(
        self,
        conversation_id: int,
        sender: WebSocket,
        event: dict,
    ):
        sockets = list(self.connections.get(conversation_id, set()))

        for socket in sockets:
            if socket is sender:
                continue

            try:
                await socket.send_json(event)
            except Exception:
                self.disconnect(conversation_id, socket)


manager = CommunicationConnectionManager()


# ============================================================
# SECURITE ET AUTORISATION
# ============================================================

def verifier_compte(user: User):
    if (
        not user.is_active
        or user.is_blocked
        or not user.is_validated
    ):
        raise HTTPException(
            status_code=403,
            detail="Votre compte doit être actif, validé et non bloqué.",
        )


def verifier_mise_en_relation(
    request_id: int,
    user: User,
    db: Session,
):
    """
    Autorise exclusivement le client demandeur et le propriétaire
    de l'entreprise, après paiement effectif.

    expires_at ne rend pas une relation payée caduque.
    Aucun privilège administrateur ne permet de participer
    à la conversation à la place des deux acteurs.
    """

    verifier_compte(user)

    relation = (
        db.query(BusinessContactRequest)
        .filter(BusinessContactRequest.id == request_id)
        .first()
    )

    if not relation or relation.status != "paid":
        raise HTTPException(
            status_code=403,
            detail="La mise en relation doit être payée avant toute communication.",
        )

    business = relation.business

    if not business:
        raise HTTPException(status_code=404, detail="Entreprise introuvable.")

    client_id = relation.requester_id
    owner_id = business.owner_id

    if user.id not in (client_id, owner_id):
        raise HTTPException(
            status_code=403,
            detail="Vous ne faites pas partie des participants autorisés.",
        )

    return relation, business, client_id, owner_id


def obtenir_conversation(
    conversation_id: int,
    user: User,
    db: Session,
):
    conversation = (
        db.query(CommunicationConversation)
        .filter(CommunicationConversation.id == conversation_id)
        .first()
    )

    if not conversation:
        raise HTTPException(status_code=404, detail="Conversation introuvable.")

    relation, business, client_id, owner_id = verifier_mise_en_relation(
        conversation.contact_request_id, user, db
    )

    # Vérification supplémentaire contre une incohérence de données.
    if (
        conversation.business_id != business.id
        or conversation.client_id != client_id
        or conversation.business_owner_id != owner_id
    ):
        raise HTTPException(
            status_code=403,
            detail="Les participants de cette conversation ne correspondent plus à la relation.",
        )

    if conversation.status != "active":
        raise HTTPException(status_code=403, detail="Cette conversation est fermée.")

    return conversation


# ============================================================
# OUVERTURE ET LISTE DES CONVERSATIONS
# ============================================================

@router.post(
    "/conversations/{request_id}",
    response_model=ConversationResponse,
)
def ouvrir_conversation(
    request_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    relation, business, client_id, owner_id = verifier_mise_en_relation(
        request_id, user, db
    )

    conversation = (
        db.query(CommunicationConversation)
        .filter(
            CommunicationConversation.contact_request_id == request_id
        )
        .first()
    )

    if conversation:
        if (
            conversation.business_id != business.id
            or conversation.client_id != client_id
            or conversation.business_owner_id != owner_id
        ):
            raise HTTPException(
                status_code=403,
                detail="Incohérence des participants de la conversation.",
            )
        if conversation.status != "active":
            raise HTTPException(status_code=403, detail="Conversation fermée.")
        return conversation

    conversation = CommunicationConversation(
        contact_request_id=request_id,
        business_id=business.id,
        client_id=client_id,
        business_owner_id=owner_id,
        status="active",
    )

    db.add(conversation)
    db.commit()
    db.refresh(conversation)

    return conversation


@router.get("/conversations")
def lister_conversations(
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    verifier_compte(user)

    conversations = (
        db.query(CommunicationConversation)
        .filter(
            CommunicationConversation.status == "active",
            (
                (CommunicationConversation.client_id == user.id)
                | (CommunicationConversation.business_owner_id == user.id)
            ),
        )
        .order_by(CommunicationConversation.updated_at.desc())
        .all()
    )

    resultat = []

    for conversation in conversations:
        try:
            obtenir_conversation(conversation.id, user, db)
            resultat.append(conversation)
        except HTTPException:
            continue

    return resultat


# ============================================================
# MESSAGES TEXTE ET HISTORIQUE
# ============================================================

@router.get(
    "/conversations/{conversation_id}/messages",
    response_model=list[MessageResponse],
)
def historique_messages(
    conversation_id: int,
    limit: int = 50,
    before_id: int | None = None,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    conversation = obtenir_conversation(conversation_id, user, db)

    limit = max(1, min(limit, 100))

    query = db.query(CommunicationMessage).filter(
        CommunicationMessage.conversation_id == conversation.id,
        CommunicationMessage.deleted_at.is_(None),
    )

    if before_id:
        query = query.filter(CommunicationMessage.id < before_id)

    messages = (
        query.order_by(CommunicationMessage.id.desc())
        .limit(limit)
        .all()[::-1]
    )

    resultat = []

    for message in messages:
        attachment = (
            db.query(CommunicationAttachment)
            .filter(CommunicationAttachment.message_id == message.id)
            .first()
        )

        item = {
            "id": message.id,
            "conversation_id": message.conversation_id,
            "sender_id": message.sender_id,
            "message_type": message.message_type,
            "content": message.content,
            "created_at": message.created_at,
            "attachment": None,
        }

        if attachment:
            item["attachment"] = {
                "id": attachment.id,
                "url": message.content,
                "filename": attachment.original_filename,
                "mime_type": attachment.mime_type,
                "file_size": attachment.file_size,
            }

        resultat.append(item)

    return resultat


@router.post(
    "/conversations/{conversation_id}/messages",
    response_model=MessageResponse,
)
async def envoyer_message(
    conversation_id: int,
    payload: MessageCreate,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    conversation = obtenir_conversation(conversation_id, user, db)

    contenu = payload.content.strip()

    if not contenu:
        raise HTTPException(status_code=400, detail="Message vide.")

    message = CommunicationMessage(
        conversation_id=conversation.id,
        sender_id=user.id,
        message_type="text",
        content=contenu,
    )

    conversation.updated_at = datetime.utcnow()

    db.add(message)
    db.commit()
    db.refresh(message)

    await manager.broadcast(
        conversation.id,
        {
            "type": "new_message",
            "message": {
                "id": message.id,
                "conversation_id": message.conversation_id,
                "sender_id": message.sender_id,
                "message_type": message.message_type,
                "content": message.content,
                "created_at": message.created_at.isoformat(),
            },
        },
    )

    return message




# ============================================================
# PIECES JOINTES : IMAGES, DOCUMENTS ET MESSAGES VOCAUX
# ============================================================

MAX_ATTACHMENT_SIZE = 20 * 1024 * 1024
MAX_VOICE_SIZE = 12 * 1024 * 1024

ALLOWED_FILES = {
    ".jpg": ("image/jpeg", "image"),
    ".jpeg": ("image/jpeg", "image"),
    ".png": ("image/png", "image"),
    ".webp": ("image/webp", "image"),
    ".pdf": ("application/pdf", "raw"),
    ".docx": ("application/vnd.openxmlformats-officedocument.wordprocessingml.document", "raw"),
    ".xlsx": ("application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "raw"),
    ".pptx": ("application/vnd.openxmlformats-officedocument.presentationml.presentation", "raw"),
    ".txt": ("text/plain", "raw"),
    ".mp3": ("audio/mpeg", "video"),
    ".wav": ("audio/wav", "video"),
    ".ogg": ("audio/ogg", "video"),
    ".webm": ("audio/webm", "video"),
    ".m4a": ("audio/mp4", "video"),
}


def _detecter_signature(contenu: bytes, extension: str) -> bool:
    if extension in (".jpg", ".jpeg"):
        return contenu.startswith(b"\xff\xd8\xff")
    if extension == ".png":
        return contenu.startswith(b"\x89PNG\r\n\x1a\n")
    if extension == ".webp":
        return (
            len(contenu) >= 12
            and contenu[:4] == b"RIFF"
            and contenu[8:12] == b"WEBP"
        )
    if extension == ".pdf":
        return contenu.startswith(b"%PDF-")
    if extension in (".docx", ".xlsx", ".pptx"):
        return contenu.startswith(b"PK\x03\x04")
    if extension == ".txt":
        try:
            contenu.decode("utf-8")
            return True
        except UnicodeDecodeError:
            return False
    if extension == ".mp3":
        return contenu.startswith(b"ID3") or (
            len(contenu) > 1
            and contenu[0] == 0xFF
            and (contenu[1] & 0xE0) == 0xE0
        )
    if extension == ".wav":
        return (
            len(contenu) >= 12
            and contenu[:4] == b"RIFF"
            and contenu[8:12] == b"WAVE"
        )
    if extension == ".ogg":
        return contenu.startswith(b"OggS")
    if extension == ".webm":
        return contenu.startswith(b"\x1a\x45\xdf\xa3")
    if extension == ".m4a":
        return len(contenu) >= 12 and contenu[4:8] == b"ftyp"
    return False


def _configurer_cloudinary_communication():
    valeurs = (
        os.getenv("CLOUDINARY_CLOUD_NAME"),
        os.getenv("CLOUDINARY_API_KEY"),
        os.getenv("CLOUDINARY_API_SECRET"),
    )
    if not all(valeurs):
        raise HTTPException(
            status_code=500,
            detail="Configuration Cloudinary incomplète.",
        )

    cloudinary.config(
        cloud_name=valeurs[0],
        api_key=valeurs[1],
        api_secret=valeurs[2],
        secure=True,
    )


@router.post(
    "/conversations/{conversation_id}/attachments",
)
async def communication_upload_attachment(
    conversation_id: int,
    file: UploadFile = File(...),
    message_type: str = Form(...),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    # Autorisation impérative avant tout stockage externe.
    conversation = obtenir_conversation(conversation_id, user, db)

    if message_type not in ("image", "document", "voice"):
        raise HTTPException(
            status_code=400,
            detail="Type de pièce jointe non autorisé.",
        )

    filename = os.path.basename(file.filename or "fichier")
    extension = os.path.splitext(filename)[1].lower()

    if extension not in ALLOWED_FILES:
        raise HTTPException(
            status_code=415,
            detail="Format de fichier non autorisé.",
        )

    mime_type, resource_type = ALLOWED_FILES[extension]

    if message_type == "image" and resource_type != "image":
        raise HTTPException(400, "Ce fichier n'est pas une image.")
    if message_type == "voice" and resource_type != "video":
        raise HTTPException(400, "Ce fichier n'est pas un fichier audio.")
    if message_type == "document" and resource_type != "raw":
        raise HTTPException(400, "Ce fichier n'est pas un document.")

    contenu = await file.read(MAX_ATTACHMENT_SIZE + 1)

    try:
        if not contenu:
            raise HTTPException(400, "Le fichier est vide.")

        limite = MAX_VOICE_SIZE if message_type == "voice" else MAX_ATTACHMENT_SIZE

        if len(contenu) > limite:
            raise HTTPException(413, "Fichier trop volumineux.")

        if not _detecter_signature(contenu, extension):
            raise HTTPException(
                415,
                detail="Le contenu réel du fichier ne correspond pas à son extension.",
            )

        # Le type MIME déclaré par le navigateur n'est pas considéré
        # comme une preuve de sécurité.
        _configurer_cloudinary_communication()

        public_id = (
            f"code_communication/{conversation.id}/"
            f"{uuid4().hex}"
        )

        if resource_type == "raw":
            public_id += extension

        resultat = cloudinary.uploader.upload(
            BytesIO(contenu),
            public_id=public_id,
            resource_type=resource_type,
            overwrite=False,
            unique_filename=False,
        )

        secure_url = resultat.get("secure_url")
        stored_public_id = resultat.get("public_id")

        if not secure_url or not stored_public_id:
            raise RuntimeError("Cloudinary n'a pas retourné les informations attendues.")

        message = CommunicationMessage(
            conversation_id=conversation.id,
            sender_id=user.id,
            message_type=message_type,
            content=secure_url,
        )
        db.add(message)
        db.flush()

        attachment = CommunicationAttachment(
            message_id=message.id,
            storage_provider="cloudinary",
            storage_public_id=stored_public_id,
            resource_type=resource_type,
            original_filename=filename[:255],
            mime_type=mime_type,
            file_size=len(contenu),
        )
        db.add(attachment)

        conversation.updated_at = datetime.utcnow()
        db.commit()
        db.refresh(message)
        db.refresh(attachment)

        payload = {
            "id": message.id,
            "conversation_id": message.conversation_id,
            "sender_id": message.sender_id,
            "message_type": message.message_type,
            "content": secure_url,
            "created_at": message.created_at.isoformat(),
            "attachment": {
                "id": attachment.id,
                "url": secure_url,
                "filename": attachment.original_filename,
                "mime_type": attachment.mime_type,
                "file_size": attachment.file_size,
            },
        }

        await manager.broadcast(
            conversation.id,
            {
                "type": "new_message",
                "message": payload,
            },
        )

        return payload

    except HTTPException:
        db.rollback()
        raise
    except Exception:
        db.rollback()

        # Nettoyage Cloudinary si le stockage a réussi mais que
        # l'enregistrement en base a échoué.
        try:
            if "stored_public_id" in locals():
                cloudinary.uploader.destroy(
                    stored_public_id,
                    resource_type=resource_type,
                    invalidate=True,
                )
        except Exception:
            pass

        raise HTTPException(
            status_code=500,
            detail="Impossible d'enregistrer la pièce jointe.",
        )
    finally:
        await file.close()



# ============================================================


# ============================================================
# IDENTIFIANTS TURNIX POUR LES APPELS WEBRTC
# ============================================================

@router.get("/calls/{call_id}/ice-credentials")
async def obtenir_identifiants_ice(
    call_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    # Vérifier que l'appel existe.
    appel = (
        db.query(CommunicationCall)
        .filter(CommunicationCall.id == call_id)
        .first()
    )

    if not appel:
        raise HTTPException(status_code=404, detail="Appel introuvable.")

    # Vérifier que l'utilisateur appartient à la conversation
    # et que la mise en relation est toujours autorisée.
    conversation = obtenir_conversation(
        appel.conversation_id, user, db
    )

    # Sécurité : seuls l'appelant et le destinataire
    # peuvent obtenir les identifiants temporaires TURN.
    if user.id not in (appel.caller_id, appel.receiver_id):
        raise HTTPException(
            status_code=403,
            detail="Vous ne participez pas à cet appel.",
        )

    if appel.status not in ("ringing", "accepted"):
        raise HTTPException(
            status_code=409,
            detail="Cet appel n'est plus actif.",
        )

    token = os.getenv("TURNIX_API_TOKEN", "").strip()

    if not token:
        print("Configuration Turnix absente : TURNIX_API_TOKEN.")
        raise HTTPException(
            status_code=500,
            detail="Le service de communication n'est pas configuré.",
        )

    payload = {
        "ttl": 3600,
        "room": f"code-call-{appel.id}",
        "initiator_client": f"user-{appel.caller_id}",
        "receiver_client": f"user-{appel.receiver_id}",
    }

    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
    }

    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            response = await client.post(
                "https://turnix.io/api/v1/credentials/ice",
                headers=headers,
                json=payload,
            )

        if response.status_code == 429:
            raise HTTPException(
                status_code=503,
                detail="Limite mensuelle de relais TURN atteinte.",
            )

        if response.status_code == 401:
            print("Turnix : token API refusé (401).")
            raise HTTPException(
                status_code=502,
                detail="Authentification du service TURN impossible.",
            )

        if response.status_code != 200:
            print(
                "Turnix : erreur HTTP",
                response.status_code,
            )
            raise HTTPException(
                status_code=502,
                detail="Impossible d'obtenir les paramètres de connexion.",
            )

        data = response.json()
        ice_servers = data.get("iceServers")
        expires_at = data.get("expiresAt")

        if not isinstance(ice_servers, list) or not ice_servers:
            raise ValueError("Réponse ICE invalide.")

        if not expires_at:
            raise ValueError("Date d'expiration ICE absente.")

        return {
            "iceServers": ice_servers,
            "expiresAt": expires_at,
        }

    except HTTPException:
        raise
    except httpx.TimeoutException:
        print("Turnix : délai de réponse dépassé.")
        raise HTTPException(
            status_code=504,
            detail="Le service TURN ne répond pas actuellement.",
        )
    except Exception:
        print("Turnix : erreur lors de la récupération des identifiants ICE.")
        raise HTTPException(
            status_code=502,
            detail="Erreur pendant la préparation de la connexion audio/vidéo.",
        )


# APPELS AUDIO ET VIDEO
# ============================================================

@router.post(
    "/conversations/{conversation_id}/calls",
    response_model=CallResponse,
)
async def creer_appel(
    conversation_id: int,
    payload: CallCreate,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    conversation = obtenir_conversation(conversation_id, user, db)

    receiver_id = (
        conversation.business_owner_id
        if user.id == conversation.client_id
        else conversation.client_id
    )

    appel_en_cours = (
        db.query(CommunicationCall)
        .filter(
            CommunicationCall.conversation_id == conversation.id,
            CommunicationCall.status.in_(["ringing", "accepted"]),
        )
        .first()
    )

    if appel_en_cours:
        raise HTTPException(
            status_code=409,
            detail="Un appel est déjà en cours dans cette conversation.",
        )

    appel = CommunicationCall(
        conversation_id=conversation.id,
        caller_id=user.id,
        receiver_id=receiver_id,
        call_type=payload.call_type,
        status="ringing",
    )

    try:
        db.add(appel)
        db.commit()
        db.refresh(appel)
    except IntegrityError as exc:
        db.rollback()

        constraint_name = getattr(
            getattr(exc.orig, "diag", None),
            "constraint_name",
            None,
        )

        if constraint_name == (
            "uq_communication_calls_one_active_per_conversation"
        ):
            raise HTTPException(
                status_code=409,
                detail="Un appel est déjà en cours dans cette conversation.",
            )

        raise

    await manager.broadcast(
        conversation.id,
        {
            "type": "incoming_call",
            "call": {
                "id": appel.id,
                "caller_id": appel.caller_id,
                "receiver_id": appel.receiver_id,
                "call_type": appel.call_type,
                "status": appel.status,
            },
        },
    )

    return appel


@router.patch("/calls/{call_id}/status")
async def modifier_statut_appel(
    call_id: int,
    nouveau_statut: str,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    verifier_compte(user)

    appel = (
        db.query(CommunicationCall)
        .filter(CommunicationCall.id == call_id)
        .first()
    )

    if not appel:
        raise HTTPException(status_code=404, detail="Appel introuvable.")

    conversation = obtenir_conversation(
        appel.conversation_id, user, db
    )

    if user.id not in (appel.caller_id, appel.receiver_id):
        raise HTTPException(status_code=403, detail="Accès refusé.")

    transitions = {
        "accepted": ("ringing", appel.receiver_id),
        "rejected": ("ringing", appel.receiver_id),
        "cancelled": ("ringing", appel.caller_id),
        "ended": ("accepted", None),
    }

    if nouveau_statut not in transitions:
        raise HTTPException(status_code=400, detail="Statut invalide.")

    ancien_statut, acteur_autorise = transitions[nouveau_statut]

    if acteur_autorise is not None and user.id != acteur_autorise:
        raise HTTPException(
            status_code=403,
            detail="Seul le participant concerné peut effectuer cette action.",
        )

    maintenant = datetime.utcnow()

    valeurs = {"status": nouveau_statut}

    if nouveau_statut == "accepted":
        valeurs["answered_at"] = maintenant

    if nouveau_statut in ("rejected", "cancelled", "ended"):
        valeurs["ended_at"] = maintenant

    try:
        # UPDATE conditionnel : PostgreSQL garantit l'atomicité.
        nombre_modifie = (
            db.query(CommunicationCall)
            .filter(
                CommunicationCall.id == call_id,
                CommunicationCall.status == ancien_statut,
            )
            .update(valeurs, synchronize_session=False)
        )

        if nombre_modifie != 1:
            db.rollback()
            raise HTTPException(
                status_code=409,
                detail="Cet appel a déjà changé d'état. Actualisez la conversation.",
            )

        db.commit()
        db.refresh(appel)

    except HTTPException:
        raise
    except Exception:
        db.rollback()
        raise

    await manager.broadcast(
        conversation.id,
        {
            "type": "call_status",
            "call_id": appel.id,
            "status": appel.status,
        },
    )

    return {
        "success": True,
        "call": {
            "id": appel.id,
            "status": appel.status,
        },
    }


# SIGNALISATION WEBRTC
# ============================================================

@router.websocket("/ws/{conversation_id}")
async def communication_websocket(
    websocket: WebSocket,
    conversation_id: int,
):
    db = SessionLocal()
    connected = False

    try:
        # Le socket est accepté avant la réception du message d'authentification.
        await websocket.accept()

        # 1. Attendre le message initial d'authentification pendant 10 secondes.
        try:
            raw_auth = await asyncio.wait_for(
                websocket.receive_text(),
                timeout=10,
            )
        except asyncio.TimeoutError:
            await websocket.close(code=1008)
            return

        if len(raw_auth) > 10000:
            await websocket.close(code=1008)
            return

        # 2. Vérifier le format du message initial.
        try:
            auth_event = json.loads(raw_auth)
        except json.JSONDecodeError:
            await websocket.close(code=1008)
            return

        if (
            not isinstance(auth_event, dict)
            or auth_event.get("type") != "authenticate"
        ):
            await websocket.close(code=1008)
            return

        token = auth_event.get("token")

        if not isinstance(token, str) or not token:
            await websocket.close(code=1008)
            return

        # 3. Vérifier le JWT.
        try:
            payload = jwt.decode(
                token,
                SECRET_KEY,
                algorithms=[ALGORITHM],
            )
            user_id = payload.get("user_id")

            if user_id is None:
                await websocket.close(code=1008)
                return

            user_id = int(user_id)

        except (JWTError, TypeError, ValueError):
            await websocket.close(code=1008)
            return

        # 4. Charger l'utilisateur.
        user = db.query(User).filter(User.id == user_id).first()

        if not user:
            await websocket.close(code=1008)
            return

        # 5. Vérifier les droits d'accès à la conversation.
        # Cette fonction contrôle notamment la mise en relation payée,
        # les participants autorisés et l'état du compte.
        conversation = obtenir_conversation(
            conversation_id,
            user,
            db,
        )

        # 6. Enregistrer uniquement une connexion authentifiée et autorisée.
        await manager.connect(conversation.id, websocket)
        connected = True

        await manager.broadcast(
            conversation.id,
            {
                "type": "participant_connected",
                "user_id": user.id,
            },
        )

        # 7. Recevoir les événements WebRTC.
        while True:
            raw = await websocket.receive_text()

            if len(raw) > 100000:
                await websocket.close(code=1009)
                break

            try:
                event = json.loads(raw)
            except json.JSONDecodeError:
                await websocket.send_json({
                    "type": "error",
                    "detail": "Format JSON invalide.",
                })
                continue

            if not isinstance(event, dict):
                await websocket.send_json({
                    "type": "error",
                    "detail": "Le message doit être un objet JSON.",
                })
                continue

            event_type = event.get("type")

            if event_type not in (
                "webrtc_offer",
                "webrtc_answer",
                "webrtc_ice_candidate",
            ):
                await websocket.send_json({
                    "type": "error",
                    "detail": "Événement non autorisé.",
                })
                continue

            # Chaque signal doit obligatoirement appartenir à un appel précis.
            call_id = event.get("call_id")

            if type(call_id) is not int or call_id <= 0:
                await websocket.send_json({
                    "type": "error",
                    "detail": "Identifiant d'appel invalide ou absent.",
                })
                continue

            data = event.get("data")

            if not isinstance(data, dict):
                await websocket.send_json({
                    "type": "error",
                    "detail": "Les données WebRTC doivent être un objet JSON.",
                })
                continue

            # Vérifier que l'appel appartient à cette conversation.
            appel = (
                db.query(CommunicationCall)
                .filter(
                    CommunicationCall.id == call_id,
                    CommunicationCall.conversation_id == conversation.id,
                )
                .first()
            )

            if not appel:
                await websocket.send_json({
                    "type": "error",
                    "detail": "Appel introuvable dans cette conversation.",
                })
                continue

            # Seuls les participants de cet appel peuvent signaler.
            if user.id not in (appel.caller_id, appel.receiver_id):
                await websocket.send_json({
                    "type": "error",
                    "detail": "Vous ne participez pas à cet appel.",
                })
                continue

            # Refuser les signaux d'un appel terminé ou refusé.
            if appel.status not in ("ringing", "accepted"):
                await websocket.send_json({
                    "type": "error",
                    "detail": "Cet appel n'est plus actif.",
                })
                continue

            # Seul l'appelant peut envoyer une offre.
            if event_type == "webrtc_offer" and user.id != appel.caller_id:
                await websocket.send_json({
                    "type": "error",
                    "detail": "Seul l'appelant peut envoyer une offre.",
                })
                continue

            # Seul le destinataire peut répondre après acceptation.
            if event_type == "webrtc_answer":
                if user.id != appel.receiver_id or appel.status != "accepted":
                    await websocket.send_json({
                        "type": "error",
                        "detail": "Réponse WebRTC non autorisée.",
                    })
                    continue

            await manager.send_to_others(
                conversation.id,
                websocket,
                {
                    "type": event_type,
                    "call_id": appel.id,
                    "sender_id": user.id,
                    "data": data,
                },
            )

    except WebSocketDisconnect:
        pass

    except HTTPException:
        try:
            await websocket.close(code=1008)
        except Exception:
            pass

    except Exception:
        try:
            await websocket.close(code=1011)
        except Exception:
            pass

    finally:
        if connected:
            manager.disconnect(conversation_id, websocket)

        db.close()


# ============================================================
# EXPIRATION AUTOMATIQUE DES APPELS SANS REPONSE
# ============================================================

def expirer_appels_manques():
    """
    Passe à missed les appels restés en sonnerie pendant 45 secondes.
    L'UPDATE conditionnel garantit qu'un appel ne peut être expiré
    si un participant vient de l'accepter ou de l'annuler.
    """
    db = SessionLocal()

    try:
        maintenant = datetime.utcnow()
        limite = maintenant - timedelta(seconds=45)

        candidats = (
            db.query(
                CommunicationCall.id,
                CommunicationCall.conversation_id,
                CommunicationCall.caller_id,
                CommunicationCall.receiver_id,
            )
            .filter(
                CommunicationCall.status == "ringing",
                CommunicationCall.started_at <= limite,
            )
            .all()
        )

        expires = []

        for candidat in candidats:
            nombre = (
                db.query(CommunicationCall)
                .filter(
                    CommunicationCall.id == candidat.id,
                    CommunicationCall.status == "ringing",
                    CommunicationCall.started_at <= limite,
                )
                .update(
                    {
                        "status": "missed",
                        "ended_at": maintenant,
                    },
                    synchronize_session=False,
                )
            )

            if nombre == 1:
                expires.append({
                    "call_id": candidat.id,
                    "conversation_id": candidat.conversation_id,
                    "caller_id": candidat.caller_id,
                    "receiver_id": candidat.receiver_id,
                    "status": "missed",
                })

        db.commit()
        return expires

    except Exception:
        db.rollback()
        raise

    finally:
        db.close()
