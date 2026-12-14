"""Tâches de fond : traitements longs exécutés hors de la requête HTTP.

Une route qui lance un traitement long (calcul de paie en lot, envoi de
bulletins par e-mail, PDF groupé, import) enregistre une `Tache` et répond
aussitôt (202) ; le navigateur suit ensuite son avancement sur
`GET /api/v1/taches/{id}`.

* Mode « file » (production, PostgreSQL) : la table `taches` sert de file
  d'attente. Le worker (`python -m app.taches.worker`) réserve les tâches avec
  `FOR UPDATE SKIP LOCKED` : plusieurs workers se partagent la file sans
  jamais exécuter deux fois la même tâche.
* Mode « immédiat » (développement SQLite, tests) : la tâche est exécutée
  dans la requête, qui renvoie directement son résultat.

Un traitement est une fonction `(db, tache, avancement) -> dict` déclarée
avec `@traitement("type")` dans `app.taches.traitements`. Il lève
`ValueError` pour un refus à montrer tel quel à l'utilisateur.
"""
from __future__ import annotations

import logging
import time
import uuid
from datetime import datetime, timedelta, timezone
from typing import Callable, Optional

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.config import settings
from app.database import SessionLocal
from app.models.models import Tache

logger = logging.getLogger(__name__)

EN_ATTENTE, EN_COURS, TERMINEE, ECHOUEE = "en_attente", "en_cours", "terminee", "echouee"
STATUTS_FINAUX = (TERMINEE, ECHOUEE)

#: Une tâche en cours sans signe de vie depuis ce délai est déclarée interrompue.
DELAI_INTERRUPTION = timedelta(minutes=2)

Traitement = Callable[[Session, Tache, "Avancement"], Optional[dict]]
TRAITEMENTS: dict[str, Traitement] = {}


def traitement(type_tache: str) -> Callable[[Traitement], Traitement]:
    """Déclare la fonction qui exécute les tâches de ce type."""
    def enregistrer(fonction: Traitement) -> Traitement:
        TRAITEMENTS[type_tache] = fonction
        return fonction
    return enregistrer


def _maintenant() -> datetime:
    return datetime.now(timezone.utc)


def mode_execution() -> str:
    mode = (settings.TACHES_EXECUTION or "").strip().lower()
    if mode in ("file", "immediate"):
        return mode
    return "file" if settings.DATABASE_URL.startswith("postgres") else "immediate"


class Avancement:
    """Publie l'avancement d'une tâche, dans sa propre session.

    Les écritures sont espacées (au plus deux par seconde) : un traitement peut
    l'appeler à chaque élément sans surcharger la base. En mode immédiat,
    personne ne suit la tâche pendant la requête : rien n'est écrit.
    """

    INTERVALLE = 0.5

    def __init__(self, tache_id: str, publier: bool):
        self.tache_id = tache_id
        self.publier = publier
        self._derniere = 0.0
        self.fichier: Optional[tuple[str, str]] = None

    def __call__(self, fait: int, total: Optional[int] = None, message: Optional[str] = None) -> None:
        if not self.publier:
            return
        maintenant = time.monotonic()
        if total is None or fait < total:
            if maintenant - self._derniere < self.INTERVALLE:
                return
        self._derniere = maintenant
        valeurs = {"progression": fait, "battement_le": _maintenant()}
        if total is not None:
            valeurs["total"] = total
        if message is not None:
            valeurs["message"] = message[:255]
        with SessionLocal() as db:
            db.query(Tache).filter(Tache.id == self.tache_id).update(valeurs, synchronize_session=False)
            db.commit()

    def joindre_fichier(self, cle: str, nom: str) -> None:
        """Fichier produit par la tâche (déjà déposé dans le stockage)."""
        self.fichier = (cle, nom)


def soumettre(
    db: Session, *, type_tache: str, libelle: str, utilisateur_id: int,
    parametres: dict, dossier_id: Optional[int] = None, total: int = 0,
) -> Tache:
    """Enregistre une tâche ; en mode immédiat, l'exécute aussitôt."""
    if type_tache not in TRAITEMENTS:
        raise KeyError(f"Type de tâche inconnu : {type_tache}")
    tache = Tache(
        id=str(uuid.uuid4()), type=type_tache, libelle=libelle[:255], statut=EN_ATTENTE,
        utilisateur_id=utilisateur_id, dossier_id=dossier_id, parametres=parametres,
        progression=0, total=total, tentatives=0,
    )
    db.add(tache)
    db.commit()
    if mode_execution() == "immediate":
        executer(tache.id)
    db.refresh(tache)
    return tache


