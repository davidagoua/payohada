"""Sessions : jeton d'accès court et jeton de rafraîchissement révocable.

* Le **jeton d'accès** est un JWT HS256 de courte durée
  (`ACCESS_TOKEN_EXPIRE_MINUTES`), envoyé dans l'en-tête `Authorization`. Il
  porte un identifiant (`jti`) qui permet de le révoquer avant son terme
  (déconnexion).
* Le **jeton de rafraîchissement** est une valeur aléatoire de 256 bits,
  transmise dans un cookie httpOnly. Seule son empreinte SHA-256 est stockée
  (Redis). Il est **à usage unique** : chaque renouvellement le remplace.
  Présenter une seconde fois un jeton déjà échangé trahit un vol : toute la
  famille de jetons issue de la même connexion est alors révoquée.

  Exception : pendant `REFRESH_REUSE_GRACE_SECONDS` après l'échange, le même
  jeton est encore accepté. Plusieurs onglets ouverts ensemble (restauration
  de session du navigateur) présentent le même cookie au même instant : sans
  ce délai, le second serait pris pour un voleur et tout serait déconnecté.
"""
from __future__ import annotations

import hashlib
import logging
import secrets
import time
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Optional

from sqlalchemy.orm import Session

from app.config import settings
from app.models.models import Utilisateur
from app.services import stockage
from app.services.espaces import cle_jeton_du_compte
from app.services.security import create_access_token

logger = logging.getLogger(__name__)


class SessionInvalide(Exception):
    """Jeton de rafraîchissement absent, expiré, révoqué ou rejoué."""


@dataclass
class JetonsSession:
    access_token: str
    refresh_token: str
    expires_in: int


def duree_refresh() -> int:
    return settings.REFRESH_TOKEN_EXPIRE_DAYS * 24 * 3600


def _empreinte(jeton: str) -> str:
    return hashlib.sha256(jeton.encode("utf-8")).hexdigest()


def donnees_jeton(db: Session, user: Utilisateur) -> dict:
    """Contenu du jeton d'accès : l'espace (`dom`) le lie à l'adresse du cabinet."""
    donnees = {"sub": user.supabase_uid, "email": user.email}
    espace = cle_jeton_du_compte(user, db)
    if espace:
        donnees["dom"] = espace
    return donnees


def _emettre(db: Session, user: Utilisateur, famille: str) -> JetonsSession:
    refresh = secrets.token_urlsafe(32)
    stockage.sessions().creer(
        _empreinte(refresh),
        {"sub": user.supabase_uid, "famille": famille},
        duree_refresh(),
    )
    return JetonsSession(
        access_token=create_access_token(donnees_jeton(db, user)),
        refresh_token=refresh,
        expires_in=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
    )


def ouvrir_session(db: Session, user: Utilisateur) -> JetonsSession:
    """Nouvelle connexion : nouvelle famille de jetons."""
    return _emettre(db, user, famille=uuid.uuid4().hex)


def renouveler_session(db: Session, refresh: Optional[str]) -> tuple[Utilisateur, JetonsSession]:
    """Échange un jeton de rafraîchissement contre une nouvelle paire.

    Lève `SessionInvalide` si le jeton est inconnu, ou si le compte ne peut
    plus se connecter. Un jeton rejoué révoque toute sa famille.
    """
    if not refresh:
        raise SessionInvalide("Aucun jeton de rafraîchissement.")
    magasin = stockage.sessions()
    donnees, trace = magasin.consommer(_empreinte(refresh), duree_refresh())
    if donnees is None:
        if not trace:
            raise SessionInvalide("Session expirée ou révoquée.")
        recent = time.time() - float(trace.get("ts", 0)) <= settings.REFRESH_REUSE_GRACE_SECONDS
        if recent and magasin.famille_active(trace["famille"]):
            # Renouvellement concurrent (plusieurs onglets) : toléré.
            donnees = {"sub": trace["sub"], "famille": trace["famille"]}
        else:
            logger.warning("Jeton de rafraîchissement rejoué : famille %s révoquée.", trace["famille"])
            magasin.revoquer_famille(trace["famille"])
            raise SessionInvalide("Session expirée ou révoquée.")

    user = db.query(Utilisateur).filter(Utilisateur.supabase_uid == donnees["sub"]).first()
    if user is None or not user.is_active:
        magasin.revoquer_famille(donnees["famille"])
        raise SessionInvalide("Compte introuvable ou désactivé.")
    return user, _emettre(db, user, famille=donnees["famille"])


def fermer_session(refresh: Optional[str], payload_acces: Optional[dict] = None) -> None:
    """Déconnexion : révoque la famille du jeton et, si fourni, le jeton d'accès."""
    magasin = stockage.sessions()
    if refresh:
        donnees = magasin.lire(_empreinte(refresh))
        if donnees:
            magasin.revoquer_famille(donnees["famille"])
    if payload_acces and payload_acces.get("jti") and payload_acces.get("exp"):
        restant = int(payload_acces["exp"] - datetime.now(timezone.utc).timestamp())
        if restant > 0:
            magasin.revoquer_acces(payload_acces["jti"], restant)


def fermer_toutes_les_sessions(user: Utilisateur) -> None:
    """Révoque toutes les sessions du compte (mot de passe changé ou réinitialisé)."""
    magasin = stockage.sessions()
    for famille in magasin.familles(user.supabase_uid):
        magasin.revoquer_famille(famille)
    magasin.oublier_utilisateur(user.supabase_uid)
