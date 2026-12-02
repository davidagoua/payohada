import hashlib
import hmac
import logging
import os
import uuid
from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
import jwt
from jwt import InvalidTokenError
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.models.models import Utilisateur

logger = logging.getLogger(__name__)

security = HTTPBearer()


def _secret() -> str:
    if not settings.JWT_SECRET:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Configuration d'authentification incomplète (JWT_SECRET absent).",
        )
    return settings.JWT_SECRET


def decoder_jeton(token: str) -> dict:
    """Vérifie la signature et l'expiration d'un jeton d'accès.

    Lève `InvalidTokenError` si le jeton est invalide, expiré ou n'est pas un
    jeton d'accès.
    """
    payload = jwt.decode(token, _secret(), algorithms=[settings.ALGORITHM], options={"verify_aud": False})
    if payload.get("typ") != "access":
        raise InvalidTokenError("Ce jeton n'est pas un jeton d'accès.")
    return payload


def get_current_user(
    request: Request,
    credentials: HTTPAuthorizationCredentials = Depends(security),
    db: Session = Depends(get_db)
) -> Utilisateur:
    """Valide le jeton porteur et retourne l'utilisateur local correspondant.

    Aucun compte n'est créé implicitement : un jeton dont le `sub` est inconnu
    est rejeté. Un jeton révoqué (déconnexion) est refusé jusqu'à son terme.
    """
    from app.services import stockage

    try:
        payload = decoder_jeton(credentials.credentials)
        supabase_uid = payload.get("sub")
        if not supabase_uid:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Jeton invalide (champ sub manquant).",
                headers={"WWW-Authenticate": "Bearer"},
            )
    except InvalidTokenError as e:
        logger.warning("Jeton JWT refusé: %s", e)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Jeton invalide ou expiré.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    if payload.get("jti") and stockage.sessions().acces_revoque(payload["jti"]):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session fermée. Reconnectez-vous.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    user = db.query(Utilisateur).filter(Utilisateur.supabase_uid == supabase_uid).first()
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Aucun compte local n'est associé à ce jeton.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Ce compte est désactivé.",
        )

    if cabinet_est_suspendu(db, user):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Le cabinet est suspendu. Contactez l'administrateur de la plateforme.",
        )

    verifier_espace_du_jeton(request, payload, user, db)
    return user


def verifier_espace_du_jeton(request: Request, payload: dict, user: Utilisateur, db: Session) -> None:
    """Cloisonnement : le jeton n'est valable que sur l'adresse de son cabinet.

    Un jeton émis par PayOHADA porte l'espace (`dom`) : il doit correspondre à
    l'adresse appelée. Un jeton sans `dom` (émis avant l'activation du
    cloisonnement) est accepté si le compte appartient à
    l'espace de l'adresse.
    """
    from app.services.espaces import compte_autorise_sur, espace_de_la_requete

    espace = espace_de_la_requete(request)
    if espace.type == "local":
        return
    domaine_jeton = payload.get("dom")
    if domaine_jeton is not None:
        valide = espace.type != "inconnu" and domaine_jeton == espace.cle_jeton
    else:
        valide = compte_autorise_sur(user, espace, db)
    if not valide:
        logger.warning(
            "Jeton refusé : compte %s utilisé sur %s (espace du jeton : %s)",
            user.email, request.headers.get("host"), domaine_jeton,
        )
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session non valable sur cette adresse. Connectez-vous sur l'espace de votre cabinet.",
            headers={"WWW-Authenticate": "Bearer"},
        )


def cabinet_est_suspendu(db: Session, user: "Utilisateur") -> bool:
    """Un membre de cabinet est-il bloqué par une suspension de son cabinet ?"""
    if user.is_admin or user.role not in ("cabinet", "gestionnaire_paie"):
        return False
    if getattr(user, "cabinet_suspendu", False):
        return True
    if user.cabinet_owner_id:
        proprietaire = (
            db.query(Utilisateur)
            .filter(Utilisateur.id == user.cabinet_owner_id)
            .first()
        )
        return bool(proprietaire and proprietaire.cabinet_suspendu)
    return False


def verify_password(plain_password: str, hashed_password: str) -> bool:
    if not hashed_password:
        return False
    try:
        parts = hashed_password.split('$')
        if len(parts) != 4 or parts[0] != 'pbkdf2_sha256':
            return False
        iterations = int(parts[1])
        salt = bytes.fromhex(parts[2])
        original_key = bytes.fromhex(parts[3])
        key = hashlib.pbkdf2_hmac('sha256', plain_password.encode('utf-8'), salt, iterations)
        return hmac.compare_digest(key, original_key)
    except Exception:
        return False


def get_password_hash(password: str) -> str:
    salt = os.urandom(16)
    key = hashlib.pbkdf2_hmac('sha256', password.encode('utf-8'), salt, 100000)
    return f"pbkdf2_sha256$100000${salt.hex()}${key.hex()}"


def generate_password(length: int = 16) -> str:
    """Génère un mot de passe aléatoire robuste (remplace les mots de passe partagés)."""
    import secrets
    import string

    alphabet = string.ascii_letters + string.digits + "!@#$%*-_"
    while True:
        pwd = "".join(secrets.choice(alphabet) for _ in range(length))
        if (any(c.islower() for c in pwd) and any(c.isupper() for c in pwd)
                and any(c.isdigit() for c in pwd) and any(c in "!@#$%*-_" for c in pwd)):
            return pwd


def validate_password_strength(password: str, minimum: int = 8) -> None:
    """Lève une HTTPException 400 si le mot de passe est trop faible."""
    if not password or len(password) < minimum:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Le mot de passe doit contenir au moins {minimum} caractères.",
        )
    if password.isdigit() or password.isalpha():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Le mot de passe doit mélanger lettres et chiffres.",
        )


def create_access_token(data: dict, expires_delta: Optional[timedelta] = None) -> str:
    """Jeton d'accès signé (HS256), de courte durée et révocable (`jti`)."""
    maintenant = datetime.now(timezone.utc)
    to_encode = data.copy()
    to_encode.update({
        "iat": maintenant,
        "exp": maintenant + (expires_delta or timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)),
        "jti": uuid.uuid4().hex,
        "typ": "access",
    })
    return jwt.encode(to_encode, _secret(), algorithm=settings.ALGORITHM)
