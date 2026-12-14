"""Secteurs d'activité et grilles de salaires conventionnelles.

Ces référentiels doivent être présents sur toute base, y compris une base qui
n'a pas été créée par la migration de référence : ils sont peuplés au démarrage de l'API.
"""
import json
import unittest

from tests import base  # noqa: F401 - configure l'environnement de test
from tests.base import API, SessionLocal, client, reset_database

from app.database_seeder import CHEMIN_GRILLES, seed_database
from app.models import models as M

REFERENTIEL = json.loads(CHEMIN_GRILLES.read_text(encoding="utf-8"))


class GrillesConventionnellesTests(unittest.TestCase):
    def setUp(self):
        reset_database()
        self.db = SessionLocal()

    def tearDown(self):
        self.db.close()

    def _nouveau_cabinet(self) -> dict:
        r = client.post(f"{API}/auth/signup-cabinet", json={
            "prenom": "Awa", "nom": "Kone", "email": "nouveau-cabinet@exemple.ci",
            "password": "Secret!Cabinet42", "cabinet_nom": "Nouveau Cabinet",
        })
        self.assertEqual(r.status_code, 201, r.text)
        return {"Authorization": f"Bearer {r.json()['access_token']}"}

    def test_base_neuve_contient_secteurs_et_grilles(self):
        self.assertEqual(self.db.query(M.Secteur).count(), len(REFERENTIEL))
        self.assertEqual(self.db.query(M.PosteSalaire).count(), sum(len(s["postes"]) for s in REFERENTIEL))

    def test_nouveau_cabinet_voit_secteurs_et_grilles(self):
        entetes = self._nouveau_cabinet()
        secteurs = client.get(f"{API}/secteurs", headers=entetes).json()
        self.assertEqual(len(secteurs), len(REFERENTIEL))
        industriel = next(s for s in secteurs if s["nom"] == "SECTEUR INDUSTRIEL")
        postes = client.get(f"{API}/secteurs/{industriel['id']}/postes", headers=entetes).json()
        self.assertTrue(postes)
        self.assertTrue(all(p["secteur_id"] == industriel["id"] for p in postes))
        self.assertTrue(client.get(f"{API}/postes-salaires", headers=entetes).json())

    def test_peuplement_idempotent(self):
        avant = (self.db.query(M.Secteur).count(), self.db.query(M.PosteSalaire).count())
        seed_database(self.db)
        seed_database(self.db)
        self.assertEqual((self.db.query(M.Secteur).count(), self.db.query(M.PosteSalaire).count()), avant)

    def test_grille_existante_non_modifiee(self):
        """Un secteur qui a déjà sa grille la garde ; un secteur vide est complété."""
        industriel = self.db.query(M.Secteur).filter_by(nom="SECTEUR INDUSTRIEL").one()
        self.db.query(M.PosteSalaire).filter_by(secteur_id=industriel.id).delete()
        self.db.add(M.PosteSalaire(secteur_id=industriel.id, categorie_professionnelle="MAISON",
                                   echelon_categorie="A", salaire_mensuel_fcfa=123))
        autre = self.db.query(M.Secteur).filter(M.Secteur.nom != "SECTEUR INDUSTRIEL").join(
            M.PosteSalaire, M.PosteSalaire.secteur_id == M.Secteur.id).first()
        self.db.query(M.PosteSalaire).filter_by(secteur_id=autre.id).delete()
        self.db.commit()

        seed_database(self.db)

        maison = self.db.query(M.PosteSalaire).filter_by(secteur_id=industriel.id).all()
        self.assertEqual([(p.categorie_professionnelle, p.salaire_mensuel_fcfa) for p in maison], [("MAISON", 123)])
        attendu = next(len(s["postes"]) for s in REFERENTIEL if s["nom"] == autre.nom)
        self.assertEqual(self.db.query(M.PosteSalaire).filter_by(secteur_id=autre.id).count(), attendu)


if __name__ == "__main__":
    unittest.main()
