"""Routes internes appelées par la Console (`/api/v1/internal`).

Authentification par clé partagée : en-tête `X-Service-Key`, comparé en temps
constant à `INTERNAL_SERVICE_KEY`. Sans clé configurée, les routes répondent
404 (instance hors Console, développement). Elles n'utilisent ni session ni
cookie et n'apparaissent pas dans la documentation OpenAPI.

* `POST /internal/proprietaire` : crée le propriétaire du cabinet. Idempotent
  pour la Console : **409** si ce compte existe déjà (reprise d'un job).
* `POST /internal/administrateurs` : ajoute un co-administrateur ; 409 si le
  compte existe déjà dans ce cabinet.
* `GET /internal/usage` : compteurs agrégés pour la facturation.
* `GET /internal/journal` : journal d'audit.

Le mot de passe initial est choisi par la Console : aucun e-mail d'accès n'est
envoyé et il doit être changé à la première connexion.
"""
from __future__ import annotations

import hmac
from datetime import date, datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Response, status
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.models.models import BulletinPaie, Dossier, Etablissement, JournalAudit, Salarie, Utilisateur
from app.routers.platform import ROLE_CABINET, _creer_admin, _sous_domaine_valide
from app.schemas.internal import (
    AdministrateurCreate,
    CompteInterneOut,
    EntreeJournalOut,
    ProprietaireCreate,
    UsageInstance,
)
from app.schemas.platform import CabinetAdminCreate
from app.services.audit import ACTEUR_CONSOLE, journaliser
from app.services.espaces import generer_sous_domaine
from app.services.permissions import TYPE_CABINET, TYPE_CABINET_ENTREPRISE, creer_societe_entreprise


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


router = APIRouter(
    prefix="/internal",
    tags=["Interne (Console)"],
    include_in_schema=False,
    dependencies=[Depends(verifier_cle_service)],
)


def _par_email(db: Session, email: str) -> Optional[Utilisateur]:
    return db.query(Utilisateur).filter(func.lower(Utilisateur.email) == email.strip().lower()).first()


def _proprietaires(db: Session) -> list[Utilisateur]:
    return (
        db.query(Utilisateur)
        .filter(
            Utilisateur.role == ROLE_CABINET,
            Utilisateur.cabinet_owner_id.is_(None),
            Utilisateur.is_admin.is_(False),
        )
        .order_by(Utilisateur.id)
        .all()
    )


def _sortie(compte: Utilisateur, proprietaire: Utilisateur) -> CompteInterneOut:
    return CompteInterneOut(
        id=compte.id,
        email=compte.email,
        proprietaire_id=proprietaire.id,
        cabinet_nom=proprietaire.cabinet_nom,
        type_cabinet=proprietaire.type_cabinet or TYPE_CABINET,
        must_change_password=bool(compte.must_change_password),
    )


def _conflit(message: str) -> HTTPException:
    return HTTPException(status_code=status.HTTP_409_CONFLICT, detail=message)


@router.post("/proprietaire", response_model=CompteInterneOut, status_code=status.HTTP_201_CREATED)
def creer_proprietaire(payload: ProprietaireCreate, db: Session = Depends(get_db)):
    """Crée le propriétaire du cabinet de cette instance.

    409 si ce même compte est déjà le propriétaire (reprise) ; 400 si l'adresse
    appartient à un autre compte ou si un autre propriétaire existe déjà : ces
    cas ne doivent pas passer pour un succès.
    """
    existant = _par_email(db, payload.email)
    if existant is not None:
        if existant.role == ROLE_CABINET and existant.cabinet_owner_id is None and not existant.is_admin:
            raise _conflit("Ce propriétaire existe déjà.")
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Cette adresse email est déjà utilisée par un autre compte.")
    if _proprietaires(db):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Un autre propriétaire existe déjà dans cette instance.",
        )

    nom_cabinet = payload.cabinet_nom.strip()
    sous_domaine = (
        _sous_domaine_valide(db, payload.sous_domaine) if payload.sous_domaine
        else generer_sous_domaine(db, nom_cabinet)
    )
    proprietaire, _, _, _ = _creer_admin(
        db,
        CabinetAdminCreate(
            prenom=payload.prenom, nom=payload.nom, email=payload.email,
            password=payload.mot_de_passe_initial,
        ),
        cabinet_owner_id=None,
        cabinet_nom=nom_cabinet,
        cabinet_telephone=payload.cabinet_telephone,
        cabinet_ville=payload.cabinet_ville,
        type_cabinet=payload.type_cabinet,
        sous_domaine=sous_domaine,
        mot_de_passe_provisoire=True,
        envoyer_email=False,
    )
    if payload.type_cabinet == TYPE_CABINET_ENTREPRISE:
        creer_societe_entreprise(db, proprietaire)
    journaliser(
        db, "compte.proprietaire.creer", objet_type="utilisateur", objet_id=proprietaire.id,
        acteur_libelle=ACTEUR_CONSOLE,
        apres={"email": proprietaire.email, "cabinet_nom": nom_cabinet, "type_cabinet": payload.type_cabinet},
    )
    db.commit()
    db.refresh(proprietaire)
    return _sortie(proprietaire, proprietaire)


