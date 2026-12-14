"""Point de santé de l'API, pour les healthchecks (Docker, Coolify, supervision).

`GET /api/v1/sante` vérifie la base (indispensable : 503 si elle ne répond
pas) et signale l'état des dépendances dont seules certaines fonctions
dépendent (Redis, moteur de paie, stockage des fichiers) : l'API reste
utilisable sans elles, la réponse est alors 200 avec `"statut": "degrade"`.

Aucune donnée ni message d'erreur n'est exposé : la route est publique.
"""
from __future__ import annotations

import logging

from fastapi import APIRouter
from fastapi.responses import JSONResponse
from sqlalchemy import text

from app.database import SessionLocal
from app.moteur import appeler, pb
from app.services import fichiers, stockage

router = APIRouter(tags=["Santé"])
logger = logging.getLogger(__name__)


def _verifier(nom: str, fonction) -> bool:
    try:
        fonction()
        return True
    except Exception as exc:  # noqa: BLE001 - un échec = composant indisponible
        logger.warning("Santé : %s indisponible : %s", nom, exc)
        return False


def _base() -> None:
    db = SessionLocal()
    try:
        db.execute(text("select 1"))
    finally:
        db.close()


def _redis() -> None:
    client = stockage.client_redis()
    if client is not None:
        client.ping()


def _moteur() -> None:
    appeler("MajorationHeureSup", pb.MajorationHeureSupRequest(code="HS15"), timeout=2)


def _fichiers() -> None:
    fichiers.stockage().existe("sante/sonde")


@router.get("/sante")
@router.get("/health", include_in_schema=False)  # alias attendu par la Console
def sante():
    composants = {
        "base": _verifier("base", _base),
        "redis": _verifier("redis", _redis),
        "moteur_paie": _verifier("moteur de paie", _moteur),
        "fichiers": _verifier("stockage des fichiers", _fichiers),
    }
    etat = {k: ("ok" if v else "indisponible") for k, v in composants.items()}
    if not composants["base"]:
        return JSONResponse(status_code=503, content={"statut": "indisponible", "composants": etat})
    statut = "ok" if all(composants.values()) else "degrade"
    return {"statut": statut, "composants": etat}
