"""Migrations Alembic : le schéma qu'elles construisent est celui des modèles.

Exécuté sur PostgreSQL uniquement (DATABASE_URL_TESTS) : la base de test y est
construite par `alembic upgrade head`. Un écart signifie qu'un modèle a été
modifié sans migration : `alembic revision --autogenerate -m "…"`.
"""
import unittest

from tests import base  # noqa: F401 - configure l'environnement de test
from tests.base import DATABASE_URL_TESTS, engine

from app.database import Base


@unittest.skipUnless(DATABASE_URL_TESTS, "nécessite PostgreSQL (DATABASE_URL_TESTS)")
class MigrationsTests(unittest.TestCase):
    def test_modeles_et_migrations_concordent(self):
        import warnings

        from alembic.autogenerate import compare_metadata
        from alembic.migration import MigrationContext

        with engine.connect() as conn, warnings.catch_warnings():
            warnings.simplefilter("ignore")
            ecarts = compare_metadata(MigrationContext.configure(conn, opts={"compare_type": True}), Base.metadata)
        self.assertEqual(ecarts, [], "Modèles modifiés sans migration Alembic")

    def test_base_a_la_derniere_revision(self):
        from alembic.config import Config
        from alembic.migration import MigrationContext
        from alembic.script import ScriptDirectory

        from tests.base import BACKEND_DIR

        config = Config(str(BACKEND_DIR / "alembic.ini"))
        config.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
        tete = ScriptDirectory.from_config(config).get_current_head()
        with engine.connect() as conn:
            self.assertEqual(MigrationContext.configure(conn).get_current_revision(), tete)


if __name__ == "__main__":
    unittest.main()
