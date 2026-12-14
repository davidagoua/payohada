"""Journal d'audit des opérations sensibles (table `journal_audit`).

    journaliser(db, "constante.modifier", objet=constante, acteur=current_user,
                avant=avant, apres=instantane(constante))

L'entrée est ajoutée à la session de l'opération et validée avec elle. Elle ne
contient que des valeurs de paramétrage ou de statut : jamais de mot de passe
ni de jeton.
"""
from __future__ import annotations

import contextvars
from datetime import date, datetime
from decimal import Decimal
from typing import Any, Iterable, Optional

from sqlalchemy import inspect as sa_inspect
from sqlalchemy.orm import Session

from app.models.models import JournalAudit, Utilisateur

#: Adresse du client de la requête en cours (renseignée par `MiddlewareAudit`).
adresse_ip_courante: contextvars.ContextVar[Optional[str]] = contextvars.ContextVar(
    "adresse_ip_courante", default=None
)

#: Colonnes jamais journalisées.
_EXCLUES = frozenset({"hashed_password", "created_at", "updated_at"})

ACTEUR_CONSOLE = "console"


def _valeur(v: Any) -> Any:
    if isinstance(v, (datetime, date)):
        return v.isoformat()
    if isinstance(v, Decimal):
        return float(v)
    if isinstance(v, (str, int, float, bool)) or v is None:
        return v
    if isinstance(v, (list, tuple)):
        return [_valeur(x) for x in v]
    if isinstance(v, dict):
        return {str(k): _valeur(x) for k, x in v.items()}
    return str(v)


def instantane(obj: Any, champs: Optional[Iterable[str]] = None) -> dict:
    """Valeurs des colonnes d'un objet ORM, sérialisables en JSON."""
    colonnes = [c.key for c in sa_inspect(obj).mapper.column_attrs]
    retenus = [c for c in (champs or colonnes) if c not in _EXCLUES]
    return {c: _valeur(getattr(obj, c)) for c in retenus}


def differences(avant: dict, apres: dict) -> tuple[dict, dict]:
    """Ne garde que les champs dont la valeur a changé."""
    cles = [k for k in apres if avant.get(k) != apres.get(k)]
    return {k: avant.get(k) for k in cles}, {k: apres[k] for k in cles}


def journaliser(
    db: Session,
    action: str,
    *,
    objet_type: str,
    objet_id: Any = None,
    acteur: Optional[Utilisateur] = None,
    acteur_libelle: Optional[str] = None,
    dossier_id: Optional[int] = None,
    avant: Optional[dict] = None,
    apres: Optional[dict] = None,
    seulement_les_changements: bool = True,
) -> JournalAudit:
    """Ajoute une entrée au journal (validée avec la transaction en cours).

    Pour une mise à jour, passer l'instantané complet avant et après : seuls
    les champs modifiés sont conservés, sauf `seulement_les_changements=False`
    (les champs d'identification restent alors lisibles).
    """
    if avant is not None and apres is not None and seulement_les_changements:
        avant, apres = differences(avant, apres)
    entree = JournalAudit(
        utilisateur_id=acteur.id if acteur is not None else None,
        acteur=acteur_libelle or (acteur.email if acteur is not None else "systeme"),
        action=action,
        objet_type=objet_type,
        objet_id=None if objet_id is None else str(objet_id),
        dossier_id=dossier_id,
        avant=avant,
        apres=apres,
        adresse_ip=(adresse_ip_courante.get() or None),
    )
    db.add(entree)
    return entree


class MiddlewareAudit:
    """Middleware ASGI : retient l'adresse du client pour le journal.

    Derrière Caddy, l'adresse réelle est le premier maillon de
    `X-Forwarded-For` (même règle que les limiteurs de débit).
    """

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        adresse = None
        for nom, valeur in scope.get("headers") or ():
            if nom == b"x-forwarded-for":
                adresse = valeur.decode("latin-1").split(",")[0].strip()
                break
        if adresse is None and scope.get("client"):
            adresse = scope["client"][0]
        jeton = adresse_ip_courante.set((adresse or "")[:45] or None)
        try:
            await self.app(scope, receive, send)
        finally:
            adresse_ip_courante.reset(jeton)
