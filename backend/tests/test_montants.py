"""Montants exacts : colonnes NUMERIC, lues en float, et contrôle de la
migration 0005 (aucune valeur modifiée par la conversion)."""
import importlib.util
import unittest
from pathlib import Path

from tests import base  # noqa: F401 - configure l'environnement de test
from tests.base import DATABASE_URL_TESTS, SessionLocal, engine, make_tenant, reset_database

from app.models import models as M

MIGRATION = Path(__file__).resolve().parents[1] / "alembic" / "versions" / "0005_montants_exacts.py"


def _migration():
    spec = importlib.util.spec_from_file_location("montants_exacts", MIGRATION)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class MontantsTests(unittest.TestCase):
    def setUp(self):
        reset_database()
        self.db = SessionLocal()
        self.addCleanup(self.db.close)

    @unittest.skipUnless(DATABASE_URL_TESTS, "SQLite stocke les NUMERIC en réel : exactitude propre à PostgreSQL")
    def test_montants_lus_en_float_et_sans_bruit_binaire(self):
        t = make_tenant(self.db, "alpha")
        t["contrat"].sursalaire = 0.1 + 0.2  # 0.30000000000000004 en binaire
        self.db.commit()
        self.db.expire_all()
        contrat = self.db.get(M.Contrat, t["contrat"].id)
        self.assertIsInstance(contrat.sursalaire, float)
        self.assertEqual(contrat.sursalaire, 0.3)

    def test_toutes_les_colonnes_de_montant_sont_numeriques(self):
        from sqlalchemy import Float, Numeric

        migration = _migration()
        for table, colonne, precision, echelle in migration.COLONNES:
            type_ = M.Base.metadata.tables[table].columns[colonne].type
            self.assertIsInstance(type_, Numeric, f"{table}.{colonne}")
            self.assertNotIsInstance(type_, Float, f"{table}.{colonne}")
            self.assertEqual((type_.precision, type_.scale), (precision, echelle), f"{table}.{colonne}")
            self.assertFalse(type_.asdecimal, f"{table}.{colonne} doit être lue en float")


@unittest.skipUnless(DATABASE_URL_TESTS, "contrôle SQL propre à PostgreSQL")
class ControleMigrationTests(unittest.TestCase):
    """Le contrôle refuse toute valeur que la conversion modifierait."""

    def _ecarts(self, valeurs):
        migration = _migration()
        migration.COLONNES = [("essai_montants", "v", 14, 2)]
        with engine.begin() as conn:
            conn.exec_driver_sql("create temporary table essai_montants (v double precision) on commit drop")
            for v in valeurs:
                conn.exec_driver_sql("insert into essai_montants values (%s)", (v,))
            return migration.ecarts(lambda sql: conn.exec_driver_sql(sql).first())

    def test_bruit_binaire_et_centimes_acceptes(self):
        self.assertEqual(self._ecarts([0.1 + 0.2, 317236538.0800001, 139050.0, -41666.67, None, 0.0]), [])

    def test_decimales_en_trop_refusees(self):
        problemes = self._ecarts([1234.565, 10.0])
        self.assertEqual(len(problemes), 1)
        self.assertIn("1 valeur(s)", problemes[0])

    def test_depassement_et_nan_refuses(self):
        self.assertTrue(self._ecarts([1e12]))
        self.assertTrue(self._ecarts([float("nan")]))


if __name__ == "__main__":
    unittest.main()