@router.post("/administrateurs", response_model=CompteInterneOut, status_code=status.HTTP_201_CREATED)
def creer_administrateur(payload: AdministrateurCreate, db: Session = Depends(get_db)):
    """Ajoute un co-administrateur au cabinet de l'instance.

    409 si ce compte est déjà administrateur de ce cabinet (reprise).
    """
    proprietaires = _proprietaires(db)
    if payload.proprietaire_email:
        proprietaires = [p for p in proprietaires if p.email.lower() == payload.proprietaire_email.strip().lower()]
    if not proprietaires:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Aucun propriétaire : créez-le d'abord.")
    if len(proprietaires) > 1:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Plusieurs cabinets dans cette base : précisez proprietaire_email.",
        )
    proprietaire = proprietaires[0]

    existant = _par_email(db, payload.email)
    if existant is not None:
        if existant.role == ROLE_CABINET and proprietaire.id in (existant.id, existant.cabinet_owner_id):
            raise _conflit("Cet administrateur existe déjà.")
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Cette adresse email est déjà utilisée par un autre compte.")

    compte, _, _, _ = _creer_admin(
        db,
        CabinetAdminCreate(
            prenom=payload.prenom, nom=payload.nom, email=payload.email,
            password=payload.mot_de_passe_initial,
        ),
        cabinet_owner_id=proprietaire.id,
        cabinet_nom=proprietaire.cabinet_nom,
        cabinet_telephone=proprietaire.cabinet_telephone,
        cabinet_ville=proprietaire.cabinet_ville,
        type_cabinet=proprietaire.type_cabinet or TYPE_CABINET,
        sous_domaine=proprietaire.sous_domaine,
        mot_de_passe_provisoire=True,
        envoyer_email=False,
    )
    compte.cabinet_suspendu = bool(proprietaire.cabinet_suspendu)
    journaliser(
        db, "compte.administrateur.creer", objet_type="utilisateur", objet_id=compte.id,
        acteur_libelle=ACTEUR_CONSOLE,
        apres={"email": compte.email, "proprietaire_id": proprietaire.id},
    )
    db.commit()
    db.refresh(compte)
    return _sortie(compte, proprietaire)


@router.get("/usage", response_model=UsageInstance)
def usage(
    mois: Optional[int] = Query(default=None, ge=1, le=12),
    annee: Optional[int] = Query(default=None, ge=2000, le=2100),
    db: Session = Depends(get_db),
):
    """Compteurs agrégés de l'instance (facturation). Par défaut, le mois en cours."""
    aujourd_hui = date.today()
    mois = mois or aujourd_hui.month
    annee = annee or aujourd_hui.year

    par_role = dict(
        db.query(Utilisateur.role, func.count(Utilisateur.id))
        .filter(Utilisateur.is_admin.is_(False), Utilisateur.is_active.isnot(False))
        .group_by(Utilisateur.role)
        .all()
    )
    du_mois = db.query(BulletinPaie).filter(BulletinPaie.mois == mois, BulletinPaie.annee == annee)
    return UsageInstance(
        mois=mois,
        annee=annee,
        utilisateurs=sum(par_role.values()),
        utilisateurs_par_role={(r or "inconnu"): n for r, n in par_role.items()},
        societes=db.query(func.count(Dossier.id)).scalar() or 0,
        etablissements=db.query(func.count(Etablissement.id)).scalar() or 0,
        salaries_actifs=db.query(func.count(Salarie.id)).filter(Salarie.is_active.isnot(False)).scalar() or 0,
        bulletins_mois=du_mois.count(),
        bulletins_valides_mois=du_mois.filter(BulletinPaie.statut == "valide").count(),
        derniere_activite=db.query(func.max(BulletinPaie.updated_at)).scalar(),
        genere_le=datetime.now(timezone.utc),
    )


@router.get("/journal", response_model=list[EntreeJournalOut])
def journal(
    action: Optional[str] = None,
    objet_type: Optional[str] = None,
    objet_id: Optional[str] = None,
    dossier_id: Optional[int] = None,
    avant_id: Optional[int] = Query(default=None, description="Pagination : entrées d'id inférieur."),
    limite: int = Query(default=100, ge=1, le=500),
    db: Session = Depends(get_db),
):
    """Journal d'audit, du plus récent au plus ancien."""
    q = db.query(JournalAudit)
    if action:
        q = q.filter(JournalAudit.action == action)
    if objet_type:
        q = q.filter(JournalAudit.objet_type == objet_type)
    if objet_id:
        q = q.filter(JournalAudit.objet_id == objet_id)
    if dossier_id is not None:
        q = q.filter(JournalAudit.dossier_id == dossier_id)
    if avant_id is not None:
        q = q.filter(JournalAudit.id < avant_id)
    return q.order_by(JournalAudit.id.desc()).limit(limite).all()


@router.get("/metriques")
def metriques() -> Response:
    """Métriques Prometheus de l'instance (format texte d'exposition)."""
    from app.observabilite import exposition

    contenu, type_ = exposition()
    return Response(content=contenu, media_type=type_)
