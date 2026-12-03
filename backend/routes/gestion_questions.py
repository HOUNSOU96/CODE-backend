import json
import os
import tempfile
import threading
import uuid
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, Body, Depends, HTTPException, Query, Request, UploadFile, File
from sqlalchemy.orm import Session

from dependencies import get_current_user
from models.user import User

router = APIRouter()

BASE_DIR = Path(__file__).resolve().parents[1]
DATA_DIR = BASE_DIR / "data"
QUESTIONS_FILE = DATA_DIR / "questions.json"
VIDEOS_FILE = DATA_DIR / "remediationVideos.json"
BACKUP_DIR = DATA_DIR / "backups" / "gestion_questions"

_lock = threading.RLock()


def normaliser_matiere(value):
    return str(value or "").strip().casefold()


def gestionnaire_obligatoire(user: User = Depends(get_current_user)):
    """Autorise les administrateurs sans restriction et les enseignants autorisés."""
    if user.is_admin:
        return user

    if not user.is_verified or not user.is_active or user.is_blocked:
        raise HTTPException(status_code=403, detail="Compte non autorisé.")

    if not user.enseignant or not user.enseignant_actif:
        raise HTTPException(
            status_code=403,
            detail="Accès réservé aux administrateurs et aux enseignants actifs."
        )

    return user


def administrateur_obligatoire(user: User = Depends(get_current_user)):
    """Autorise tout administrateur, indépendamment des autres indicateurs du compte."""
    if user.is_admin:
        return user

    raise HTTPException(
        status_code=403,
        detail="Accès réservé aux administrateurs."
    )


def matieres_autorisees(user: User):
    """None signifie administrateur ; un ensemble signifie enseignant."""
    if user.is_admin:
        return None

    return {
        normaliser_matiere(association.subject)
        for association in (user.teacher_subjects or [])
        if association.subject
    }


def verifier_matiere(user: User, matiere):
    """Vérifie le droit d'accès à une matière avant toute opération."""
    if user.is_admin:
        return

    autorisees = matieres_autorisees(user)
    if normaliser_matiere(matiere) not in autorisees:
        raise HTTPException(
            status_code=403,
            detail="Vous n'êtes pas autorisé à gérer cette matière."
        )


def lire_json(path: Path):
    if not path.exists():
        raise HTTPException(status_code=500, detail=f"Fichier introuvable : {path.name}")
    try:
        with path.open("r", encoding="utf-8") as fichier:
            data = json.load(fichier)
    except (json.JSONDecodeError, OSError):
        raise HTTPException(status_code=500, detail=f"Impossible de lire {path.name}.")
    if not isinstance(data, list):
        raise HTTPException(status_code=500, detail=f"Format inattendu dans {path.name}.")
    return data


