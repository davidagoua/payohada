"""Endpoints internes de la Console de provisioning et sonde de santé."""
import unittest

from tests.base import API, SessionLocal, client, reset_database

from app.config import settings
from app.models import models as M

CLE = "cle-de-service-de-test-0123456789abcdef"
MDP = "MotDePasseInitial-2026"


def compte(email="direction@cabinet.ci", **extra):
    data = {
        "email": email, "prenom": "Awa", "nom": "Koné", "mot_de_passe_initial": MDP,
        "cabinet_nom": "Koné & Associés", "cabinet_ville": "Abidjan", "type_cabinet": "cabinet",
    }
    data.update(extra)
    return data


class InternalConsoleTests(unittest.TestCase):
    def setUp(self):
        reset_database()
        self._cle = settings.INTERNAL_SERVICE_KEY
        settings.INTERNAL_SERVICE_KEY = CLE
        self.h = {"X-Service-Key": CLE}

    def tearDown(self):
        settings.INTERNAL_SERVICE_KEY = self._cle

    def test_sante(self):
        r = client.get(f"{API}/health")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json(), {"status": "ok"})

    def test_cle_absente_ou_fausse(self):
        self.assertEqual(client.post(f"{API}/internal/proprietaire", json=compte()).status_code, 401)
        r = client.post(f"{API}/internal/proprietaire", json=compte(), headers={"X-Service-Key": "faux"})
        self.assertEqual(r.status_code, 401)

    def test_desactive_sans_cle_configuree(self):
        settings.INTERNAL_SERVICE_KEY = ""
        r = client.post(f"{API}/internal/proprietaire", json=compte(), headers=self.h)
        self.assertEqual(r.status_code, 404)

    def test_proprietaire_puis_admin(self):
        r = client.post(f"{API}/internal/proprietaire", json=compte(), headers=self.h)
        self.assertEqual(r.status_code, 201, r.text)
        # Reprise de la Console : même email → 409 (déjà fait).
        r = client.post(f"{API}/internal/proprietaire", json=compte(), headers=self.h)
        self.assertEqual(r.status_code, 409)
        # Un second propriétaire différent est refusé.
        r = client.post(f"{API}/internal/proprietaire", json=compte("autre@cabinet.ci"), headers=self.h)
        self.assertEqual(r.status_code, 400)
        r = client.post(f"{API}/internal/administrateurs", json=compte("adjoint@cabinet.ci", prenom="Yao"), headers=self.h)
        self.assertEqual(r.status_code, 201, r.text)

        db = SessionLocal()
        try:
            proprio = db.query(M.Utilisateur).filter_by(email="direction@cabinet.ci").one()
            adjoint = db.query(M.Utilisateur).filter_by(email="adjoint@cabinet.ci").one()
            self.assertIsNone(proprio.cabinet_owner_id)
            self.assertEqual(adjoint.cabinet_owner_id, proprio.id)
            self.assertTrue(proprio.must_change_password)
            self.assertFalse(proprio.is_admin)
            self.assertTrue(proprio.supabase_uid.startswith("local-cabinet-"))
        finally:
            db.close()

        # Le compte créé se connecte avec le mot de passe initial.
        r = client.post(f"{API}/auth/login", json={"email": "direction@cabinet.ci", "password": MDP})
        self.assertEqual(r.status_code, 200, r.text)

    def test_admin_sans_proprietaire(self):
        r = client.post(f"{API}/internal/administrateurs", json=compte("adjoint@cabinet.ci"), headers=self.h)
        self.assertEqual(r.status_code, 400)

    def test_mot_de_passe_faible_refuse(self):
        r = client.post(f"{API}/internal/proprietaire", json=compte(mot_de_passe_initial="court"), headers=self.h)
        self.assertEqual(r.status_code, 422)

    def test_entreprise_cree_sa_societe(self):
        r = client.post(f"{API}/internal/proprietaire", json=compte(type_cabinet="entreprise"), headers=self.h)
        self.assertEqual(r.status_code, 201, r.text)
        db = SessionLocal()
        try:
            self.assertEqual(db.query(M.Dossier).count(), 1)
        finally:
            db.close()


if __name__ == "__main__":
    unittest.main()
