"""Schéma de référence : l'ancien `schema.sql`, tel que déployé en production.

* Base vide : le fichier est exécuté en entier (tables, index, référentiels).
* Base existante, créée avant Alembic (`utilisateurs` présente, pas de table
  `alembic_version`) : seule la section « MIGRATION INCREMENTALE » est
  rejouée. Elle est idempotente (`IF NOT EXISTS`) et rattrape une base qui
  n'aurait pas reçu toutes les évolutions, exactement comme le faisait
  `apply_migrations.py` au démarrage de l'API.

Ce fichier SQL est figé : toute évolution du schéma se fait désormais par une
nouvelle révision Alembic.

Revision ID: 0001_reference
Revises:
"""
from pathlib import Path

from alembic import op
from sqlalchemy import inspect

revision = "0001_reference"
down_revision = None
branch_labels = None
depends_on = None

SQL = Path(__file__).resolve().parent / "sql" / "0001_reference.sql"


def section_incrementale(contenu: str) -> str:
    marqueur = contenu.index("-- MIGRATION INCREMENTALE")
    return contenu[contenu.rindex("-- ===", 0, marqueur):]


def _executer(sql: str) -> None:
    # Curseur DB-API brut : le fichier contient des « % » et des « : » que
    # SQLAlchemy prendrait pour des paramètres.
    curseur = op.get_bind().connection.dbapi_connection.cursor()
    try:
        curseur.execute(sql)
    finally:
        curseur.close()


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        raise RuntimeError("Les migrations visent PostgreSQL uniquement.")
    contenu = SQL.read_text(encoding="utf-8")
    if inspect(bind).has_table("utilisateurs"):
        _executer(section_incrementale(contenu))
    else:
        _executer(contenu)


def downgrade() -> None:
    raise RuntimeError("Le schéma de référence ne se défait pas : restaurez une sauvegarde.")