def ecrire_json(path: Path, data):
    """Sauvegarde l'original puis remplace le JSON de manière atomique."""
    if not isinstance(data, list):
        raise HTTPException(status_code=400, detail="Les données doivent être une liste JSON.")

    path.parent.mkdir(parents=True, exist_ok=True)
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)

    backup = BACKUP_DIR / f"{path.stem}_{__import__('datetime').datetime.now().strftime('%Y%m%d_%H%M%S_%f')}.json"
    shutil_copy = __import__("shutil").copy2
    shutil_copy(path, backup)

    fd, temp_name = tempfile.mkstemp(prefix=path.name + ".", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fichier:
            json.dump(data, fichier, ensure_ascii=False, indent=2)
            fichier.write("\n")
            fichier.flush()
            os.fsync(fichier.fileno())
        os.replace(temp_name, path)
    except Exception:
        try:
            os.unlink(temp_name)
        except OSError:
            pass
        raise




def collecter_identifiants(objet, resultat):
    """Collecte récursivement les identifiants des contenus JSON."""
    if isinstance(objet, dict):
        if objet.get("id") is not None:
            resultat.add(str(objet["id"]))
        for valeur in objet.values():
            collecter_identifiants(valeur, resultat)
    elif isinstance(objet, list):
        for element in objet:
            collecter_identifiants(element, resultat)


def nouvel_identifiant(prefixe, reserves=None):
    """Génère un identifiant absent des deux fichiers JSON."""
    existants = reserves if reserves is not None else set()

    for fichier in (QUESTIONS_FILE, VIDEOS_FILE):
        collecter_identifiants(lire_json(fichier), existants)

    while True:
        identifiant = f"{prefixe}_{uuid.uuid4().hex}"
        if identifiant not in existants:
            if reserves is not None:
                reserves.add(identifiant)
            return identifiant


def attribuer_ids_questions_embarquees(objet, reserves):
    """Attribue de nouveaux identifiants aux questions et exercices imbriqués."""
    if isinstance(objet, dict):
        for cle, valeur in objet.items():
            if cle in ("questions", "exercices") and isinstance(valeur, list):
                for element in valeur:
                    if isinstance(element, dict):
                        element["id"] = nouvel_identifiant("q", reserves)
                        attribuer_ids_questions_embarquees(element, reserves)
            elif isinstance(valeur, (dict, list)):
                attribuer_ids_questions_embarquees(valeur, reserves)
    elif isinstance(objet, list):
        for element in objet:
            attribuer_ids_questions_embarquees(element, reserves)


def normaliser_niveau(value):
    value = str(value or "").strip().lower()
    return "1ère" if value == "1ere" else value


def normaliser_serie(value):
    return str(value or "").strip().upper()


def series_du_contenu(value):
    """Retourne les séries applicables, même si le JSON contient une liste."""
    if value is None:
        return set()

    if isinstance(value, list):
        valeurs = value
    else:
        valeurs = [value]

    return {
        str(v).strip().upper()
        for v in valeurs
        if v is not None
        and str(v).strip()
        and str(v).strip().lower() != "none"
    }


def sous_serie_du_contenu(item):
    valeur = item.get("sous_serie") or item.get("sousSerie")
    valeurs = valeur if isinstance(valeur, list) else [valeur]
    return {
        str(v).strip().upper()
        for v in valeurs
        if v is not None
        and str(v).strip()
        and str(v).strip().lower() != "none"
    }


def contexte_correspond(item, niveau=None, serie=None, sous_serie=None):
    """Vérifie le contexte pédagogique sans modifier le contenu."""
    if not niveau or normaliser_niveau(item.get("niveau")) != normaliser_niveau(niveau):
        return False

    series = series_du_contenu(item.get("serie"))

    if series:
        if not serie or normaliser_serie(serie) not in series:
            return False
    elif serie:
        return False

    sous_series = sous_serie_du_contenu(item)
    if sous_series:
        if not sous_serie or normaliser_serie(sous_serie) not in sous_series:
            return False
    elif sous_serie:
        return False

    return True



def exiger_contexte(item, niveau, serie=None, sous_serie=None):
    if not contexte_correspond(item, niveau, serie, sous_serie):
        raise HTTPException(
            status_code=400,
            detail="Contexte invalide : sélectionnez la classe, la série et la sous-série correspondant au contenu."
        )


def valider_question(data, video=False):
    if not isinstance(data, dict):
        raise HTTPException(status_code=400, detail="La question doit être un objet JSON.")

    for champ in ("question", "bonne_reponse"):
        if not str(data.get(champ, "")).strip():
            raise HTTPException(status_code=400, detail=f"Le champ « {champ} » est obligatoire.")

    choix = data.get("choix")
    if not isinstance(choix, list) or len(choix) < 2 or any(not str(x).strip() for x in choix):
        raise HTTPException(status_code=400, detail="La question doit contenir au moins deux choix non vides.")

    if not video:
        for champ in ("niveau", "matiere"):
            if not str(data.get(champ, "")).strip():
                raise HTTPException(status_code=400, detail=f"Le champ « {champ} » est obligatoire.")

    data["id"] = str(data.get("id") or uuid.uuid4().hex[:12])
    data["question"] = str(data["question"]).strip()
    data["choix"] = [str(x).strip() for x in choix]
    data["bonne_reponse"] = str(data["bonne_reponse"]).strip()
    return data


def valider_video(data):
    if not isinstance(data, dict):
        raise HTTPException(status_code=400, detail="La vidéo doit être un objet JSON.")

    for champ in ("titre", "niveau", "matiere"):
        if not str(data.get(champ, "")).strip():
            raise HTTPException(status_code=400, detail=f"Le champ « {champ} » est obligatoire.")

    if not isinstance(data.get("questions", []), list):
        raise HTTPException(status_code=400, detail="Le champ questions doit être une liste.")

    data["id"] = str(data.get("id") or uuid.uuid4().hex[:12])
    data["titre"] = str(data["titre"]).strip()
    data["questions"] = data.get("questions", [])
    data["notions"] = data.get("notions") or []
    data["prerequis"] = data.get("prerequis") or []
    return data


def video_url_publique(url, request):
    if not url:
        return None
    url = str(url).strip()
    if "localhost:8000" in url or "127.0.0.1:8000" in url:
        return str(request.base_url).rstrip("/") + url.split(":8000", 1)[-1]
    return url


@router.get("/filtres")
def obtenir_filtres(user: User = Depends(gestionnaire_obligatoire)):
    questions = lire_json(QUESTIONS_FILE)
    videos = lire_json(VIDEOS_FILE)
    matieres, niveaux, series, sous_series = set(), set(), set(), set()

    autorisees = matieres_autorisees(user)

    # L'administrateur voit les matières présentes dans les JSON.
    # L'enseignant voit ses matières affectées, même si elles sont vides.
    if autorisees is None:
        for item in questions + videos:
            if item.get("matiere"):
                matieres.add(str(item["matiere"]).strip())
    else:
        matieres.update(
            str(association.subject).strip()
            for association in (user.teacher_subjects or [])
            if association.subject
        )

    for item in questions + videos:
        if autorisees is not None:
            if normaliser_matiere(item.get("matiere")) not in autorisees:
                continue

        if item.get("niveau"):
            niveaux.add(normaliser_niveau(item["niveau"]))
        series.update(series_du_contenu(item.get("serie")))
        sous_series.update(sous_serie_du_contenu(item))

    ordre = {"6e": 1, "5e": 2, "4e": 3, "3e": 4, "2nde": 5, "1ère": 6, "tle": 7, "terminale": 8}
    return {
        "matieres": sorted(matieres, key=str.casefold),
        "niveaux": sorted(niveaux, key=lambda x: (ordre.get(x, 99), x)),
        "series": sorted(series),
        "sous_series": sorted(sous_series)
    }


@router.get("/questions")
def obtenir_questions(
    request: Request,
    source: str = Query(..., pattern="^(banque|remediations)$"),
    matiere: Optional[str] = None,
    niveau: Optional[str] = None,
    serie: Optional[str] = None,
    sous_serie: Optional[str] = None,
    recherche: Optional[str] = None,
    user: User = Depends(gestionnaire_obligatoire)
):
    if matiere:
        verifier_matiere(user, matiere)

    donnees = lire_json(QUESTIONS_FILE if source == "banque" else VIDEOS_FILE)
    resultat = []
    recherche_filtre = (recherche or "").strip().casefold()
    autorisees = matieres_autorisees(user)

    for index, item in enumerate(donnees):
        if autorisees is not None:
            if normaliser_matiere(item.get("matiere")) not in autorisees:
                continue

        if matiere and normaliser_matiere(item.get("matiere")) != normaliser_matiere(matiere):
            continue
        if niveau and normaliser_niveau(item.get("niveau")) != normaliser_niveau(niveau):
            continue
        series_item = series_du_contenu(item.get("serie"))
        if serie:
            if normaliser_serie(serie) not in series_item:
                continue
        elif series_item:
            # Sans série sélectionnée, ne pas mélanger les contenus de filières.
            continue

        sous_series_item = sous_serie_du_contenu(item)
        if sous_serie:
            if normaliser_serie(sous_serie) not in sous_series_item:
                continue
        elif sous_series_item:
            # Sans sous-série sélectionnée, isoler les contenus spécialisés.
            continue

        if source == "banque":
            texte = " ".join([
                str(item.get("notion") or ""),
                str(item.get("question") or ""),
                str(item.get("situation") or "")
            ]).casefold()
            if recherche_filtre and recherche_filtre not in texte:
                continue
            resultat.append({**item, "_index": index})
        else:
            video = dict(item)
            video["_index"] = index
            video["videoUrl"] = video_url_publique(video.get("videoUrl"), request)
            questions = video.get("questions") or []
            if not isinstance(questions, list):
                questions = []

            # Conserver toutes les questions pour permettre une modification
            # de la vidéo sans perdre celles qui sont masquées par la recherche.
            video["_questions_completes"] = [
                {**q, "_question_index": qi}
                for qi, q in enumerate(questions)
            ]

            questions_resultat = []
            for qi, q in enumerate(questions):
                texte = " ".join([
                    str(q.get("notion") or ""),
                    str(q.get("question") or ""),
                    str(q.get("situation") or "")
                ]).casefold()
                if not recherche_filtre or recherche_filtre in texte:
                    questions_resultat.append({**q, "_question_index": qi})

            if recherche_filtre:
                titre_match = recherche_filtre in str(video.get("titre") or "").casefold()
                notions_match = recherche_filtre in str(video.get("notions") or "").casefold()
                if not questions_resultat and not titre_match and not notions_match:
                    continue
                if titre_match or notions_match:
                    questions_resultat = [{**q, "_question_index": qi} for qi, q in enumerate(questions)]

            video["questions"] = questions_resultat
            resultat.append(video)

    total = sum(len(v.get("questions", [])) for v in resultat) if source == "remediations" else len(resultat)
    return {"source": source, "total": total, "elements": len(resultat), "resultats": resultat}




# ---------------- UPLOAD DES IMAGES ----------------

@router.post("/image")
async def televerser_image(
    fichier: UploadFile = File(...),
    user: User = Depends(gestionnaire_obligatoire)
):
    """Enregistre une image utilisée par une question ou une vidéo."""
    types_autorises = {
        "image/jpeg": ".jpg",
        "image/png": ".png",
        "image/webp": ".webp",
        "image/gif": ".gif",
    }

    extension = types_autorises.get(fichier.content_type or "")
    if not extension:
        raise HTTPException(
            status_code=400,
            detail="Format non accepté. Utilisez JPG, PNG, WEBP ou GIF."
        )

    contenu = await fichier.read(8 * 1024 * 1024 + 1)
    if not contenu:
        raise HTTPException(status_code=400, detail="Le fichier image est vide.")
    if len(contenu) > 8 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="L'image ne doit pas dépasser 8 Mo.")

    dossier_images = BASE_DIR / "Images" / "gestion_questions"
    dossier_images.mkdir(parents=True, exist_ok=True)

    nom = uuid.uuid4().hex + extension
    destination = dossier_images / nom

    try:
        destination.write_bytes(contenu)
    except OSError:
        raise HTTPException(status_code=500, detail="Impossible d'enregistrer cette image.")

    return {
        "message": "Image téléversée.",
        "image": f"/images/gestion_questions/{nom}"
    }


