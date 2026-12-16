"""Régime ITS et CNPS des primes.

Réglé par rubrique dans le plan de paie ; vide = prime soumise en totalité. Les
rubriques de référence sont complétées par `python -m app.initialisation`.

`IF NOT EXISTS` : une base ayant suivi `main` a déjà reçu ces colonnes par
l'ancien `schema.sql` (section 21).

Aligne aussi le commentaire de `utilisateurs.cabinet_suspendu`, qui citait la
couche plateforme retirée par 0006.

Revision ID: 0007_regimes_primes
Revises: 0006_sans_plateforme
Create Date: 2026-12-16
"""
from alembic import op

revision = "0007_regimes_primes"
down_revision = "0006_sans_plateforme"
branch_labels = None
depends_on = None

COLONNES = (
    ("plan_paie", "regime_its", "VARCHAR(20)"),
    ("plan_paie", "regime_cnps", "VARCHAR(20)"),
    ("plan_paie", "franchise_cnps_heures", "DOUBLE PRECISION"),
    ("plan_paie", "franchise_cnps_par_unite", "BOOLEAN DEFAULT FALSE"),
    ("primes", "frais_justifies", "BOOLEAN DEFAULT FALSE"),
    ("primes", "nombre", "DOUBLE PRECISION"),
)

COMMENTAIRE = "COMMENT ON COLUMN utilisateurs.cabinet_suspendu IS 'Cabinet suspendu{} : connexion et API bloquées pour tous ses membres'"


def upgrade() -> None:
    for table, colonne, type_sql in COLONNES:
        op.execute(f"ALTER TABLE {table} ADD COLUMN IF NOT EXISTS {colonne} {type_sql}")
    op.execute(COMMENTAIRE.format(""))


def downgrade() -> None:
    for table, colonne, _ in COLONNES:
        op.execute(f"ALTER TABLE {table} DROP COLUMN IF EXISTS {colonne}")
    op.execute(COMMENTAIRE.format(" par la plateforme"))
