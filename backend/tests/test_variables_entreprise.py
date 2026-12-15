"""Variables saisies par l'entreprise : acomptes retenus, congés payés."""
import unittest

from tests.base import SessionLocal, make_tenant, reset_database

from app.models import models as M
from app.schemas.bulletin import SimulationInput
from app.services.payroll import calculate_payslip
from app.services.simulation_paie import simuler_bulletin


class VariablesEntrepriseTests(unittest.TestCase):
    def setUp(self):
        reset_database()
        self.db = SessionLocal()
        self.contrat = make_tenant(self.db, "cabinet-variables")["contrat"]
        self.contrat.type_salaire = "Mensuel"
        self.contrat.salaire_mensuel = 300_000.0
        self.contrat.sursalaire = 0.0
        self.db.commit()
        self.temoin = self._calculer().net_a_payer

    def tearDown(self):
        self.db.close()

    def _calculer(self, **options):
        return calculate_payslip(self.db, self.contrat.id, 6, 2026, **options)

    def _prime(self, code, montant=50_000.0):
        self.db.add(M.Prime(contrat_id=self.contrat.id, mois=6, annee="2026",
                            code=code, libelle="Acompte", montant=montant))
        self.db.commit()

    def _absence(self, code):
        self.db.query(M.Absence).delete()
        self.db.add(M.Absence(contrat_id=self.contrat.id, mois=6, annee="2026",
                              code=code, nbr_jour_by_user=5, nbr_heure_by_user=0))
        self.db.commit()

    def _verifier_acompte(self, bulletin, retenu):
        self.assertEqual(bulletin.salaire_brut, 300_000)
        self.assertAlmostEqual(bulletin.net_a_payer, self.temoin - retenu, places=2)
        lignes = [l for l in bulletin.lignes if l.code == "ACOMPTE"]
        self.assertEqual([l.montant_cs for l in lignes], [retenu])

    def test_acompte_de_l_espace_entreprise(self):
        self._prime("AVANCE_ACOMPTE")
        self._verifier_acompte(self._calculer(), 50_000)

    def test_acompte_de_l_import_excel(self):
        self._prime("ACOMPTE")
        self._verifier_acompte(self._calculer(), 50_000)

    def test_acompte_retenu_une_fois_au_recalcul(self):
        self._prime("AVANCE_ACOMPTE")
        for _ in range(3):
            bulletin = self._calculer()
        self._verifier_acompte(bulletin, 50_000)
        self.assertEqual(bulletin.acompte_saisi, 0)

    def test_acomptes_de_toutes_les_origines(self):
        self._prime("AVANCE_ACOMPTE", 10_000)
        self._prime("ACOMPTE", 20_000)
        self.db.add(M.DemandeAcompte(salarie_id=self.contrat.salarie_id, mois=6,
                                     annee="2026", montant=5_000, statut="validee"))
        self.db.commit()
        self._verifier_acompte(self._calculer(acompte=1_000), 36_000)
        self._verifier_acompte(self._calculer(), 36_000)

    def test_acompte_en_mode_net(self):
        self.contrat.mode_calcul = "net"
        self._prime("AVANCE_ACOMPTE")
        self.assertAlmostEqual(self._calculer().net_a_payer, 250_000, delta=0.11)

    def test_prime_ordinaire_inchangee(self):
        self._prime("PRIME_EXC")
        self.assertEqual(self._calculer().salaire_brut, 350_000)

    def test_conges_payes_sans_perte_de_salaire(self):
        for code in ("CP", "ABS_CP", "CONGES", "CONGES_PAYES", "cp"):
            with self.subTest(code=code):
                self._absence(code)
                bulletin = self._calculer()
                self.assertAlmostEqual(bulletin.salaire_brut, 300_000, places=2)
                self.assertAlmostEqual(bulletin.net_a_payer, self.temoin, places=2)
                self.assertIn("CONGES_PRIS", [l.code for l in bulletin.lignes])

    def test_absences_non_payees_toujours_deduites(self):
        for code in ("CSS", "ABS", "SANS_SOLDE", "CONGE_SANS_SOLDE"):
            with self.subTest(code=code):
                self._absence(code)
                self.assertLess(self._calculer().salaire_brut, 300_000)

    def test_simulation(self):
        for code, paye in (("CP", True), ("CONGES ANNUELLES", True), ("CSS", False)):
            with self.subTest(code=code):
                brut = simuler_bulletin(SimulationInput(
                    salaire_mensuel=300_000, mode_calcul="base",
                    absences=[{"code": code, "nbr_jours": 5}],
                ), self.db).salaire_brut
                self.assertEqual(round(brut) == 300_000, paye)


if __name__ == "__main__":
    unittest.main()