# ---------------- BANQUE PRINCIPALE ----------------

@router.post("/banque")
def ajouter_question_banque(
    data: dict = Body(...),
    contexte_niveau: str = Query(...),
    contexte_serie: Optional[str] = Query(None),
    contexte_sous_serie: Optional[str] = Query(None),
    user: User = Depends(gestionnaire_obligatoire)
):
    with _lock:
        questions = lire_json(QUESTIONS_FILE)
        question = valider_question(dict(data))
        question["id"] = nouvel_identifiant("q")
        exiger_contexte(question, contexte_niveau, contexte_serie, contexte_sous_serie)
        verifier_matiere(user, question.get("matiere"))
        if any(str(q.get("id")) == question["id"] for q in questions):
            raise HTTPException(status_code=409, detail="Cet identifiant de question existe déjà.")
        questions.append(question)
        ecrire_json(QUESTIONS_FILE, questions)
    return {"message": "Question ajoutée.", "question": question}


@router.put("/banque/{question_id}")
def modifier_question_banque(
    question_id: str,
    data: dict = Body(...),
    contexte_niveau: str = Query(...),
    contexte_serie: Optional[str] = Query(None),
    contexte_sous_serie: Optional[str] = Query(None),
    user: User = Depends(gestionnaire_obligatoire)
):
    with _lock:
        questions = lire_json(QUESTIONS_FILE)
        positions = [i for i, q in enumerate(questions) if str(q.get("id")) == question_id]
        if len(positions) != 1:
            raise HTTPException(status_code=404, detail="Question introuvable ou identifiant ambigu.")
        ancienne_question = questions[positions[0]]
        exiger_contexte(ancienne_question, contexte_niveau, contexte_serie, contexte_sous_serie)
        verifier_matiere(user, ancienne_question.get("matiere"))
        question = valider_question(dict(data))
        exiger_contexte(question, contexte_niveau, contexte_serie, contexte_sous_serie)
        verifier_matiere(user, question.get("matiere"))
        question["id"] = question_id
        questions[positions[0]] = question
        ecrire_json(QUESTIONS_FILE, questions)
    return {"message": "Question modifiée.", "question": question}


