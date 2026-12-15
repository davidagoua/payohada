"""Assistant (chatbot) : relais authentifié vers le workflow n8n.

Le navigateur ne connaît plus l'URL du webhook : il appelle l'API, qui
vérifie la session, applique un quota par compte et relaie le flux de
réponse de n8n tel quel (NDJSON). L'identifiant de conversation transmis à
n8n est préfixé par l'identifiant du compte : un utilisateur ne peut pas
lire ni polluer la mémoire de conversation d'un autre.
"""
import logging
import re
from typing import AsyncIterator

import httpx
from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from app.config import settings
from app.models.models import Utilisateur
from app.services.rate_limit import assistant_jour_limiter, assistant_minute_limiter
from app.services.security import get_current_user

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/assistant", tags=["Assistant"])

TAILLE_MAX_MESSAGE = 4000


class EtatAssistant(BaseModel):
    disponible: bool


class MessageAssistant(BaseModel):
    message: str = Field(min_length=1, max_length=TAILLE_MAX_MESSAGE)
    #: Identifiant de conversation choisi par le navigateur (nouvelle
    #: conversation = nouvel identifiant).
    conversation: str = Field(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")


@router.get("/etat", response_model=EtatAssistant)
def etat_assistant(utilisateur: Utilisateur = Depends(get_current_user)) -> EtatAssistant:
    return EtatAssistant(disponible=bool(settings.ASSISTANT_WEBHOOK_URL))


@router.post(
    "/messages",
    response_class=StreamingResponse,
    responses={200: {"content": {"application/x-ndjson": {}}, "description": "Réponse en flux (NDJSON de n8n)."}},
)
async def envoyer_message(
    corps: MessageAssistant,
    utilisateur: Utilisateur = Depends(get_current_user),
) -> StreamingResponse:
    if not settings.ASSISTANT_WEBHOOK_URL:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "L'assistant n'est pas configuré sur cette instance.")
    texte = corps.message.strip()
    if not texte:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Message vide.")
    cle = str(utilisateur.id)
    assistant_minute_limiter.check(cle)
    assistant_jour_limiter.check(cle)

    entetes = {"Content-Type": "application/json"}
    if settings.ASSISTANT_WEBHOOK_SECRET:
        entetes["X-Payohada-Secret"] = settings.ASSISTANT_WEBHOOK_SECRET
    charge = {
        "action": "sendMessage",
        "chatInput": texte,
        "sessionId": f"u{utilisateur.id}_{re.sub(r'[^A-Za-z0-9_-]', '', corps.conversation)}",
    }

    client = httpx.AsyncClient(timeout=httpx.Timeout(settings.ASSISTANT_TIMEOUT, connect=10))
    try:
        requete = client.build_request("POST", settings.ASSISTANT_WEBHOOK_URL, json=charge, headers=entetes)
        reponse = await client.send(requete, stream=True)
    except httpx.HTTPError as exc:
        await client.aclose()
        logger.error("Assistant injoignable : %s", exc)
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, "L'assistant est momentanément injoignable.") from exc
    if reponse.status_code >= 400:
        await reponse.aclose()
        await client.aclose()
        logger.error("Assistant : réponse HTTP %s du webhook", reponse.status_code)
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, "L'assistant a renvoyé une erreur.")

    async def flux() -> AsyncIterator[bytes]:
        try:
            async for morceau in reponse.aiter_raw():
                yield morceau
        except httpx.HTTPError as exc:
            logger.error("Assistant : flux interrompu : %s", exc)
        finally:
            await reponse.aclose()
            await client.aclose()

    return StreamingResponse(
        flux(),
        media_type=reponse.headers.get("content-type", "application/x-ndjson"),
        headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"},
    )
