"""Transport et téléphone : hors du brut et des bases, au bas du bulletin."""
import unittest

from tests.base import SessionLocal, make_tenant, reset_database

from app.models import models as M
from app.schemas.bulletin import SimulationInput, SimulationPrimeInput
from app.services.bulletin_saari import construire_html_saari
from app.services.payroll import calculate_payslip
from app.services.simulation_paie import simuler_bulletin


class TransportTests(unittest.TestCase):
    def setUp(self):
        reset_database()
        self.db = SessionLocal()
        self.contrat = make_tenant(self.db, "cabinet-transport")["contrat"]
        self.contrat.type_salaire = "Mensuel"
        self.contrat.salaire_mensuel = 300_000.0
        self.contrat.sursalaire = 0.0
        self.db.commit()

    def tearDown(self):
        self.db.close()

    def _calculer(self, contrat=0.0, prime=0.0, telephone=0.0, acompte=None):
        self.contrat.indemnite_transport = contrat
        self.contrat.dotation_telephonique = telephone
        self.db.query(M.Prime).delete()
        if prime:
            self.db.add(M.Prime(contrat_id=self.contrat.id, mois=6, annee="2026",
                                code="PRIME_TRANSPORT", libelle="Transport", montant=prime))
        self.db.commit()
        bulletin = calculate_payslip(self.db, self.contrat.id, 6, 2026, acompte=acompte)
        return bulletin, {ligne.code: ligne for ligne in bulletin.lignes}

    def test_aucune_base_ne_bouge(self):
        sans, _ = self._calculer()
        net = sans.net_a_payer
        for saisie in ({"contrat": 30_000}, {"contrat": 80_000}, {"prime": 80_000},
                       {"contrat": 50_000, "prime": 30_000}, {"telephone": 80_000},
                       {"contrat": 50_000, "telephone": 30_000}):
            with self.subTest(**saisie):
                bulletin, lignes = self._calculer(**saisie)
                self.assertEqual(bulletin.salaire_brut, 300_000)
                self.assertEqual(bulletin.net_imposable, 300_000)
                self.assertEqual(lignes["IBS"].base_s, 300_000)
                self.assertEqual(lignes["CNPS_RETRAITE"].base_s, 300_000)
                for code in ("CN", "TA", "TFC"):
                    self.assertEqual(lignes[code].base_p, 300_000)
                self.assertAlmostEqual(bulletin.net_a_payer, net + sum(saisie.values()), places=2)

    def test_une_seule_ligne_pour_le_contrat_et_la_prime(self):
        _, lignes = self._calculer(contrat=30_000, prime=10_000)
        self.assertEqual(lignes["TRANSPORT"].montant_pr, 40_000)
        self.assertEqual(lignes["TRANSPORT"].libelle, "Indemnité de transport")
        self.assertNotIn("PRIME_TRANSPORT", lignes)

    def test_au_bas_du_bulletin(self):
        self.db.add(M.Option(contrat_id=self.contrat.id, mois=6, annee="2026",
                             code="AUTRE_RETENUE", libelle="Retenue", valeur_numerique=5_000))
        bulletin, _ = self._calculer(contrat=30_000, telephone=10_000, acompte=20_000)
        self.assertEqual([l.code for l in bulletin.lignes][-2:], ["TRANSPORT", "TELEPHONE"])
        page = construire_html_saari(bulletin)
        reperes = [page.index(t) for t in (">ACOMPTE<", ">AUTRE_RETENUE<", ">TRANSPORT<", ">TELEPHONE<", ">Net à payer<")]
        self.assertEqual(reperes, sorted(reperes))

    def test_mode_net_atteint_la_cible(self):
        self.contrat.mode_calcul = "net"
        for saisie in ({"contrat": 50_000}, {"prime": 50_000}, {"telephone": 50_000}):
            with self.subTest(**saisie):
                bulletin, _ = self._calculer(**saisie)
                self.assertAlmostEqual(bulletin.net_a_payer, 300_000, delta=0.11)

    def test_simulation_identique_au_bulletin(self):
        bulletin, _ = self._calculer(contrat=50_000, prime=20_000, telephone=15_000, acompte=10_000)
        salarie = self.db.get(M.Salarie, self.contrat.salarie_id)
        simulation = simuler_bulletin(SimulationInput(
            salaire_mensuel=300_000, mode_calcul="base", indemnite_transport=50_000,
            dotation_telephonique=15_000, acompte=10_000,
            primes=[SimulationPrimeInput(code="PRIME_TRANSPORT", montant=20_000)],
            situation_matrimoniale=salarie.situation_matrimoniale,
            enfants_charge=salarie.enfants_charge or 0,
        ), self.db)
        self.assertEqual((simulation.salaire_brut, simulation.net_imposable), (300_000, 300_000))
        self.assertAlmostEqual(simulation.net_a_payer, bulletin.net_a_payer, places=2)
        self.assertEqual([l.code for l in simulation.lignes][-2:], ["TRANSPORT", "TELEPHONE"])


if __name__ == "__main__":
    unittest.main()
