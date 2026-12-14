"""Environnement Alembic : migrations PostgreSQL de PayOHADA.

* La base visée est `DATABASE_URL` (configuration de l'application).
* Un verrou consultatif PostgreSQL sérialise les migrations : plusieurs
  instances de l'API qui démarrent ensemble ne migrent qu'une fois.
* `compare_type=True` : `alembic check` signale aussi les écarts de type.
"""
import sys
from logging.config import fileConfig
from pathlib import Path

from alembic import context
from sqlalchemy import create_engine, pool, text

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.config import settings  # noqa: E402
from app.database import Base  # noqa: E402
from app.models import models  # noqa: E402,F401 - enregistre les tables

config = context.config
if config.config_file_name is not None and config.attributes.get("journaux", True):
    fileConfig(config.config_file_name, disable_existing_loggers=False)

target_metadata = Base.metadata

#: Identifiant arbitraire du verrou consultatif des migrations.
VERROU_MIGRATIONS = 7_204_211


def url() -> str:
    valeur = config.attributes.get("url") or settings.DATABASE_URL
    if valeur.startswith("postgres://"):
        valeur = valeur.replace("postgres://", "postgresql://", 1)
    if not valeur.startswith("postgresql"):
        raise SystemExit(
            "Alembic ne gère que PostgreSQL. En développement SQLite, les tables "
            "sont créées depuis les modèles au démarrage de l'API."
        )
    return valeur


def run_migrations_offline() -> None:
    context.configure(url=url(), target_metadata=target_metadata, literal_binds=True, compare_type=True)
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    moteur = create_engine(url(), poolclass=pool.NullPool)
    with moteur.connect() as connexion:
        connexion.execute(text("select pg_advisory_lock(:v)"), {"v": VERROU_MIGRATIONS})
        connexion.commit()
        try:
            context.configure(connection=connexion, target_metadata=target_metadata, compare_type=True)
            with context.begin_transaction():
                context.run_migrations()
        finally:
            connexion.execute(text("select pg_advisory_unlock(:v)"), {"v": VERROU_MIGRATIONS})
            connexion.commit()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
