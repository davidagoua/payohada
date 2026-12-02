import logging

from typing import Optional

from fastapi import APIRouter, Body, Depends, HTTPException, Request, Response, status
from fastapi.responses import JSONResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel
from jwt import InvalidTokenError
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.config import settings
from app.schemas.utilisateur import (
    UtilisateurOut, LoginRequest, ChangePasswordRequest, CabinetSignupRequest,
    MotDePasseOublieRequest, ReinitialisationMotDePasseRequest,
)
from app.services.security import (
    get_current_user, verify_password, get_password_hash, decoder_jeton,
    validate_password_strength, cabinet_est_suspendu,
)
from app.services.rate_limit import (
    compte_rate_limiter, ip_rate_limiter, client_ip,
    reinitialisation_compte_limiter, reinitialisation_ip_limiter, reset_token_limiter,
)
from app.services import password_reset
from app.services.sessions import (
    JetonsSession, SessionInvalide, duree_refresh, fermer_session, fermer_toutes_les_sessions,
    ouvrir_session, renouveler_session,
)
from app.services.email import send_email
from app.services.email_templates import email_reinitialisation_mot_de_passe
from app.models.models import Utilisateur
from app.services.permissions import accueil_cabinet_entreprise, type_cabinet
from app.services.espaces import (
    cle_jeton_du_compte, compte_autorise_sur, espace_de_la_requete, generer_sous_domaine,
    sous_domaine_du_compte, url_espace,
)
from app.database import get_db
import uuid

router = APIRouter(prefix="/auth", tags=["Authentification"])

logger = logging.getLogger(__name__)

INVALID_CREDENTIALS = "Adresse email ou mot de passe incorrect."


def _find_user_by_email(db: Session, email: str) -> Utilisateur | None:
    """Recherche un compte par email, sans tenir compte de la casse.

    Les emails sont stockés tels qu'ils ont été saisis : comparer directement
    ferait échouer la connexion d'un compte enregistré en majuscules.
    """
    return (
        db.query(Utilisateur)
        .filter(func.lower(Utilisateur.email) == email.strip().lower())
        .first()
    )


def _poser_cookie(response: Response, refresh: str) -> None:
    """Cookie httpOnly du jeton de rafraîchissement, limité aux routes d'authentification."""
    response.set_cookie(
        key=settings.REFRESH_COOKIE_NAME,
        value=refresh,
        max_age=duree_refresh(),
        path=settings.REFRESH_COOKIE_PATH,
        httponly=True,
        secure=settings.REFRESH_COOKIE_SECURE,
        samesite="strict",
    )


def _effacer_cookie(response: Response) -> None:
    response.delete_cookie(
        key=settings.REFRESH_COOKIE_NAME,
        path=settings.REFRESH_COOKIE_PATH,
        httponly=True,
        secure=settings.REFRESH_COOKIE_SECURE,
        samesite="strict",
    )


def _reponse_session(response: Response, jetons: JetonsSession, **contenu) -> dict:
    """Pose le cookie et construit la réponse commune aux ouvertures de session."""
    _poser_cookie(response, jetons.refresh_token)
    return {
        "access_token": jetons.access_token,
        "token_type": "bearer",
        "expires_in": jetons.expires_in,
        **contenu,
    }


def _infos_cabinet(db: Session, user: Utilisateur) -> dict:
    """Type de cabinet et, pour une entreprise, sa page d'arrivée."""
    dossier_id, etablissement_id = accueil_cabinet_entreprise(db, user)
    return {
        "type_cabinet": type_cabinet(db, user),
        "accueil_dossier_id": dossier_id,
        "accueil_etablissement_id": etablissement_id,
    }