@router.delete("/banque/{question_id}")
def supprimer_question_banque(question_id: str, user: User = Depends(administrateur_obligatoire)):
    with _lock:
        questions = lire_json(QUESTIONS_FILE)
        positions = [i for i, q in enumerate(questions) if str(q.get("id")) == question_id]
        if len(positions) != 1:
            raise HTTPException(status_code=404, detail="Question introuvable ou identifiant ambigu.")
        verifier_matiere(user, questions[positions[0]].get("matiere"))
        questions.pop(positions[0])
        ecrire_json(QUESTIONS_FILE, questions)
    return {"message": "Question supprimée."}


# ---------------- VIDEOS ----------------

@router.post("/videos")
def ajouter_video(
    data: dict = Body(...),
    contexte_niveau: str = Query(...),
    contexte_serie: Optional[str] = Query(None),
    contexte_sous_serie: Optional[str] = Query(None),
    user: User = Depends(gestionnaire_obligatoire)
):
    with _lock:
        videos = lire_json(VIDEOS_FILE)
        video = valider_video(dict(data))
        reserves = set()
        video["id"] = nouvel_identifiant("video", reserves)
        attribuer_ids_questions_embarquees(video, reserves)
        exiger_contexte(video, contexte_niveau, contexte_serie, contexte_sous_serie)
        verifier_matiere(user, video.get("matiere"))
        videos.append(video)
        ecrire_json(VIDEOS_FILE, videos)
    return {"message": "Vidéo ajoutée.", "video": video}


