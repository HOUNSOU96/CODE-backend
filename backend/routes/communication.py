import asyncio
from datetime import datetime
from typing import Dict, Set
import json

from fastapi import (
    APIRouter, Depends, HTTPException, WebSocket,
    WebSocketDisconnect, status
)
from sqlalchemy.orm import Session

from database import get_db, SessionLocal
from dependencies import get_current_user, SECRET_KEY, ALGORITHM
from jose import jwt, JWTError

from models.user import User
from models.boutique import BusinessContactRequest
from models.communication import (
    CommunicationConversation,
    CommunicationMessage,
    CommunicationCall,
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

    return (
        query.order_by(CommunicationMessage.id.desc())
        .limit(limit)
        .all()[::-1]
    )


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

    db.add(appel)
    db.commit()
    db.refresh(appel)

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

    if appel.status != ancien_statut:
        raise HTTPException(
            status_code=409,
            detail="Cette transition d'appel n'est pas autorisée.",
        )

    if acteur_autorise is not None and user.id != acteur_autorise:
        raise HTTPException(
            status_code=403,
            detail="Seul le participant concerné peut effectuer cette action.",
        )

    appel.status = nouveau_statut

    if nouveau_statut == "accepted":
        appel.answered_at = datetime.utcnow()

    if nouveau_statut in ("rejected", "cancelled", "ended"):
        appel.ended_at = datetime.utcnow()

    db.commit()
    db.refresh(appel)

    await manager.broadcast(
        conversation.id,
        {
            "type": "call_status",
            "call_id": appel.id,
            "status": appel.status,
        },
    )

    return {"success": True, "call": {
        "id": appel.id,
        "status": appel.status,
    }}


# ============================================================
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

            data = event.get("data")

            if not isinstance(data, dict):
                await websocket.send_json({
                    "type": "error",
                    "detail": "Les données WebRTC doivent être un objet JSON.",
                })
                continue

            await manager.send_to_others(
                conversation.id,
                websocket,
                {
                    "type": event_type,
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