def _build_user_payload(
    user: Utilisateur, nom_dossier: str | None = None, db: Session | None = None
) -> dict:
    infos_cabinet = _infos_cabinet(db, user) if db is not None else {}
    return {
        **infos_cabinet,
        "id": user.id,
        "email": user.email,
        "nom": user.nom,
        "prenom": user.prenom,
        "is_admin": user.is_admin,
        "role": user.role or "cabinet",
        "dossier_id": user.dossier_id,
        "nom_dossier": nom_dossier,
        "salarie_id": user.salarie_id,
        "supabase_uid": user.supabase_uid,
        "cabinet_nom": user.cabinet_nom,
        "cabinet_telephone": user.cabinet_telephone,
        "cabinet_ville": user.cabinet_ville,
        # Conservé pour la compatibilité du frontend : indique que l'utilisateur
        # doit définir son propre mot de passe.
        "is_default_password": bool(user.must_change_password),
    }


@router.get("/me", response_model=UtilisateurOut)
def read_current_user(
    current_user: Utilisateur = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Récupère le profil de l'utilisateur actuellement connecté."""
    user_out = UtilisateurOut.model_validate(current_user)
    for champ, valeur in _infos_cabinet(db, current_user).items():
        setattr(user_out, champ, valeur)
    if current_user.dossier_id and current_user.dossier_client:
        user_out.nom_dossier = current_user.dossier_client.nom_dossier
    user_out.is_default_password = bool(current_user.must_change_password)
    return user_out


@router.get("/espace")
def espace_courant(http_request: Request, db: Session = Depends(get_db)):
    """Espace désigné par l'adresse (sans authentification), pour la page de connexion.

    `local` : cloisonnement inactif ; `plateforme` : domaine principal ;
    `cabinet` : sous-domaine d'un cabinet, dont le nom est renvoyé. Un
    sous-domaine sans cabinet répond 404.
    """
    espace = espace_de_la_requete(http_request)
    if espace.type == "inconnu":
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Adresse inconnue.")
    if espace.type != "cabinet":
        return {"type": espace.type, "sous_domaine": None, "cabinet_nom": None, "type_cabinet": None}
    cabinet = (
        db.query(Utilisateur)
        .filter(Utilisateur.sous_domaine == espace.sous_domaine, Utilisateur.is_admin.is_(False))
        .first()
    )
    if cabinet is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Cabinet introuvable.")
    return {
        "type": "cabinet",
        "sous_domaine": cabinet.sous_domaine,
        "cabinet_nom": cabinet.cabinet_nom,
        "type_cabinet": cabinet.type_cabinet or "cabinet",
    }


@router.post("/login")
def login(
    request: LoginRequest, http_request: Request, response: Response, db: Session = Depends(get_db),
):
    """Connexion par email et mot de passe (cabinet, client ou salarié)."""
    email = (request.email or "").strip().lower()
    source = client_ip(http_request)
    # Double compteur : par compte ciblé (strict) et par adresse source (large).
    ip_rate_limiter.check(f"login:ip:{source}")
    compte_rate_limiter.check(f"login:email:{email}")

    user = _find_user_by_email(db, email)

    # Le message renvoyé est volontairement unique (pas d'énumération des
    # comptes), mais la cause exacte est journalisée côté serveur pour que
    # l'exploitant puisse diagnostiquer un 401 sans exposer d'information.
    if not user:
        logger.warning("Connexion refusée : aucun compte pour %s", email)
        motif = None
    elif not user.hashed_password:
        logger.warning(
            "Connexion refusée : le compte %s n'a aucun mot de passe défini "
            "(ancien compte créé avec la backdoor « Payohada@123 »). "
            "Définissez-en un : python set_password.py --email %s --password '<secret>'",
            email, user.email,
        )
        motif = None
    elif not verify_password(request.password, user.hashed_password):
        logger.warning("Connexion refusée : mot de passe incorrect pour %s", email)
        motif = None
    else:
        motif = user

    if motif is not None and not compte_autorise_sur(user, espace_de_la_requete(http_request), db):
        # Cloisonnement : même réponse qu'un mot de passe faux, pour ne pas
        # révéler qu'un compte existe dans un autre cabinet.
        logger.warning(
            "Connexion refusée : le compte %s n'appartient pas à l'espace %s",
            email, http_request.headers.get("host"),
        )
        motif = None

    if motif is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=INVALID_CREDENTIALS,
        )

    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Ce compte est désactivé. Contactez votre administrateur.",
        )

    if cabinet_est_suspendu(db, user):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Le cabinet est suspendu. Contactez l'administrateur de la plateforme.",
        )

    compte_rate_limiter.reset(f"login:email:{email}")

    return _reponse_session(response, ouvrir_session(db, user), user=_build_user_payload(user, _nom_dossier(user), db))


