"""Endpoints internes appelés par la Console de provisioning.

Ils créent les comptes d'une instance provisionnée (un cabinet par base).
Protection : en-tête `X-Service-Key` égal à `INTERNAL_SERVICE_KEY`, comparé en
temps constant. Clé vide = endpoints désactivés (404), comme s'ils n'existaient
pas.

Idempotence : un email déjà présent renvoie 409, que la Console interprète
comme « déjà fait » lors d'une reprise.
"""
from __future__ import annotations

import hmac
import uuid
from typing import Literal, Optional

from fastapi import APIRouter, Depends, Header, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.models.models import Utilisateur
from app.services.email import send_email
from app.services.email_templates import email_acces_cree, lien_connexion
from app.services.permissions import TYPE_CABINET, TYPE_CABINET_ENTREPRISE, creer_societe_entreprise
from app.services.security import get_password_hash, validate_password_strength

router = APIRouter(prefix="/internal", tags=["Interne (Console)"], include_in_schema=False)


def verifier_cle(x_service_key: Optional[str] = Header(default=None)) -> None:
    attendue = settings.INTERNAL_SERVICE_KEY
    if not attendue:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not Found")
    if not x_service_key or not hmac.compare_digest(x_service_key.encode(), attendue.encode()):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Clé de service invalide.")


class CompteInterne(BaseModel):
    email: str = Field(min_length=3, max_length=255)
    prenom: str = Field(min_length=1, max_length=100)
    nom: str = Field(min_length=1, max_length=100)
    mot_de_passe_initial: str = Field(min_length=12, max_length=128)
    cabinet_nom: str = Field(min_length=1, max_length=200)
    cabinet_telephone: Optional[str] = Field(default=None, max_length=30)
    cabinet_ville: Optional[str] = Field(default=None, max_length=100)
    type_cabinet: Literal["cabinet", "entreprise"] = TYPE_CABINET


def _proprietaire(db: Session) -> Optional[Utilisateur]:
    return (
        db.query(Utilisateur)
        .filter(Utilisateur.role == "cabinet", Utilisateur.cabinet_owner_id.is_(None), Utilisateur.is_admin.is_(False))
        .order_by(Utilisateur.id)
        .first()
    )


def _creer(db: Session, donnees: CompteInterne, proprietaire: Optional[Utilisateur]) -> dict:
    email = donnees.email.strip().lower()
    if db.query(Utilisateur.id).filter(func.lower(Utilisateur.email) == email).first():
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Compte déjà existant.")
    validate_password_strength(donnees.mot_de_passe_initial, minimum=12)
    type_cabinet = proprietaire.type_cabinet if proprietaire else donnees.type_cabinet
    compte = Utilisateur(
        email=email,
        prenom=donnees.prenom.strip(),
        nom=donnees.nom.strip(),
        hashed_password=get_password_hash(donnees.mot_de_passe_initial),
        supabase_uid=f"local-cabinet-{uuid.uuid4()}",
        is_active=True,
        is_admin=False,
        must_change_password=True,
        role="cabinet",
        cabinet_owner_id=proprietaire.id if proprietaire else None,
        cabinet_nom=donnees.cabinet_nom.strip(),
        cabinet_telephone=donnees.cabinet_telephone,
        cabinet_ville=donnees.cabinet_ville,
        cabinet_suspendu=False,
    )
    if proprietaire is None:
        compte.type_cabinet = type_cabinet
    db.add(compte)
    db.flush()
    entreprise = type_cabinet == TYPE_CABINET_ENTREPRISE
    if proprietaire is None and entreprise:
        creer_societe_entreprise(db, compte)
    db.commit()

    sujet, contenu = email_acces_cree(
        compte.prenom, compte.nom, compte.email, donnees.mot_de_passe_initial, None, lien_connexion(),
        changement_requis=True,
        espace_libelle="Espace Entreprise" if entreprise else "Espace Cabinet",
        espace_usage="gérer la paie de votre entreprise" if entreprise else "administrer la paie des sociétés du cabinet",
    )
    envoye, motif = send_email(compte.email, sujet, contenu)
    return {"id": compte.id, "email": compte.email, "email_envoye": envoye, "email_message": None if envoye else motif}


@router.post("/proprietaire", status_code=status.HTTP_201_CREATED, dependencies=[Depends(verifier_cle)])
def creer_proprietaire(donnees: CompteInterne, db: Session = Depends(get_db)):
    """Crée le propriétaire de l'instance. Un seul par instance."""
    existant = _proprietaire(db)
    if existant is not None:
        if existant.email.lower() == donnees.email.strip().lower():
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Compte déjà existant.")
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Cette instance a déjà un propriétaire.")
    return _creer(db, donnees, None)


@router.post("/administrateurs", status_code=status.HTTP_201_CREATED, dependencies=[Depends(verifier_cle)])
def creer_administrateur(donnees: CompteInterne, db: Session = Depends(get_db)):
    """Ajoute un co-administrateur rattaché au propriétaire de l'instance."""
    proprietaire = _proprietaire(db)
    if proprietaire is None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Aucun propriétaire : créez-le d'abord.")
    return _creer(db, donnees, proprietaire)
