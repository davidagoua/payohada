"""Canal gRPC partagé vers le moteur de paie.

Un seul canal par processus : gRPC multiplexe les appels concurrents sur une
même connexion HTTP/2 et le canal est sûr entre threads (les routes FastAPI
synchrones tournent dans un pool de threads).
"""
from __future__ import annotations

import json
import threading
import time
from typing import Any, Optional

import grpc

from app.config import settings


class MoteurIndisponible(RuntimeError):
    """Le moteur de paie ne répond pas (arrêté, injoignable ou trop lent)."""


#: Nouvelle tentative automatique sur une indisponibilité passagère (redémarrage
#: du sidecar) : les appels sont idempotents, le moteur n'ayant aucun état.
_SERVICE_CONFIG = json.dumps({
    "methodConfig": [{
        "name": [{"service": "paie.v1.MoteurPaie"}],
        "retryPolicy": {
            "maxAttempts": 4,
            "initialBackoff": "0.1s",
            "maxBackoff": "1s",
            "backoffMultiplier": 2,
            "retryableStatusCodes": ["UNAVAILABLE"],
        },
    }],
})

_verrou = threading.Lock()
_canal: Optional[grpc.Channel] = None
_stub: Any = None


def _obtenir_stub():
    global _canal, _stub
    if _stub is None:
        with _verrou:
            if _stub is None:
                from app.moteur import pb_grpc

                _canal = grpc.insecure_channel(
                    settings.MOTEUR_PAIE_ADDR,
                    options=[
                        ("grpc.enable_retries", 1),
                        ("grpc.service_config", _SERVICE_CONFIG),
                        ("grpc.keepalive_time_ms", 30_000),
                        # Après une panne du moteur, gRPC espace ses tentatives de
                        # reconnexion jusqu'à 120 s : l'API répondait 503 jusqu'à
                        # 2 min après le retour du moteur. Plafond à 5 s.
                        ("grpc.initial_reconnect_backoff_ms", 1_000),
                        ("grpc.max_reconnect_backoff_ms", 5_000),
                        ("grpc.max_receive_message_length", 64 * 1024 * 1024),
                        ("grpc.max_send_message_length", 64 * 1024 * 1024),
                    ],
                )
                _stub = pb_grpc.MoteurPaieStub(_canal)
    return _stub


def appeler(methode: str, requete, timeout: Optional[float] = None):
    """Appelle `methode` du moteur.

    Une saisie refusée par le moteur (`INVALID_ARGUMENT`) devient une
    `ValueError`, comme avec l'ancien moteur Python : les routes la traduisent
    déjà en 400. Toute autre erreur devient `MoteurIndisponible` (503).
    """
    from app.observabilite import moteur_appels, moteur_duree

    debut = time.perf_counter()
    try:
        reponse = getattr(_obtenir_stub(), methode)(requete, timeout=timeout or settings.MOTEUR_PAIE_TIMEOUT)
    except grpc.RpcError as exc:
        code = exc.code() if hasattr(exc, "code") else None
        details = exc.details() if hasattr(exc, "details") else str(exc)
        if code == grpc.StatusCode.INVALID_ARGUMENT:
            moteur_appels.labels(methode, "refus").inc()
            raise ValueError(details) from exc
        moteur_appels.labels(methode, "erreur").inc()
        nom = code.name if code is not None else "INCONNU"
        raise MoteurIndisponible(f"Moteur de paie indisponible ({nom}) : {details}") from exc
    finally:
        moteur_duree.labels(methode).observe(time.perf_counter() - debut)
    moteur_appels.labels(methode, "ok").inc()
    return reponse


def fermer() -> None:
    """Ferme le canal (arrêt de l'application, tests)."""
    global _canal, _stub
    with _verrou:
        if _canal is not None:
            _canal.close()
        _canal, _stub = None, None
