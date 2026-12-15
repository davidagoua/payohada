"""Retrait de la couche plateforme : comptes `is_admin` et sous-domaines.

L'administration du SaaS (cabinets, référentiels, usage) relève de la Console ;
chaque cabinet a sa propre instance et sa propre adresse. Cette migration :

1. **supprime les comptes administrateurs plateforme** (`is_admin`). Ils ne
   portent aucune donnée de paie. Par sécurité, la migration s'arrête sans
   rien modifier si l'un d'eux possède des sociétés, a des membres rattachés
   ou est lié à une société ou à un salarié : la suppression d'un compte
   entraîne en cascade celle de ses sociétés. Les références d'historique
   (journal d'audit, décisions sur les demandes, périodes transmises, imports)
   sont mises à vide, comme le prévoient les clés étrangères ;
2. supprime les colonnes `utilisateurs.is_admin` et `utilisateurs.sous_domaine`.

Le retour arrière recrée les colonnes (vides) mais pas les comptes supprimés.

Revision ID: 0006_sans_plateforme
Revises: 0005_montants_exacts
Create Date: 2026-12-15
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0006_sans_plateforme"
down_revision: Union[str, None] = "0005_montants_exacts"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

#: Références d'historique vers un compte, mises à vide à sa suppression.
REFERENCES_A_VIDER = [
    ("journal_audit", "utilisateur_id"),
    ("periodes_paie", "transmis_par_id"),
    ("demandes_conges", "decide_par_id"),
    ("demandes_acomptes", "decide_par_id"),
    ("imports", "utilisateur_id"),
]
#: Données propres au compte, supprimées avec lui.
DONNEES_DU_COMPTE = [
    ("password_reset_tokens", "utilisateur_id"),
    ("acces_dossiers", "utilisateur_id"),
    ("taches", "utilisateur_id"),
]


def _admins(bind) -> list[int]:
    return [r[0] for r in bind.execute(sa.text("select id from utilisateurs where is_admin is true"))]


def bloquants(bind, ids: list[int]) -> list[str]:
    """Raisons d'arrêter : un administrateur plateforme porte des données de cabinet."""
    if not ids:
        return []
    params = {"ids": ids}
    texte = sa.text
    ensemble = sa.bindparam("ids", expanding=True)
    raisons = []
    for requete, message in (
        ("select utilisateur_id, count(*) from dossiers where utilisateur_id in :ids group by utilisateur_id",
         "compte {} : {} société(s) lui appartiennent"),
        ("select cabinet_owner_id, count(*) from utilisateurs where cabinet_owner_id in :ids group by cabinet_owner_id",
         "compte {} : {} membre(s) de cabinet lui sont rattachés"),
    ):
        for compte, nombre in bind.execute(texte(requete).bindparams(ensemble), params):
            raisons.append(message.format(compte, nombre))
    lies = texte(
        "select id from utilisateurs where id in :ids and (dossier_id is not null or salarie_id is not null)"
    ).bindparams(ensemble)
    for (compte,) in bind.execute(lies, params):
        raisons.append(f"compte {compte} : rattaché à une société ou à un salarié")
    return raisons


def _tables(bind) -> set[str]:
    return set(sa.inspect(bind).get_table_names())


def upgrade() -> None:
    bind = op.get_bind()
    ids = _admins(bind)
    raisons = bloquants(bind, ids)
    if raisons:
        raise RuntimeError(
            "Comptes administrateurs plateforme liés à des données de cabinet : "
            "migration arrêtée, rien n'a été modifié.\n  - " + "\n  - ".join(raisons)
            + "\nRetirez-leur ces données (ou ôtez-leur is_admin s'ils doivent rester "
            "des comptes de cabinet), puis relancez."
        )
    if ids:
        tables = _tables(bind)
        ensemble = sa.bindparam("ids", expanding=True)
        for table, colonne in REFERENCES_A_VIDER:
            if table in tables:
                bind.execute(
                    sa.text(f"update {table} set {colonne} = null where {colonne} in :ids").bindparams(ensemble),
                    {"ids": ids},
                )
        for table, colonne in DONNEES_DU_COMPTE:
            if table in tables:
                bind.execute(
                    sa.text(f"delete from {table} where {colonne} in :ids").bindparams(ensemble),
                    {"ids": ids},
                )
        bind.execute(sa.text("delete from utilisateurs where id in :ids").bindparams(ensemble), {"ids": ids})
        print(f"[0006] {len(ids)} compte(s) administrateur plateforme supprimé(s) : {ids}")

    index = {i["name"] for i in sa.inspect(bind).get_indexes("utilisateurs")}
    for nom in ("ix_utilisateurs_sous_domaine", "ux_utilisateurs_sous_domaine"):
        if nom in index:
            op.drop_index(nom, table_name="utilisateurs")
    with op.batch_alter_table("utilisateurs") as table:
        table.drop_column("sous_domaine")
        table.drop_column("is_admin")


def downgrade() -> None:
    with op.batch_alter_table("utilisateurs") as table:
        table.add_column(sa.Column("is_admin", sa.Boolean(), nullable=True, server_default=sa.false()))
        table.add_column(sa.Column("sous_domaine", sa.String(63), nullable=True))
    op.create_index("ix_utilisateurs_sous_domaine", "utilisateurs", ["sous_domaine"], unique=True)
