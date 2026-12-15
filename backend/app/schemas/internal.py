"""Schémas des routes internes appelées par la Console (`/api/v1/internal`)."""
from datetime import datetime
from typing import Literal, Optional

from pydantic import BaseModel, Field


class ProprietaireCreate(BaseModel):
    """Payload de création du propriétaire, tel que l'envoie la Console."""
    email: str = Field(min_length=3, max_length=150)
    prenom: str = Field(min_length=1, max_length=100)
    nom: str = Field(min_length=1, max_length=100)
    #: Choisi par la Console, remis une fois au client ; à changer à la
    #: première connexion.
    mot_de_passe_initial: str = Field(min_length=8, max_length=128)
    cabinet_nom: str = Field(min_length=1, max_length=200)
    cabinet_telephone: Optional[str] = Field(default=None, max_length=30)
    cabinet_ville: Optional[str] = Field(default=None, max_length=100)
    type_cabinet: Literal["cabinet", "entreprise"] = "cabinet"
    # `sous_domaine`, envoyé par les anciennes Consoles, est ignoré : l'adresse
    # de l'instance est celle du cabinet (FRONTEND_BASE_URL).


class AdministrateurCreate(BaseModel):
    email: str = Field(min_length=3, max_length=150)
    prenom: str = Field(min_length=1, max_length=100)
    nom: str = Field(min_length=1, max_length=100)
    mot_de_passe_initial: str = Field(min_length=8, max_length=128)
    #: Cabinet visé, si la base en héberge plusieurs (bases reprises de
    #: l'ancienne plateforme). Inutile avec une base par cabinet.
    proprietaire_email: Optional[str] = Field(default=None, max_length=150)


class CompteInterneOut(BaseModel):
    id: int
    email: str
    proprietaire_id: int
    cabinet_nom: Optional[str] = None
    type_cabinet: str
    must_change_password: bool


class UsageInstance(BaseModel):
    """Compteurs agrégés de l'instance : aucun nom ni montant de paie."""
    mois: int
    annee: int
    utilisateurs: int
    utilisateurs_par_role: dict[str, int]
    societes: int
    etablissements: int
    salaries_actifs: int
    bulletins_mois: int
    bulletins_valides_mois: int
    derniere_activite: Optional[datetime] = None
    genere_le: datetime


class EntreeJournalOut(BaseModel):
    id: int
    cree_le: datetime
    utilisateur_id: Optional[int] = None
    acteur: str
    action: str
    objet_type: str
    objet_id: Optional[str] = None
    dossier_id: Optional[int] = None
    avant: Optional[dict] = None
    apres: Optional[dict] = None
    adresse_ip: Optional[str] = None

    model_config = {"from_attributes": True}