@router.put("/videos/{video_index}")
def modifier_video(
    video_index: int,
    data: dict = Body(...),
    contexte_niveau: str = Query(...),
    contexte_serie: Optional[str] = Query(None),
    contexte_sous_serie: Optional[str] = Query(None),
    user: User = Depends(gestionnaire_obligatoire)
):
    with _lock:
        videos = lire_json(VIDEOS_FILE)
        if video_index < 0 or video_index >= len(videos):
            raise HTTPException(status_code=404, detail="Vidéo introuvable.")
        ancienne_video = videos[video_index]
        exiger_contexte(ancienne_video, contexte_niveau, contexte_serie, contexte_sous_serie)
        verifier_matiere(user, ancienne_video.get("matiere"))
        video = valider_video(dict(data))
        exiger_contexte(video, contexte_niveau, contexte_serie, contexte_sous_serie)
        verifier_matiere(user, video.get("matiere"))
        video["id"] = videos[video_index].get("id") or video["id"]
        videos[video_index] = video
        ecrire_json(VIDEOS_FILE, videos)
    return {"message": "Vidéo modifiée.", "video": video}


@router.delete("/videos/{video_index}")
def supprimer_video(video_index: int, user: User = Depends(administrateur_obligatoire)):
    with _lock:
        videos = lire_json(VIDEOS_FILE)
        if video_index < 0 or video_index >= len(videos):
            raise HTTPException(status_code=404, detail="Vidéo introuvable.")
        verifier_matiere(user, videos[video_index].get("matiere"))
        videos.pop(video_index)
        ecrire_json(VIDEOS_FILE, videos)
    return {"message": "Vidéo supprimée."}


# ---------------- QUESTIONS DES VIDEOS ----------------

@router.post("/videos/{video_index}/questions")
def ajouter_question_video(
    video_index: int,
    data: dict = Body(...),
    contexte_niveau: str = Query(...),
    contexte_serie: Optional[str] = Query(None),
    contexte_sous_serie: Optional[str] = Query(None),
    user: User = Depends(gestionnaire_obligatoire)
):
    with _lock:
        videos = lire_json(VIDEOS_FILE)
        if video_index < 0 or video_index >= len(videos):
            raise HTTPException(status_code=404, detail="Vidéo introuvable.")
        exiger_contexte(videos[video_index], contexte_niveau, contexte_serie, contexte_sous_serie)
        verifier_matiere(user, videos[video_index].get("matiere"))
        question = valider_question(dict(data), video=True)
        question["id"] = nouvel_identifiant("q")
        questions = videos[video_index].setdefault("questions", [])
        if any(str(q.get("id")) == question["id"] for q in questions):
            raise HTTPException(status_code=409, detail="Cet identifiant existe déjà dans cette vidéo.")
        questions.append(question)
        ecrire_json(VIDEOS_FILE, videos)
    return {"message": "Question de remédiation ajoutée.", "question": question}


