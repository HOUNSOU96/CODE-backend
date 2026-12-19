# backend/routes/auth.py
from fastapi import APIRouter, Depends, HTTPException, Request, BackgroundTasks, Query
from sqlalchemy.orm import Session
from database import get_db
from models.user import User
from models.pending_user import PendingUser
from models.connection_log import UserConnectionLog
from datetime import datetime
import uuid
from pydantic import BaseModel, EmailStr
from jose import jwt
from datetime import datetime, timedelta
from passlib.context import CryptContext
import os
from utils.hashing import hash_password
from dotenv import load_dotenv
from models.user import User, UserStatus

from utils.email import send_email
from typing import List, Optional

load_dotenv()
router = APIRouter(tags=["auth"])



class CurrencyPreferenceRequest(BaseModel):
    currency: str

class LoginRequest(BaseModel):
    email: EmailStr
    password: str




# 🔑 JWT & sécurité
pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")
SECRET_KEY = os.getenv("SECRET_KEY", "dev-secret")
ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = 60
ADMIN_EMAILS = [
    "deogratiashounsou@gmail.com",
    "admin2@exemple.com",
    "admin3@exemple.com"
]

# === UTILITAIRES ===
def verify_password(plain_password: str, hashed_password: str) -> bool:
    return pwd_context.verify(plain_password, hashed_password)

def create_access_token(user_id: int):
    expire = datetime.utcnow() + timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES)
    to_encode = {"user_id": user_id, "exp": expire}
    return jwt.encode(to_encode, SECRET_KEY, algorithm=ALGORITHM)

def get_current_user(request: Request, db: Session = Depends(get_db)) -> User:
    auth_header: str = request.headers.get("Authorization")
    if not auth_header or not auth_header.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Token manquant")

    token = auth_header.split("Bearer ")[-1]
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        user_id = payload.get("user_id")
        if user_id is None:
            raise HTTPException(status_code=401, detail="Token invalide")
    except Exception:
        raise HTTPException(status_code=401, detail="Token invalide")

    user = db.query(User).filter(User.id == int(user_id)).first()
    if not user:
        raise HTTPException(status_code=401, detail="Utilisateur introuvable")

    return user



@router.post("/login")
def login(data: LoginRequest, db: Session = Depends(get_db)):

    user = db.query(User).filter(User.email == data.email).first()

    if not user:
        raise HTTPException(status_code=401, detail="Email ou mot de passe incorrect.")

    if not verify_password(data.password, user.hashed_password):
        raise HTTPException(status_code=401, detail="Email ou mot de passe incorrect.")

    # Les administrateurs conservent leur accès prioritaire.
    # Les restrictions de blocage et de validation s'appliquent
    # uniquement aux comptes non administrateurs.
    if not user.is_admin:
        if user.is_blocked:
            raise HTTPException(status_code=403, detail="USER_BLOCKED")

        if not user.is_validated:
            raise HTTPException(status_code=403, detail="USER_NOT_VALIDATED")

    # 🔹 Mise à jour activité
    user.last_seen = datetime.utcnow()

    # 🔹 ENREGISTRER LA CONNEXION
    log = UserConnectionLog(
        user_id=user.id,
        date=datetime.utcnow().date(),
        heure_connexion=datetime.utcnow().time()
    )

    db.add(log)
    db.commit()

    token = create_access_token(user.id)

    return {
    "access_token": token,
    "user": {
        "id": user.id,
        "nom": user.nom,
        "prenom": user.prenom,
        "email": user.email,
        "is_admin": user.is_admin,
        "is_validated": user.is_validated,
        "is_active": user.is_active,
        "is_verified": user.is_verified,
        "is_blocked": user.is_blocked,
        "enseignant": user.enseignant,
        "enseignant_actif": user.enseignant_actif,
        "teacher_profile_validated": user.teacher_profile_validated,
        "preferred_currency": user.preferred_currency,
    }
}


@router.post("/logout")
def logout(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):

    log = (
        db.query(UserConnectionLog)
        .filter(
            UserConnectionLog.user_id == current_user.id,
            UserConnectionLog.heure_deconnexion == None
        )
        .order_by(UserConnectionLog.id.desc())
        .first()
    )

    if log:
        log.heure_deconnexion = datetime.utcnow().time()
        db.commit()

    return {"message": "Déconnexion enregistrée"}



