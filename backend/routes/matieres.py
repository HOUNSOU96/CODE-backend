"""
API publique de consultation du catalogue des matières CODE.
"""

from typing import Optional

from fastapi import APIRouter, HTTPException, Query

from data.catalogue_matieres import (
    obtenir_catalogue,
    trouver_matiere,
)


router = APIRouter(
    prefix="/api/matieres",
    tags=["Catalogue des matières"],
)


@router.get("")
def lister_matieres(
    type: Optional[str] = Query(default=None),
    categorie: Optional[str] = Query(default=None),
    parent_id: Optional[str] = Query(default=None),
    active: Optional[bool] = Query(default=True),
):
    """
    Retourne le catalogue avec filtres facultatifs.

    Exemples :
    /api/matieres
    /api/matieres?type=matiere
    /api/matieres?type=activite
    /api/matieres?type=sous_domaine
    /api/matieres?categorie=Langues
    /api/matieres?parent_id=academique
    /api/matieres?active=false
    """

    elements = obtenir_catalogue()

    if type is not None:
        elements = [e for e in elements if e["type"] == type]

    if categorie is not None:
        elements = [
            e for e in elements
            if e["categorie"].casefold() == categorie.strip().casefold()
        ]

    if parent_id is not None:
        elements = [e for e in elements if e["parent_id"] == parent_id]

    if active is not None:
        elements = [e for e in elements if e["active"] is active]

    return {
        "success": True,
        "total": len(elements),
        "matieres": elements,
    }


@router.get("/types")
def lister_types():
    """Retourne les types disponibles dans le catalogue."""

    elements = obtenir_catalogue()

    types = sorted({e["type"] for e in elements})

    return {
        "success": True,
        "types": types,
    }


@router.get("/{identifiant}")
def obtenir_matiere(identifiant: str):
    """Recherche un élément par identifiant ou alias."""

    element = trouver_matiere(identifiant)

    if element is None:
        raise HTTPException(
            status_code=404,
            detail=f"Élément introuvable dans le catalogue : {identifiant}",
        )

    return {
        "success": True,
        "matiere": element,
    }
