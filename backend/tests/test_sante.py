"""Point de santé GET /api/v1/sante."""
import unittest
from unittest import mock

from tests import base  # noqa: F401 - configure l'environnement de test
from tests.base import API, client

from app.routers import sante


class SanteTests(unittest.TestCase):
    def test_tout_va_bien(self):
        r = client.get(f"{API}/sante")
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json(), {"statut": "ok", "composants": {
            "base": "ok", "redis": "ok", "moteur_paie": "ok", "fichiers": "ok"}})

    def test_moteur_arrete_degrade_sans_503(self):
        with mock.patch.object(sante, "_moteur", side_effect=RuntimeError("arrêté")):
            r = client.get(f"{API}/sante")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["statut"], "degrade")
        self.assertEqual(r.json()["composants"]["moteur_paie"], "indisponible")
        self.assertNotIn("arrêté", r.text)

    def test_base_indisponible_503(self):
        with mock.patch.object(sante, "_base", side_effect=RuntimeError("connexion refusée")):
            r = client.get(f"{API}/sante")
        self.assertEqual(r.status_code, 503)
        self.assertNotIn("connexion refusée", r.text)


if __name__ == "__main__":
    unittest.main()