@router.post("/ping")
def ping(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    current_user.last_seen = datetime.utcnow()
    db.commit()
    return {"message": "Ping enregistré", "last_seen": current_user.last_seen.isoformat()}





class RegisterRequest(BaseModel):
    nom: str
    prenom: str
    sexe: str
    date_naissance: str
    lieu_naissance: str
    nationalite: str
    pays_residence: str
    telephone: str
    email: EmailStr
    password: str
    parrain_email: EmailStr

# ------------------- Fonction d'envoi aux admins -------------------
def send_admin_validation_emails(new_user: User, background_tasks: BackgroundTasks, db: Session):
    admins = db.query(User).filter(User.is_admin == True).all()
    for admin in admins:
        subject = "Nouvelle inscription CODE à valider"
        accept_link = f"{os.getenv('FRONTEND_CODE')}/api/admin/validate/{new_user.validation_token}/accept"
        reject_link = f"{os.getenv('FRONTEND_CODE')}/api/admin/validate/{new_user.validation_token}/reject"
        content = (
            f"Bonjour {admin.nom},\n\n"
            f"Nouvelle inscription de {new_user.nom} {new_user.prenom} ({new_user.email}).\n\n"
            f"Pour VALIDER : {accept_link}\n"
            f"Pour REFUSER : {reject_link}\n\n"
            "Cordialement,\nL'équipe CODE"
        )
        background_tasks.add_task(send_email, to=admin.email, subject=subject, body=content)


# ------------------- Route d'inscription -------------------
@router.post("/register")
def register_user(data: RegisterRequest, background_tasks: BackgroundTasks, db: Session = Depends(get_db)):
    # Vérifier si email existe
    if db.query(User).filter(User.email == data.email).first():
        raise HTTPException(status_code=400, detail="Email déjà utilisé")

    # Hasher le mot de passe et créer le token de validation
    hashed_password = pwd_context.hash(data.password)
    validation_token = str(uuid.uuid4())

    # Créer l'utilisateur
    new_user = User(
        nom=data.nom,
        prenom=data.prenom,
        email=data.email,
        parrain_email=data.parrain_email, 
        telephone=data.telephone,  
        hashed_password=hashed_password,
        is_validated=False,
        is_admin=False,
        date_inscription=datetime.utcnow(),
        validation_token=validation_token,
        status=UserStatus.PENDING.value
    )
    db.add(new_user)
    db.commit()
    db.refresh(new_user)

    # Envoyer email aux admins
    send_admin_validation_emails(new_user, background_tasks, db)

    return {"message": "Inscription réussie. Les admins vont la valider."}




# === ROUTES ADMIN POUR LISTE INSCRITS ===
@router.get("/admin/liste-inscrits")
def liste_inscrits(
    page: int = Query(1, ge=1),
    page_size: int = Query(10, ge=1),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    if not current_user.is_admin:
        raise HTTPException(status_code=403, detail="Accès refusé")

    query = db.query(User).order_by(User.date_inscription.desc())
    total = query.count()
    inscrits = query.offset((page - 1) * page_size).limit(page_size).all()

    # Préparer données pour le frontend
    result = []
    for u in inscrits:
        result.append({
            "id": u.id,
            "nom": u.nom,
            "prenom": u.prenom,
            "email": u.email,
            "parrain_email": u.parrain_email, 
            "telephone": getattr(u, "telephone", ""),  # si champ optionnel
            "date_inscription": u.date_inscription.isoformat(),
            "plain_password": getattr(u, "plain_password", None),
            "is_validated": u.is_validated,
            "is_blocked": getattr(u, "is_blocked", False),
            "is_online": u.last_seen and (datetime.utcnow() - u.last_seen).total_seconds() < 60,
            "last_warning": getattr(u, "last_warning", None),
        })

    return {"total": total, "inscrits": result}

# 🔹 Valider / Refuser
@router.post("/admin/valider-inscrit/{user_id}")
def valider_inscrit(user_id: int, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if not current_user.is_admin:
        raise HTTPException(status_code=403, detail="Accès refusé")
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="Utilisateur introuvable")
    user.is_validated = True
    db.commit()
    return {"message": "Utilisateur validé"}

@router.post("/admin/refuser-inscrit/{user_id}")
def refuser_inscrit(user_id: int, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if not current_user.is_admin:
        raise HTTPException(status_code=403, detail="Accès refusé")
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="Utilisateur introuvable")
    db.delete(user)
    db.commit()
    return {"message": "Utilisateur refusé et supprimé"}

# 🔹 Bloquer / Réactiver
@router.post("/admin/block-user/{user_id}")
def block_user(user_id: int, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if not current_user.is_admin:
        raise HTTPException(status_code=403, detail="Accès refusé")
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="Utilisateur introuvable")
    user.is_blocked = True
    db.commit()
    return {"message": "Utilisateur bloqué"}

@router.post("/admin/reactivate-user/{user_id}")
def reactivate_user(user_id: int, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if not current_user.is_admin:
        raise HTTPException(status_code=403, detail="Accès refusé")
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="Utilisateur introuvable")
    user.is_blocked = False
    db.commit()
    return {"message": "Utilisateur réactivé"}

# 🔹 Envoyer avertissement
@router.post("/admin/send-warning/{user_id}")
def send_warning(
    user_id: int,
    background_tasks: BackgroundTasks,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    if not current_user.is_admin:
        raise HTTPException(status_code=403, detail="Accès refusé")

    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="Utilisateur introuvable")

    # Vérifier si 21 jours se sont écoulés depuis le dernier avertissement
    if user.last_warning:
        jours_ecoules = (datetime.utcnow() - user.last_warning).days
        if jours_ecoules < 21:
            return {"message": f"Avertissement déjà envoyé il y a {jours_ecoules} jours. Prochain envoi possible dans {21 - jours_ecoules} jours."}

    # Mettre à jour la date du dernier avertissement
    user.last_warning = datetime.utcnow()
    db.commit()

    # Préparer et envoyer l'email
    subject = "Avertissement CODE"
    content = (
        f"Bonjour {user.nom} {user.prenom},\n\n"
        "Vous devez renouveller votre abonnement pour ne pas avoir un accès bloqué sur CODE.\n\n"
        "Cordialement,\nL'équipe CODE"
    )
    background_tasks.add_task(send_email, to=user.email, subject=subject, body=content)

    return {"message": "Email d'avertissement envoyé"}




@router.delete("/admin/delete-user/{user_id}")
def delete_user(user_id: int, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    # Seuls les admins peuvent supprimer
    if not current_user.is_admin:
        raise HTTPException(status_code=403, detail="Accès refusé")

    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="Utilisateur introuvable")

    db.delete(user)
    db.commit()
    return {"message": f"Utilisateur {user.email} supprimé avec succès."}




# === ROUTE ME ===
@router.get("/me")
def me(current_user: User = Depends(get_current_user)):
    return {
        "id": current_user.id,
        "email": current_user.email,
        "nom": current_user.nom,
        "prenom": current_user.prenom,
        "is_active": current_user.is_active,
        "is_verified": current_user.is_verified,
        "is_blocked": current_user.is_blocked,
        "is_admin": current_user.is_admin,
        "enseignant": current_user.enseignant,
        "enseignant_actif": current_user.enseignant_actif,
        "teacher_profile_validated": current_user.teacher_profile_validated,
        "preferred_currency": current_user.preferred_currency,
    }

__all__ = [
    "get_current_user",
    "login",
    "register_user",
    "me",
    "liste_inscrits",
    "valider_inscrit",
    "refuser_inscrit",
    "block_user",
    "reactivate_user",
    "send_warning"
]


# ============================================================
# PREFERENCE MONETAIRE DE L'UTILISATEUR
# ============================================================

SUPPORTED_CURRENCIES = {
    "USD", "XOF", "XAF", "EUR", "GBP", "CAD",
    "CHF", "CNY", "JPY", "NGN", "GHS", "MAD",
    "ZAR", "KES", "AED", "INR", "BRL", "AUD"
}


@router.put("/me/currency")
def update_currency_preference(
    data: CurrencyPreferenceRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    currency = data.currency.strip().upper()

    if currency not in SUPPORTED_CURRENCIES:
        raise HTTPException(
            status_code=400,
            detail="Devise non prise en charge."
        )

    current_user.preferred_currency = currency
    db.commit()
    db.refresh(current_user)

    return {
        "message": "Devise d'affichage mise à jour.",
        "preferred_currency": current_user.preferred_currency
    }
