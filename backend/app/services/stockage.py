"""Stockage partagé : sessions et limiteurs de débit.

En production, tout passe par **Redis** (`REDIS_URL`) : les jetons de
rafraîchissement, les révocations et les compteurs anti brute-force sont
ainsi partagés entre les workers et les instances, et survivent à un
redémarrage de l'API.

Sans `REDIS_URL` (développement, tests), un stockage en mémoire de même
comportement prend le relais. Il ne vaut que pour un processus unique.
"""
from __future__ import annotations

import json
import logging
import threading
import time
import uuid
from typing import Any, Optional

from app.config import settings

logger = logging.getLogger(__name__)

_verrou = threading.Lock()
_client: Any = None


def client_redis():
    """Client Redis partagé, ou `None` si `REDIS_URL` n'est pas renseigné."""
    global _client
    if not settings.REDIS_URL:
        return None
    if _client is None:
        with _verrou:
            if _client is None:
                import redis

                _client = redis.Redis.from_url(
                    settings.REDIS_URL,
                    decode_responses=True,
                    socket_timeout=2,
                    socket_connect_timeout=2,
                    health_check_interval=30,
                )
    return _client


def prefixe_redis() -> str:
    """Préfixe des clés Redis, isolé par cabinet quand Redis est mutualisé.

    Le préfixe explicite (`REDIS_PREFIXE`) est prioritaire. Sinon, le nom de la
    base PostgreSQL de l'instance est utilisé : chaque cabinet ayant sa propre
    base dans le Postgres mutualisé, deux cabinets qui partagent le même Redis
    obtiennent des espaces de clés distincts (sessions, révocations, limiteurs).
    """
    prefixe = (settings.REDIS_PREFIXE or "").strip()
    if prefixe:
        return prefixe if prefixe.endswith(":") else prefixe + ":"

    url = settings.DATABASE_URL or ""
    if url.startswith("sqlite"):
        return "payohada:"
    try:
        from sqlalchemy.engine.url import make_url

        base = make_url(url).database
    except Exception:  # noqa: BLE001 - configuration incomplète : préfixe neutre
        base = None
    return f"payohada:{base}:" if base else "payohada:"


def cle(*parties: str) -> str:
    return prefixe_redis() + ":".join(parties)


class StockageIndisponible(RuntimeError):
    """Redis ne répond pas : les sessions ne peuvent être ni créées ni vérifiées."""


# ═══════════════════════════════════════════════════════════════════════
#  Sessions (jetons de rafraîchissement et révocations)
# ═══════════════════════════════════════════════════════════════════════

class _SessionsMemoire:
    """Équivalent en mémoire du stockage Redis des sessions."""

    def __init__(self):
        self._valeurs: dict[str, tuple[float, Any]] = {}
        self._lock = threading.Lock()

    def _lire(self, k: str):
        entree = self._valeurs.get(k)
        if entree is None:
            return None
        expire, valeur = entree
        if expire < time.time():
            self._valeurs.pop(k, None)
            return None
        return valeur

    def _ecrire(self, k: str, valeur, ttl: int) -> None:
        self._valeurs[k] = (time.time() + ttl, valeur)

    def creer(self, empreinte: str, donnees: dict, ttl: int) -> None:
        with self._lock:
            self._ecrire(cle("refresh", empreinte), dict(donnees), ttl)
            for k, membre in ((cle("famille", donnees["famille"]), empreinte),
                              (cle("utilisateur", donnees["sub"]), donnees["famille"])):
                ensemble = set(self._lire(k) or ())
                ensemble.add(membre)
                self._ecrire(k, ensemble, ttl)

    def consommer(self, empreinte: str, ttl_trace: int) -> tuple[Optional[dict], Optional[dict]]:
        with self._lock:
            donnees = self._lire(cle("refresh", empreinte))
            if donnees is not None:
                self._valeurs.pop(cle("refresh", empreinte), None)
                self._ecrire(cle("utilise", empreinte), {**donnees, "ts": time.time()}, ttl_trace)
                return donnees, None
            return None, self._lire(cle("utilise", empreinte))

    def famille_active(self, famille: str) -> bool:
        with self._lock:
            return bool(self._lire(cle("famille", famille)))

    def lire(self, empreinte: str) -> Optional[dict]:
        with self._lock:
            return self._lire(cle("refresh", empreinte))

    def revoquer_famille(self, famille: str) -> None:
        with self._lock:
            for empreinte in self._lire(cle("famille", famille)) or ():
                self._valeurs.pop(cle("refresh", empreinte), None)
            self._valeurs.pop(cle("famille", famille), None)

    def familles(self, sub: str) -> set[str]:
        with self._lock:
            return set(self._lire(cle("utilisateur", sub)) or ())

    def oublier_utilisateur(self, sub: str) -> None:
        with self._lock:
            self._valeurs.pop(cle("utilisateur", sub), None)

    def revoquer_acces(self, jti: str, ttl: int) -> None:
        with self._lock:
            self._ecrire(cle("jti", jti), True, max(1, ttl))

    def acces_revoque(self, jti: str) -> bool:
        with self._lock:
            return bool(self._lire(cle("jti", jti)))

    def vider(self) -> None:
        with self._lock:
            self._valeurs.clear()


