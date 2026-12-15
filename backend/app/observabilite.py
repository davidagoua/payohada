"""Observabilité : erreurs vers Bugsink, métriques Prometheus.

**Bugsink** (protocole Sentry) : `initialiser_bugsink(composant)` est appelé par
l'API et par le worker. Chaque événement porte l'instance (le cabinet : un
même Bugsink reçoit les erreurs de toutes les instances), le composant et la
version. Aucune donnée personnelle ni montant n'est transmis : ni corps de
requête, ni cookies, ni en-têtes d'authentification, ni variables locales.

**Prometheus** : les compteurs et histogrammes de ce module sont exposés par
`GET /api/v1/internal/metriques` (clé de service). L'API tournant en plusieurs
processus, ils sont agrégés via `PROMETHEUS_MULTIPROC_DIR` quand il est
défini (le conteneur le fait). L'état de la file des tâches est lu en base à
chaque collecte : il reflète aussi le travail du worker, autre processus.
"""
from __future__ import annotations

import logging
import os
import time
from typing import Optional

from prometheus_client import (
    CONTENT_TYPE_LATEST,
    CollectorRegistry,
    Counter,
    Histogram,
    generate_latest,
)
from prometheus_client.core import GaugeMetricFamily

from app.config import settings

logger = logging.getLogger(__name__)


def nom_instance() -> str:
    """Identifiant de l'instance (cabinet) : `INSTANCE_NOM`, sinon le nom de
    la base, propre à chaque cabinet sur le PostgreSQL mutualisé."""
    if settings.INSTANCE_NOM:
        return settings.INSTANCE_NOM
    url = settings.DATABASE_URL or ""
    if url.startswith("sqlite"):
        return "local"
    try:
        from sqlalchemy.engine.url import make_url

        return make_url(url).database or "payohada"
    except Exception:  # noqa: BLE001
        return "payohada"


def version() -> str:
    return settings.VERSION_DEPLOYEE or settings.APP_VERSION


# ── Bugsink ───────────────────────────────────────────────────────────────

#: En-têtes jamais transmis, même si l'intégration les collectait.
_ENTETES_SENSIBLES = {"authorization", "cookie", "x-service-key", "x-payohada-secret", "set-cookie"}


def _nettoyer(evenement: dict, _indice: dict) -> Optional[dict]:
    """Dernier filtre avant envoi : retire tout ce qui pourrait contenir des
    données de paie ou d'authentification."""
    requete = evenement.get("request")
    if isinstance(requete, dict):
        requete.pop("data", None)
        requete.pop("cookies", None)
        requete.pop("query_string", None)
        entetes = requete.get("headers")
        if isinstance(entetes, dict):
            requete["headers"] = {k: v for k, v in entetes.items() if k.lower() not in _ENTETES_SENSIBLES}
    evenement.pop("user", None)
    return evenement


def initialiser_bugsink(composant: str) -> bool:
    """Active l'envoi des erreurs vers Bugsink si `BUGSINK_DSN` est défini.

    Les exceptions non gérées et les journaux de niveau ERROR deviennent des
    événements (intégration logging du SDK).
    """
    if not settings.BUGSINK_DSN:
        return False
    import sentry_sdk
    from sentry_sdk.integrations.fastapi import FastApiIntegration

    sentry_sdk.init(
        dsn=settings.BUGSINK_DSN,
        integrations=[FastApiIntegration()] if composant == "api" else [],
        environment=settings.BUGSINK_ENVIRONMENT,
        release=version(),
        server_name=nom_instance(),
        # Bugsink est un collecteur d'erreurs : les transactions de performance
        # y sont limitées (en-tête x-sentry-rate-limits) et consomment le quota
        # au détriment des erreurs. Désactivées par défaut.
        traces_sample_rate=settings.BUGSINK_TRACES_SAMPLE_RATE,
        send_default_pii=False,
        max_request_body_size="never",
        include_local_variables=False,
        before_send=_nettoyer,
    )
    sentry_sdk.set_tag("instance", nom_instance())
    sentry_sdk.set_tag("composant", composant)
    return True


# ── Prometheus ────────────────────────────────────────────────────────────

_SEUILS_HTTP = (0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10, 30)

http_requetes = Counter(
    "payohada_http_requetes_total",
    "Requêtes HTTP traitées par l'API.",
    ["methode", "route", "statut"],
)
http_duree = Histogram(
    "payohada_http_duree_secondes",
    "Durée de traitement des requêtes HTTP.",
    ["methode", "route"],
    buckets=_SEUILS_HTTP,
)
moteur_appels = Counter(
    "payohada_moteur_appels_total",
    "Appels au moteur de paie (gRPC), par résultat : ok, refus (saisie invalide), erreur.",
    ["methode", "resultat"],
)
moteur_duree = Histogram(
    "payohada_moteur_duree_secondes",
    "Durée des appels au moteur de paie.",
    ["methode"],
    buckets=(0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10, 30, 60),
)
bulletins_calcules = Counter(
    "payohada_bulletins_calcules_total",
    "Bulletins calculés (API et worker confondus si le worker partage le répertoire multiprocessus).",
)


def route_de(scope: dict) -> str:
    """Gabarit de la route (`/api/v1/bulletins/{bulletin_id}`), jamais le
    chemin réel : un identifiant par série ferait exploser la cardinalité."""
    # FastAPI ≥ 0.13x n'aplatit plus les routeurs inclus : `scope["route"]`
    # porte le chemin relatif à son routeur (« /sante »), le contexte effectif
    # le chemin complet (« /api/v1/sante »). Couvert par test_observabilite.
    contexte = (scope.get("fastapi") or {}).get("effective_route_context")
    chemin = getattr(contexte, "path_format", None) or getattr(scope.get("route"), "path", None)
    return chemin or "non_routee"