def _message_erreur(exc: Exception) -> str:
    from app.moteur import MoteurIndisponible
    from app.services.fichiers import StockageFichiersIndisponible

    if isinstance(exc, (ValueError, LookupError)):
        return str(exc) or "Opération refusée."
    if isinstance(exc, MoteurIndisponible):
        return "Le moteur de paie est indisponible. Réessayez dans quelques instants."
    if isinstance(exc, StockageFichiersIndisponible):
        return "Le stockage des fichiers est indisponible. Réessayez dans quelques instants."
    return "Erreur inattendue pendant le traitement. L'équipe technique en a été informée."


def executer(tache_id: str) -> None:
    """Exécute une tâche et enregistre son résultat (ou son échec)."""
    publier = mode_execution() == "file"
    with SessionLocal() as db:
        tache = db.get(Tache, tache_id)
        if tache is None or tache.statut in STATUTS_FINAUX:
            return
        if tache.statut == EN_ATTENTE:  # mode immédiat : pas de réservation préalable
            tache.statut, tache.debut_le, tache.battement_le = EN_COURS, _maintenant(), _maintenant()
            tache.tentatives = (tache.tentatives or 0) + 1
            db.commit()
        fonction = TRAITEMENTS.get(tache.type)
        avancement = Avancement(tache_id, publier)
        debut = time.monotonic()
        try:
            if fonction is None:
                raise RuntimeError(f"Aucun traitement pour le type « {tache.type} »")
            resultat = fonction(db, tache, avancement)
        except Exception as exc:  # noqa: BLE001 - toute erreur termine la tâche
            db.rollback()
            if not isinstance(exc, (ValueError, LookupError)):
                logger.exception("Tâche %s (%s) en échec", tache_id, tache.type)
            tache = db.get(Tache, tache_id)
            tache.statut, tache.erreur, tache.fin_le = ECHOUEE, _message_erreur(exc), _maintenant()
            db.commit()
            return
        db.rollback()  # écritures du traitement déjà validées par lui-même
        tache = db.get(Tache, tache_id)
        tache.statut, tache.resultat, tache.fin_le = TERMINEE, resultat or {}, _maintenant()
        tache.progression = max(tache.progression or 0, tache.total or 0)
        if avancement.fichier:
            tache.fichier_cle, tache.fichier_nom = avancement.fichier
        db.commit()
        logger.info("Tâche %s (%s) terminée en %.1f s", tache_id, tache.type, time.monotonic() - debut)


# ── Worker (mode « file », PostgreSQL) ────────────────────────────────────

_RESERVER = text("""
    UPDATE taches
       SET statut = 'en_cours', debut_le = now(), battement_le = now(),
           tentatives = tentatives + 1, updated_at = now()
     WHERE id = (
           SELECT id FROM taches
            WHERE statut = 'en_attente'
            ORDER BY created_at
              FOR UPDATE SKIP LOCKED
            LIMIT 1)
 RETURNING id
""")


def reserver() -> Optional[str]:
    """Réserve la plus ancienne tâche en attente, ou `None` si la file est vide."""
    with SessionLocal() as db:
        tache_id = db.execute(_RESERVER).scalar()
        db.commit()
        return tache_id


def signaler_vie(tache_ids: list[str]) -> None:
    """Battement des tâches en cours : elles ne seront pas déclarées interrompues."""
    if not tache_ids:
        return
    with SessionLocal() as db:
        db.query(Tache).filter(Tache.id.in_(tache_ids), Tache.statut == EN_COURS).update(
            {"battement_le": _maintenant()}, synchronize_session=False,
        )
        db.commit()


def recuperer_interrompues() -> int:
    """Tâches en cours dont le worker a disparu : déclarées en échec.

    Elles ne sont pas relancées automatiquement : un envoi d'e-mails
    interrompu en partie ne doit pas être renvoyé en double.
    """
    limite = _maintenant() - DELAI_INTERRUPTION
    with SessionLocal() as db:
        nombre = db.query(Tache).filter(Tache.statut == EN_COURS, Tache.battement_le < limite).update({
            "statut": ECHOUEE, "fin_le": _maintenant(),
            "erreur": "Traitement interrompu (redémarrage du service). Relancez l'opération.",
        }, synchronize_session=False)
        db.commit()
    if nombre:
        logger.warning("%d tâche(s) interrompue(s) déclarée(s) en échec", nombre)
    return nombre


def purger() -> int:
    """Supprime les tâches terminées depuis plus de `TACHES_RETENTION_JOURS`, et leurs fichiers."""
    from app.services.fichiers import FichierIntrouvable, stockage

    limite = _maintenant() - timedelta(days=settings.TACHES_RETENTION_JOURS)
    with SessionLocal() as db:
        anciennes = db.query(Tache).filter(Tache.statut.in_(STATUTS_FINAUX), Tache.fin_le < limite).all()
        for tache in anciennes:
            if tache.fichier_cle:
                try:
                    stockage().supprimer(tache.fichier_cle)
                except FichierIntrouvable:
                    pass
            db.delete(tache)
        db.commit()
        return len(anciennes)


# Enregistre les traitements (décorateur @traitement).
from app.taches import traitements  # noqa: E402,F401
