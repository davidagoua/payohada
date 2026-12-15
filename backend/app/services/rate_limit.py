"""Limiteurs de débit à fenêtre glissante (anti brute-force).

Avec `REDIS_URL`, les compteurs vivent dans Redis : ils sont partagés entre
workers et instances, et un attaquant ne peut plus contourner le quota en
tombant sur un autre processus. Sans Redis (développement, tests), ils sont
tenus en mémoire.

Si Redis devient injoignable, le limiteur laisse passer la requête et
journalise l'incident : bloquer toutes les connexions serait pire que
suspendre temporairement la protection.
"""
import logging
import threading
import time
from collections import defaultdict, deque
from typing import Deque, Dict

from fastapi import HTTPException, Request, status

from app.config import settings
from app.services import stockage

logger = logging.getLogger(__name__)


class SlidingWindowRateLimiter:
    def __init__(self, nom: str, max_attempts: int, window_seconds: int, message: str | None = None):
        #: Nom du limiteur : espace de clés distinct dans Redis.
        self.nom = nom
        #: Début du message de la 429 (« Réessayez dans N secondes. » suit).
        self.message = message or "Trop de tentatives de connexion."
        self.max_attempts = max_attempts
        self.window_seconds = window_seconds
        self._hits: Dict[str, Deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def _refuser(self, attente: float) -> None:
        retry_after = int(attente) + 1
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"{self.message} Réessayez dans {retry_after} secondes.",
            headers={"Retry-After": str(retry_after)},
        )

    def check(self, key: str) -> None:
        """Lève une 429 si la clé a dépassé le quota sur la fenêtre glissante."""
        if stockage.client_redis() is not None:
            try:
                attente = stockage.tentative_redis(self.nom, key, self.max_attempts, self.window_seconds)
            except Exception as exc:  # noqa: BLE001 - Redis injoignable : on laisse passer
                logger.error("Limiteur « %s » inopérant (Redis) : %s", self.nom, exc)
                return
            if attente is not None:
                self._refuser(attente)
            return

        now = time.monotonic()
        with self._lock:
            hits = self._hits[key]
            while hits and now - hits[0] > self.window_seconds:
                hits.popleft()
            if len(hits) >= self.max_attempts:
                self._refuser(self.window_seconds - (now - hits[0]))
            hits.append(now)

    def reset(self, key: str) -> None:
        if stockage.client_redis() is not None:
            try:
                stockage.effacer_redis(self.nom, key)
            except Exception as exc:  # noqa: BLE001
                logger.error("Remise à zéro du limiteur « %s » impossible : %s", self.nom, exc)
            return
        with self._lock:
            self._hits.pop(key, None)

    def reset_all(self) -> None:
        """Vide le compteur (tests, ou réinitialisation administrative)."""
        if stockage.client_redis() is not None:
            stockage.effacer_redis(self.nom)
            return
        with self._lock:
            self._hits.clear()


def client_ip(request: Request) -> str:
    """Adresse source réelle de l'appelant.

    L'application est servie derrière un reverse proxy (Caddy) qui renseigne
    `X-Forwarded-For`. Sans cette prise en compte, tous les utilisateurs
    partageraient le compteur de l'IP du proxy — et se bloqueraient mutuellement.
    """
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        # Premier maillon de la chaîne = client d'origine.
        return forwarded.split(",")[0].strip()

    real_ip = request.headers.get("x-real-ip")
    if real_ip:
        return real_ip.strip()

    return request.client.host if request.client else "unknown"


#: Quota par compte ciblé : protège un compte précis du bourrage d'identifiants.
compte_rate_limiter = SlidingWindowRateLimiter(
    "login-compte",
    max_attempts=settings.LOGIN_MAX_ATTEMPTS,
    window_seconds=settings.LOGIN_WINDOW_SECONDS,
)

#: Quota par adresse source : volontairement plus large, pour ne pas bloquer
#: tout un réseau (NAT d'entreprise) à cause d'un seul utilisateur.
ip_rate_limiter = SlidingWindowRateLimiter(
    "login-ip",
    max_attempts=settings.LOGIN_MAX_ATTEMPTS * 5,
    window_seconds=settings.LOGIN_WINDOW_SECONDS,
)

#: Quotas dédiés à la réinitialisation de mot de passe. Ils sont séparés de
#: ceux de la connexion pour qu'un utilisateur bloqué en connexion puisse
#: toujours récupérer son accès.
reinitialisation_compte_limiter = SlidingWindowRateLimiter(
    "reset-compte",
    max_attempts=5,
    window_seconds=900,
)
reinitialisation_ip_limiter = SlidingWindowRateLimiter(
    "reset-ip",
    max_attempts=20,
    window_seconds=900,
)
#: Protège l'endpoint de consommation du jeton (le jeton fait 256 bits, mais on
#: ne laisse pas pour autant un attaquant marteler l'API).
reset_token_limiter = SlidingWindowRateLimiter(
    "reset-jeton",
    max_attempts=20,
    window_seconds=900,
)

#: Assistant (chatbot) : par compte, une rafale courte et un plafond journalier,
#: chaque message coûtant un appel au modèle de langage.
assistant_minute_limiter = SlidingWindowRateLimiter(
    "assistant-minute",
    max_attempts=settings.ASSISTANT_MESSAGES_PAR_MINUTE,
    window_seconds=60,
    message="Trop de messages envoyés à l'assistant.",
)
assistant_jour_limiter = SlidingWindowRateLimiter(
    "assistant-jour",
    max_attempts=settings.ASSISTANT_MESSAGES_PAR_JOUR,
    window_seconds=86400,
    message="Quota journalier de l'assistant atteint.",
)

# Compatibilité avec les imports existants.
login_rate_limiter = compte_rate_limiter

#: Tous les limiteurs de l'application. Tenir cette liste à jour évite qu'un
#: nouveau quota échappe à la réinitialisation des tests.
TOUS_LES_LIMITEURS = (
    compte_rate_limiter,
    ip_rate_limiter,
    reinitialisation_compte_limiter,
    reinitialisation_ip_limiter,
    reset_token_limiter,
    assistant_minute_limiter,
    assistant_jour_limiter,
)


def reinitialiser_tous_les_limiteurs() -> None:
    """Remet tous les compteurs à zéro."""
    for limiteur in TOUS_LES_LIMITEURS:
        limiteur.reset_all()