class MiddlewareMetriques:
    """Middleware ASGI : compte et chronomètre chaque requête HTTP."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        debut = time.perf_counter()
        statut = {"code": 500}

        async def envoyer(message):
            if message["type"] == "http.response.start":
                statut["code"] = message["status"]
            await send(message)

        try:
            await self.app(scope, receive, envoyer)
        finally:
            route = route_de(scope)
            methode = scope.get("method", "GET")
            http_requetes.labels(methode, route, str(statut["code"])).inc()
            http_duree.labels(methode, route).observe(time.perf_counter() - debut)


class CollecteurEtat:
    """Métriques lues en base à chaque collecte : file des tâches de fond et
    disponibilité des composants. Indépendantes du processus qui collecte."""

    def collect(self):
        from sqlalchemy import func

        from app.database import SessionLocal
        from app.models.models import Tache

        info = GaugeMetricFamily("payohada_info", "Nom de l'instance et version déployée.", labels=["nom_instance", "version"])
        info.add_metric([nom_instance(), version()], 1)
        yield info

        taches = GaugeMetricFamily("payohada_taches", "Tâches de fond par statut.", labels=["statut"])
        attente = GaugeMetricFamily(
            "payohada_taches_attente_max_secondes",
            "Ancienneté de la plus vieille tâche en attente (0 si aucune).",
        )
        echecs = GaugeMetricFamily(
            "payohada_taches_echouees_1h",
            "Tâches terminées en échec au cours de la dernière heure, par type.",
            labels=["type"],
        )
        duree = GaugeMetricFamily(
            "payohada_taches_duree_moyenne_1h_secondes",
            "Durée moyenne des tâches terminées au cours de la dernière heure, par type.",
            labels=["type"],
        )
        base_ok = 1
        try:
            with SessionLocal() as db:
                par_statut = dict(db.query(Tache.statut, func.count()).group_by(Tache.statut).all())
                for statut in ("en_attente", "en_cours", "terminee", "echouee"):
                    taches.add_metric([statut], par_statut.get(statut, 0))
                plus_vieille = db.query(func.min(Tache.created_at)).filter(Tache.statut == "en_attente").scalar()
                attente.add_metric([], _age_secondes(plus_vieille))
                depuis = _il_y_a_une_heure()
                for type_, nombre in (
                    db.query(Tache.type, func.count())
                    .filter(Tache.statut == "echouee", Tache.fin_le >= depuis)
                    .group_by(Tache.type).all()
                ):
                    echecs.add_metric([type_], nombre)
                durees: dict[str, list[float]] = {}
                for type_, debut, fin in (
                    db.query(Tache.type, Tache.debut_le, Tache.fin_le)
                    .filter(Tache.statut == "terminee", Tache.fin_le >= depuis, Tache.debut_le.isnot(None)).all()
                ):
                    durees.setdefault(type_, []).append(max(0.0, (_aware(fin) - _aware(debut)).total_seconds()))
                for type_, valeurs in durees.items():
                    duree.add_metric([type_], sum(valeurs) / len(valeurs))
        except Exception as exc:  # noqa: BLE001 - la collecte ne doit jamais échouer
            logger.warning("Métriques : base injoignable : %s", exc)
            base_ok = 0
        else:
            yield taches
            yield attente
            yield echecs
            yield duree

        composants = GaugeMetricFamily(
            "payohada_composant_disponible", "1 si le composant répond, 0 sinon.", labels=["composant"]
        )
        composants.add_metric(["base"], base_ok)
        for nom, ok in _sondes().items():
            composants.add_metric([nom], 1 if ok else 0)
        yield composants


def _aware(d):
    from datetime import timezone

    return d if d is None or d.tzinfo else d.replace(tzinfo=timezone.utc)


def _age_secondes(d) -> float:
    from datetime import datetime, timezone

    if d is None:
        return 0.0
    return max(0.0, (datetime.now(timezone.utc) - _aware(d)).total_seconds())


def _il_y_a_une_heure():
    from datetime import datetime, timedelta, timezone

    return datetime.now(timezone.utc) - timedelta(hours=1)


def _sondes() -> dict[str, bool]:
    """Moteur, Redis et stockage des fichiers (la base est sondée ci-dessus)."""
    from app.routers import sante

    return {
        "moteur_paie": sante._verifier("moteur de paie", sante._moteur),
        "redis": sante._verifier("redis", sante._redis),
        "fichiers": sante._verifier("fichiers", sante._fichiers),
    }


def exposition() -> tuple[bytes, str]:
    """Texte d'exposition Prometheus de l'instance."""
    registre = CollectorRegistry()
    if os.environ.get("PROMETHEUS_MULTIPROC_DIR"):
        from prometheus_client import multiprocess

        multiprocess.MultiProcessCollector(registre)
    else:
        for collecteur in (http_requetes, http_duree, moteur_appels, moteur_duree, bulletins_calcules):
            registre.register(collecteur)
    registre.register(CollecteurEtat())
    return generate_latest(registre), CONTENT_TYPE_LATEST


def processus_termine(pid: int) -> None:
    """À appeler quand un processus de l'API s'arrête (mode multiprocessus)."""
    if os.environ.get("PROMETHEUS_MULTIPROC_DIR"):
        from prometheus_client import multiprocess

        multiprocess.mark_process_dead(pid)