def _nom_dossier(user: Utilisateur) -> Optional[str]:
    if user.dossier_id and user.dossier_client:
        return user.dossier_client.nom_dossier
    return None


class RefreshRequest(BaseModel):
    """Corps facultatif de /auth/refresh, pour les clients sans cookie."""
    refresh_token: Optional[str] = None


def _refus_session(detail: str) -> JSONResponse:
    """401 qui efface aussi le cookie de rafraîchissement devenu inutile."""
    reponse = JSONResponse(
        status_code=status.HTTP_401_UNAUTHORIZED,
        content={"detail": detail},
        headers={"WWW-Authenticate": "Bearer"},
    )
    _effacer_cookie(reponse)
    return reponse


@router.post("/refresh")
def rafraichir(
    http_request: Request,
    response: Response,
    corps: Optional[RefreshRequest] = Body(default=None),
    db: Session = Depends(get_db),
):
    """Renouvelle la session à partir du jeton de rafraîchissement (cookie).

    Le jeton présenté est consommé et remplacé : il ne peut servir qu'une fois.
    """
    refresh = http_request.cookies.get(settings.REFRESH_COOKIE_NAME) or (corps.refresh_token if corps else None)
    try:
        user, jetons = renouveler_session(db, refresh)
    except SessionInvalide as exc:
        return _refus_session(str(exc))

    # Mêmes contrôles qu'à la connexion : cloisonnement et suspension.
    if not compte_autorise_sur(user, espace_de_la_requete(http_request), db) or cabinet_est_suspendu(db, user):
        fermer_session(jetons.refresh_token)
        return _refus_session("Session non valable sur cette adresse.")

    return _reponse_session(response, jetons, user=_build_user_payload(user, _nom_dossier(user), db))


@router.post("/logout")
def deconnexion(
    http_request: Request,
    response: Response,
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(HTTPBearer(auto_error=False)),
):
    """Ferme la session : jeton de rafraîchissement et jeton d'accès révoqués."""
    payload = None
    if credentials is not None:
        try:
            payload = decoder_jeton(credentials.credentials)
        except InvalidTokenError:
            payload = None
    fermer_session(http_request.cookies.get(settings.REFRESH_COOKIE_NAME), payload)
    _effacer_cookie(response)
    return {"message": "Déconnecté."}


@router.post("/change-password")
def change_password(
    request: ChangePasswordRequest,
    response: Response,
    current_user: Utilisateur = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Permet à l'utilisateur connecté de modifier son mot de passe."""
    if not current_user.hashed_password or not verify_password(request.old_password, current_user.hashed_password):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="L'ancien mot de passe est incorrect."
        )

    validate_password_strength(request.new_password, minimum=8)

    if verify_password(request.new_password, current_user.hashed_password):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Le nouveau mot de passe doit être différent de l'ancien."
        )

    current_user.hashed_password = get_password_hash(request.new_password)
    current_user.must_change_password = False
    # Un lien de réinitialisation encore valide ne doit pas survivre au
    # changement de mot de passe.
    password_reset.invalider_tous_les_jetons(db, current_user.id)
    db.commit()
    db.refresh(current_user)

    # Les autres appareils sont déconnectés ; celui-ci reçoit une session neuve.
    fermer_toutes_les_sessions(current_user)
    return _reponse_session(
        response, ouvrir_session(db, current_user),
        message="Mot de passe mis à jour avec succès.",
        is_default_password=False,
    )