class _SessionsRedis:
    """Sessions dans Redis.

    * `refresh:<empreinte>` → JSON {sub, dom, famille}, TTL = durée de session ;
    * `famille:<id>` → empreintes de la famille (rotations d'une même connexion) ;
    * `utilisateur:<sub>` → familles ouvertes par le compte ;
    * `utilise:<empreinte>` → trace d'un jeton déjà échangé {sub, famille, ts}
      (délai de grâce et détection de rejeu) ;
    * `jti:<id>` → jeton d'accès révoqué avant son expiration.
    """

    def __init__(self, r):
        self.r = r

    def _executer(self, fonction):
        import redis

        try:
            return fonction()
        except redis.RedisError as exc:
            logger.error("Redis indisponible pour les sessions : %s", exc)
            raise StockageIndisponible(str(exc)) from exc

    def creer(self, empreinte: str, donnees: dict, ttl: int) -> None:
        def f():
            pipe = self.r.pipeline()
            pipe.set(cle("refresh", empreinte), json.dumps(donnees), ex=ttl)
            pipe.sadd(cle("famille", donnees["famille"]), empreinte)
            pipe.expire(cle("famille", donnees["famille"]), ttl)
            pipe.sadd(cle("utilisateur", donnees["sub"]), donnees["famille"])
            pipe.expire(cle("utilisateur", donnees["sub"]), ttl)
            pipe.execute()
        self._executer(f)

    def consommer(self, empreinte: str, ttl_trace: int) -> tuple[Optional[dict], Optional[dict]]:
        def f():
            brut = self.r.getdel(cle("refresh", empreinte))
            if brut is not None:
                donnees = json.loads(brut)
                self.r.set(cle("utilise", empreinte), json.dumps({**donnees, "ts": time.time()}), ex=ttl_trace)
                return donnees, None
            trace = self.r.get(cle("utilise", empreinte))
            return None, (json.loads(trace) if trace else None)
        return self._executer(f)

    def famille_active(self, famille: str) -> bool:
        return bool(self._executer(lambda: self.r.exists(cle("famille", famille))))

    def lire(self, empreinte: str) -> Optional[dict]:
        brut = self._executer(lambda: self.r.get(cle("refresh", empreinte)))
        return json.loads(brut) if brut else None

    def revoquer_famille(self, famille: str) -> None:
        def f():
            empreintes = self.r.smembers(cle("famille", famille))
            pipe = self.r.pipeline()
            for e in empreintes:
                pipe.delete(cle("refresh", e))
            pipe.delete(cle("famille", famille))
            pipe.execute()
        self._executer(f)

    def familles(self, sub: str) -> set[str]:
        return set(self._executer(lambda: self.r.smembers(cle("utilisateur", sub))))

    def oublier_utilisateur(self, sub: str) -> None:
        self._executer(lambda: self.r.delete(cle("utilisateur", sub)))

    def revoquer_acces(self, jti: str, ttl: int) -> None:
        self._executer(lambda: self.r.set(cle("jti", jti), "1", ex=max(1, ttl)))

    def acces_revoque(self, jti: str) -> bool:
        return bool(self._executer(lambda: self.r.exists(cle("jti", jti))))

    def vider(self) -> None:
        def f():
            for prefixe in ("refresh", "famille", "utilisateur", "utilise", "jti"):
                for k in self.r.scan_iter(match=cle(prefixe, "*")):
                    self.r.delete(k)
        self._executer(f)


_sessions_memoire = _SessionsMemoire()


def sessions():
    r = client_redis()
    return _SessionsRedis(r) if r is not None else _sessions_memoire


# ═══════════════════════════════════════════════════════════════════════
#  Limiteur de débit à fenêtre glissante
# ═══════════════════════════════════════════════════════════════════════

#: Script atomique : purge la fenêtre, compte, puis enregistre la tentative si
#: le quota n'est pas atteint. Retourne {1} si autorisé, sinon {0, plus_ancien}.
_SCRIPT_FENETRE = """
local cle = KEYS[1]
local maintenant = tonumber(ARGV[1])
local fenetre = tonumber(ARGV[2])
local maximum = tonumber(ARGV[3])
redis.call('ZREMRANGEBYSCORE', cle, '-inf', maintenant - fenetre)
if redis.call('ZCARD', cle) >= maximum then
  local plus_ancien = redis.call('ZRANGE', cle, 0, 0, 'WITHSCORES')
  return {0, plus_ancien[2]}
end
redis.call('ZADD', cle, maintenant, ARGV[4])
redis.call('PEXPIRE', cle, math.ceil(fenetre * 1000))
return {1}
"""


def tentative_redis(nom: str, cle_limite: str, maximum: int, fenetre: int) -> Optional[float]:
    """Enregistre une tentative. Retourne `None` si autorisée, sinon le délai
    d'attente en secondes. Lève `redis.RedisError` si Redis est injoignable."""
    r = client_redis()
    maintenant = time.time()
    resultat = r.eval(
        _SCRIPT_FENETRE, 1, cle("rl", nom, cle_limite),
        maintenant, fenetre, maximum, f"{maintenant}:{uuid.uuid4().hex}",
    )
    if int(resultat[0]) == 1:
        return None
    return fenetre - (maintenant - float(resultat[1]))


def effacer_redis(nom: str, cle_limite: Optional[str] = None) -> None:
    r = client_redis()
    if cle_limite is not None:
        r.delete(cle("rl", nom, cle_limite))
        return
    for k in r.scan_iter(match=cle("rl", nom, "*")):
        r.delete(k)
