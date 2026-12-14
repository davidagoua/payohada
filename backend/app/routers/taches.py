"""Suivi des tâches de fond : état, avancement, résultat et fichier produit.

Une tâche n'est visible que de l'utilisateur qui l'a lancée.
"""
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.models import Tache, Utilisateur
from app.schemas.tache import TacheOut
from app.services.fichiers import FichierIntrouvable, StockageFichiersIndisponible, stockage
from app.services.security import get_current_user

router = APIRouter(prefix="/taches", tags=["Tâches de fond"])


def _tache(tache_id: str, utilisateur: Utilisateur, db: Session) -> Tache:
    tache = db.get(Tache, tache_id)
    # Même réponse pour une tâche inexistante ou celle d'un autre utilisateur.
    if tache is None or tache.utilisateur_id != utilisateur.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Tâche introuvable.")
    return tache


@router.get("", response_model=List[TacheOut])
def lister_taches(
    dossier_id: Optional[int] = Query(None),
    actives: bool = Query(False, description="Seulement les tâches en attente ou en cours"),
    db: Session = Depends(get_db),
    current_user: Utilisateur = Depends(get_current_user),
):
    """Dernières tâches de l'utilisateur (30 au plus)."""
    requete = db.query(Tache).filter(Tache.utilisateur_id == current_user.id)
    if dossier_id is not None:
        requete = requete.filter(Tache.dossier_id == dossier_id)
    if actives:
        requete = requete.filter(Tache.statut.in_(("en_attente", "en_cours")))
    return requete.order_by(Tache.created_at.desc()).limit(30).all()


@router.get("/{tache_id}", response_model=TacheOut)
def lire_tache(
    tache_id: str,
    db: Session = Depends(get_db),
    current_user: Utilisateur = Depends(get_current_user),
):
    """État et avancement d'une tâche ; résultat ou erreur une fois finie."""
    return _tache(tache_id, current_user, db)


@router.get("/{tache_id}/fichier")
def telecharger_fichier_tache(
    tache_id: str,
    db: Session = Depends(get_db),
    current_user: Utilisateur = Depends(get_current_user),
):
    """Fichier produit par une tâche terminée (PDF groupé…)."""
    tache = _tache(tache_id, current_user, db)
    if tache.statut != "terminee" or not tache.fichier_cle:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Aucun fichier pour cette tâche.")
    try:
        contenu = stockage().lire(tache.fichier_cle)
    except FichierIntrouvable:
        raise HTTPException(status_code=status.HTTP_410_GONE, detail="Le fichier a expiré : relancez l'opération.")
    except StockageFichiersIndisponible as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc))
    nom = tache.fichier_nom or "fichier"
    media = "application/pdf" if nom.endswith(".pdf") else "application/octet-stream"
    return Response(content=contenu, media_type=media, headers={"Content-Disposition": f'inline; filename="{nom}"'})