@router.put("/videos/{video_index}/questions/{question_index}")
def modifier_question_video(
    video_index: int,
    question_index: int,
    data: dict = Body(...),
    contexte_niveau: str = Query(...),
    contexte_serie: Optional[str] = Query(None),
    contexte_sous_serie: Optional[str] = Query(None),
    user: User = Depends(gestionnaire_obligatoire)
):
    with _lock:
        videos = lire_json(VIDEOS_FILE)
        if video_index < 0 or video_index >= len(videos):
            raise HTTPException(status_code=404, detail="Vidéo introuvable.")
        exiger_contexte(videos[video_index], contexte_niveau, contexte_serie, contexte_sous_serie)
        verifier_matiere(user, videos[video_index].get("matiere"))
        questions = videos[video_index].setdefault("questions", [])
        if question_index < 0 or question_index >= len(questions):
            raise HTTPException(status_code=404, detail="Question de remédiation introuvable.")
        question = valider_question(dict(data), video=True)
        question["id"] = questions[question_index].get("id") or question["id"]
        questions[question_index] = question
        ecrire_json(VIDEOS_FILE, videos)
    return {"message": "Question de remédiation modifiée.", "question": question}




@router.patch("/videos/{video_id}/questions/{question_id}/activation")
def modifier_activation_question_video(
    video_id: str,
    question_id: str,
    data: dict = Body(...),
    contexte_niveau: str = Query(...),
    contexte_serie: Optional[str] = Query(None),
    contexte_sous_serie: Optional[str] = Query(None),
    user: User = Depends(gestionnaire_obligatoire)
):
    actif = data.get("is_active")
    if not isinstance(actif, bool):
        raise HTTPException(
            status_code=400,
            detail="Le champ is_active doit être un booléen."
        )

    with _lock:
        videos = lire_json(VIDEOS_FILE)

        video_positions = [
            i for i, video in enumerate(videos)
            if str(video.get("id")) == video_id
        ]

        if len(video_positions) != 1:
            raise HTTPException(
                status_code=404,
                detail="Vidéo introuvable ou identifiant ambigu."
            )

        video = videos[video_positions[0]]
        exiger_contexte(video, contexte_niveau, contexte_serie, contexte_sous_serie)
        verifier_matiere(user, video.get("matiere"))

        questions = video.get("questions", [])
        if not isinstance(questions, list):
            raise HTTPException(
                status_code=500,
                detail="La liste des questions de cette vidéo est invalide."
            )

        question_positions = [
            i for i, question in enumerate(questions)
            if isinstance(question, dict)
            and str(question.get("id")) == question_id
        ]

        if len(question_positions) != 1:
            raise HTTPException(
                status_code=404,
                detail="Question introuvable ou identifiant ambigu."
            )

        question = questions[question_positions[0]]
        question["is_active"] = actif

        ecrire_json(VIDEOS_FILE, videos)

    return {
        "message": "Question activée." if actif else "Question désactivée.",
        "question": question
    }


@router.delete("/videos/{video_index}/questions/{question_index}")
def supprimer_question_video(video_index: int, question_index: int, user: User = Depends(administrateur_obligatoire)):
    with _lock:
        videos = lire_json(VIDEOS_FILE)
        if video_index < 0 or video_index >= len(videos):
            raise HTTPException(status_code=404, detail="Vidéo introuvable.")
        verifier_matiere(user, videos[video_index].get("matiere"))
        questions = videos[video_index].setdefault("questions", [])
        if question_index < 0 or question_index >= len(questions):
            raise HTTPException(status_code=404, detail="Question de remédiation introuvable.")
        questions.pop(question_index)
        ecrire_json(VIDEOS_FILE, videos)
    return {"message": "Question de remédiation supprimée."}
