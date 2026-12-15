"""Clé de service partagée avec la Console (`INTERNAL_SERVICE_KEY`).

Protège les routes appelées par la Console seule : `/api/v1/internal/*`.
"""
from __future__ import annotations

import hmac
from typing import Optional

from fastapi import Header, HTTPException, status

from app.config import settings


def verifier_cle_service(
    x_service_key: Optional[str] = Header(default=None),
    authorization: Optional[str] = Header(default=None),
) -> None:
    """Clé de service dans `X-Service-Key`, ou `Authorization: Bearer <clé>`
    (forme native de Prometheus pour la collecte des métriques)."""
    attendue = settings.INTERNAL_SERVICE_KEY
    if not attendue:
        # Routes désactivées : ne pas révéler leur existence.
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not Found")
    if not x_service_key and authorization and authorization.lower().startswith("bearer "):
        x_service_key = authorization[7:].strip()
    if not x_service_key or not hmac.compare_digest(x_service_key.encode(), attendue.encode()):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Clé de service invalide.")
