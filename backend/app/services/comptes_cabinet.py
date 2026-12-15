"""Comptes administrateurs du cabinet créés par la Console.

Un cabinet est représenté par son propriétaire (`role = cabinet`,
`cabinet_owner_id IS NULL`) ; ses co-administrateurs pointent vers lui. Le mot
de passe initial est choisi par la Console : aucun e-mail n'est envoyé et il
doit être changé à la première connexion.
"""
from __future__ import annotations

import uuid

from fastapi import HTTPException, status
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.models.models import Utilisateur
from app.services.permissions import TYPE_CABINET
from app.services.security import get_password_hash, validate_password_strength

ROLE_CABINET = "cabinet"


def creer_compte_cabinet(
    db: Session,
    *,
    email: str,
    prenom: str,
    nom: str,
    mot_de_passe_initial: str,
    cabinet_owner_id: int | None,
    cabinet_nom: str | None,
    cabinet_telephone: str | None = None,
    cabinet_ville: str | None = None,
    type_cabinet: str = TYPE_CABINET,
) -> Utilisateur:
    """Crée le propriétaire (`cabinet_owner_id=None`) ou un co-administrateur."""
    email = email.strip().lower()
    if db.query(Utilisateur.id).filter(func.lower(Utilisateur.email) == email).first():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"L'adresse {email} est déjà utilisée par un compte.",
        )
    validate_password_strength(mot_de_passe_initial, minimum=8)
    compte = Utilisateur(
        email=email,
        nom=nom.strip(),
        prenom=prenom.strip(),
        hashed_password=get_password_hash(mot_de_passe_initial),
        supabase_uid=f"local-cabinet-{uuid.uuid4()}",
        is_active=True,
        must_change_password=True,
        role=ROLE_CABINET,
        cabinet_owner_id=cabinet_owner_id,
        cabinet_nom=cabinet_nom,
        cabinet_telephone=cabinet_telephone,
        cabinet_ville=cabinet_ville,
        cabinet_suspendu=False,
    )
    # Le type n'est porté que par le propriétaire ; les membres en héritent.
    if cabinet_owner_id is None:
        compte.type_cabinet = type_cabinet
    db.add(compte)
    db.flush()
    return compte