MESSAGE_MOT_DE_PASSE_OUBLIE = (
    "Si un compte est associé à cette adresse, un email de réinitialisation "
    "vient d'être envoyé. Pensez à vérifier vos courriers indésirables."
)


def _masquer_email(email: str) -> str:
    """`prenom.nom@exemple.ci` -> `pr***@ex***.ci` (aide à la saisie, sans fuite)."""
    if not email or "@" not in email:
        return ""
    local, domaine = email.split("@", 1)
    base_domaine, _, extension = domaine.partition(".")
    debut_local = local[:2]
    debut_domaine = base_domaine[:2]
    return f"{debut_local}{'*' * max(0, len(local) - 2)}@{debut_domaine}{'*' * max(0, len(base_domaine) - 2)}.{extension}"


@router.post("/forgot-password")
def forgot_password(
    request: MotDePasseOublieRequest,
    http_request: Request,
    db: Session = Depends(get_db),
):
    """Demande l'envoi d'un lien de réinitialisation de mot de passe.

    La réponse est **toujours identique**, que le compte existe ou non : elle ne
    permet donc pas de découvrir les adresses enregistrées.
    """
    email = (request.email or "").strip().lower()
    source = client_ip(http_request)
    reinitialisation_ip_limiter.check(f"forgot:ip:{source}")
    reinitialisation_compte_limiter.check(f"forgot:email:{email}")

    utilisateur = _find_user_by_email(db, email)

    # Ménage opportuniste : les jetons périmés n'ont aucune valeur d'archive.
    password_reset.purger_jetons_obsoletes(db)
    db.commit()

    if utilisateur and not compte_autorise_sur(utilisateur, espace_de_la_requete(http_request), db):
        # Cloisonnement : un compte d'un autre cabinet est traité comme inconnu.
        logger.info(
            "Demande de réinitialisation hors de l'espace du compte %s (%s) : ignorée.",
            utilisateur.email, http_request.headers.get("host"),
        )
        utilisateur = None

    if utilisateur and utilisateur.is_active:
        jeton = password_reset.creer_jeton(db, utilisateur, adresse_ip=source)
        lien = password_reset.construire_lien_reinitialisation(
            jeton, url_espace(sous_domaine_du_compte(utilisateur, db))
        )
        sujet, contenu = email_reinitialisation_mot_de_passe(
            utilisateur.prenom,
            utilisateur.nom,
            lien,
            settings.PASSWORD_RESET_EXPIRE_MINUTES,
        )
        envoye, message = send_email(utilisateur.email, sujet, contenu)
        if not envoye:
            # L'échec est journalisé côté serveur mais n'est PAS révélé au client :
            # le distinguer trahirait l'existence du compte.
            logger.error(
                "Échec de l'envoi du lien de réinitialisation à %s : %s",
                utilisateur.email, message,
            )
    elif utilisateur:
        logger.info(
            "Demande de réinitialisation pour un compte désactivé (%s) : aucun email envoyé.",
            utilisateur.email,
        )
    else:
        logger.info("Demande de réinitialisation pour une adresse inconnue : %s", email)

    return {"message": MESSAGE_MOT_DE_PASSE_OUBLIE}


@router.get("/reset-password/valider")
def valider_jeton_reinitialisation(
    token: str,
    http_request: Request,
    db: Session = Depends(get_db),
):
    """Vérifie un jeton AVANT d'afficher le formulaire.

    Évite à l'utilisateur de saisir deux fois un mot de passe pour découvrir
    ensuite que son lien était expiré.
    """
    reset_token_limiter.check(f"reset-validate:ip:{client_ip(http_request)}")

    enregistrement = password_reset.obtenir_jeton_valide(db, token)
    if not enregistrement:
        return {"valide": False, "email_masque": None}

    utilisateur = db.query(Utilisateur).filter(
        Utilisateur.id == enregistrement.utilisateur_id
    ).first()

    return {
        "valide": True,
        "email_masque": _masquer_email(utilisateur.email) if utilisateur else None,
    }


