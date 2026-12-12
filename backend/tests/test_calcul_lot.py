"""Calcul de paie en lot : un seul appel au moteur, bulletins calculés en
parallèle (goroutines), résultats enregistrés dans l'ordre des contrats."""
import unittest
from unittest import mock

from tests import base  # noqa: F401 - configure l'environnement de test
from tests.base import (
    API, SessionLocal, auth_headers, client, make_contrat, make_salarie, make_tenant, reset_database,
)

from app.models import models as M
from app.moteur import MoteurIndisponible
from app.services import payroll
from app.services.payroll import calculate_payslip, calculer_bulletins


class CalculLotTests(unittest.TestCase):
    def setUp(self):
        reset_database()
        self.db = SessionLocal()
        self.t = make_tenant(self.db, "lot")
        self.contrats = [self.t["contrat"]]
        for i, salaire in enumerate((180_000, 450_000, 1_250_000), start=1):
            s = make_salarie(self.db, self.t["etablissement"], matricule=f"L{i:03d}", enfants_charge=i)
            self.contrats.append(make_contrat(
                self.db, self.t["dossier"], self.t["etablissement"], s, numero=f"CL{i:03d}", salaire_mensuel=salaire,
            ))

    def tearDown(self):
        self.db.close()

    def _url(self):
        return f"{API}/dossiers/{self.t['dossier'].id}/bulletins/calculer-lot"

    def test_lot_identique_au_calcul_unitaire_et_dans_l_ordre(self):
        issues = calculer_bulletins(self.db, [(c.id, 6, 2025, 0.0) for c in self.contrats])
        self.assertEqual([b.contrat_id for b in issues], [c.id for c in self.contrats])
        attendus = {b.contrat_id: (b.salaire_brut, b.net_a_payer, b.cotisations_patronales) for b in issues}
        for c in self.contrats:
            b = calculate_payslip(self.db, c.id, 6, 2025)
            self.assertEqual((b.salaire_brut, b.net_a_payer, b.cotisations_patronales), attendus[c.id])

    def test_un_seul_appel_au_moteur(self):
        with mock.patch.object(payroll, "appeler", wraps=payroll.appeler) as espion:
            calculer_bulletins(self.db, [(c.id, 6, 2025, 0.0) for c in self.contrats])
        self.assertEqual([appel.args[0] for appel in espion.call_args_list], ["CalculerBulletins"])

    def test_erreurs_isolees(self):
        valide = calculate_payslip(self.db, self.contrats[1].id, 6, 2025)
        valide.statut = "valide"
        self.db.commit()

        issues = calculer_bulletins(self.db, [(c.id, 6, 2025, 0.0) for c in self.contrats] + [(999_999, 6, 2025, 0.0)])
        self.assertIsInstance(issues[1], ValueError)
        self.assertIn("validé", str(issues[1]))
        self.assertIsInstance(issues[-1], ValueError)
        self.assertTrue(all(isinstance(b, M.BulletinPaie) for i, b in enumerate(issues[:-1]) if i != 1))

    def test_route_lot(self):
        r = client.post(self._url(), params={"mois": 6, "annee": 2025}, headers=auth_headers(self.t["user"]))
        self.assertEqual(r.status_code, 200, r.text)
        corps = r.json()
        self.assertEqual((corps["total_calcules"], corps["total_erreurs"]), (4, 0))
        self.assertEqual([b["contrat_id"] for b in corps["bulletins"]], [c.id for c in self.contrats])

    def test_moteur_indisponible_rien_n_est_ecrit(self):
        with mock.patch.object(payroll, "appeler", side_effect=MoteurIndisponible("arrêté")):
            r = client.post(self._url(), params={"mois": 6, "annee": 2025}, headers=auth_headers(self.t["user"]))
        self.assertEqual(r.status_code, 503, r.text)
        self.assertEqual(self.db.query(M.BulletinPaie).count(), 0)


if __name__ == "__main__":
    unittest.main()