@router.post("/reset-password")
def reset_password(
    request: ReinitialisationMotDePasseRequest,
    http_request: Request,
    db: Session = Depends(get_db),
):
    """Définit un nouveau mot de passe à partir d'un lien de réinitialisation."""
    reset_token_limiter.check(f"reset:ip:{client_ip(http_request)}")

    enregistrement = password_reset.obtenir_jeton_valide(db, request.token)
    if not enregistrement:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                "Ce lien de réinitialisation est invalide, déjà utilisé ou expiré. "
                "Demandez-en un nouveau."
            ),
        )

    utilisateur = db.query(Utilisateur).filter(
        Utilisateur.id == enregistrement.utilisateur_id
    ).first()
    if not utilisateur:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Ce lien de réinitialisation n'est plus valable.",
        )

    if not utilisateur.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Ce compte est désactivé. Contactez votre administrateur.",
        )

    validate_password_strength(request.new_password, minimum=8)

    if utilisateur.hashed_password and verify_password(request.new_password, utilisateur.hashed_password):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Le nouveau mot de passe doit être différent de l'ancien.",
        )

    utilisateur.hashed_password = get_password_hash(request.new_password)
    # L'utilisateur a choisi lui-même son mot de passe : plus rien à changer.
    utilisateur.must_change_password = False
    # Usage unique : ce jeton est consommé, tous les autres sont invalidés.
    password_reset.consommer_jeton(db, enregistrement)
    password_reset.invalider_tous_les_jetons(db, utilisateur.id)
    db.commit()
    # Un mot de passe réinitialisé ferme toutes les sessions ouvertes.
    fermer_toutes_les_sessions(utilisateur)

    logger.info("Mot de passe réinitialisé pour %s", utilisateur.email)

    return {
        "message": "Votre mot de passe a été réinitialisé. Vous pouvez maintenant vous connecter.",
    }


@router.post("/signup-cabinet", status_code=status.HTTP_201_CREATED)
def signup_cabinet(
    request: CabinetSignupRequest,
    http_request: Request,
    response: Response,
    db: Session = Depends(get_db)
):
    """Inscription d'un nouveau cabinet de paie.

    Crée un compte `cabinet` et retourne un JWT pour une connexion immédiate.
    """
    ip_rate_limiter.check(f"signup:ip:{client_ip(http_request)}")

    email = (request.email or "").strip().lower()
    existing = _find_user_by_email(db, email)
    if existing:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Cette adresse email est déjà associée à un compte."
        )

    validate_password_strength(request.password, minimum=8)

    new_user = Utilisateur(
        email=email,
        nom=request.nom,
        prenom=request.prenom,
        hashed_password=get_password_hash(request.password),
        supabase_uid=f"local-cabinet-{uuid.uuid4()}",
        is_active=True,
        is_admin=False,
        must_change_password=False,
        role="cabinet",
        cabinet_nom=request.cabinet_nom,
        cabinet_telephone=request.cabinet_telephone,
        cabinet_ville=request.cabinet_ville,
    )
    db.add(new_user)
    db.flush()
    # Le cabinet reçoit son sous-domaine : il se connectera désormais à cette adresse.
    new_user.sous_domaine = generer_sous_domaine(db, request.cabinet_nom or email.split("@")[0])
    db.commit()
    db.refresh(new_user)

    return _reponse_session(
        response, ouvrir_session(db, new_user),
        #: Adresse de l'espace du cabinet : le frontend y redirige si besoin.
        url_espace=url_espace(new_user.sous_domaine),
        user=_build_user_payload(new_user, db=db),
    )
