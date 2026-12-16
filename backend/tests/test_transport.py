"""Transport et téléphone : hors du brut et des bases, au bas du bulletin."""
import unittest
from datetime import date, datetime

from tests.base import SessionLocal, make_tenant, reset_database

from app.models import models as M
from app.schemas.bulletin import SimulationInput, SimulationPrimeInput
from app.services.bulletin_saari import construire_html_saari
from app.services.payroll import calculate_payslip
from app.services.simulation_paie import simuler_bulletin
from app.services.transport import jours_travailles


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

    def _absence(self, code, debut=None, fin=None, jours=0.0, heures=0.0):
        self.db.add(M.Absence(
            contrat_id=self.contrat.id, mois=6, annee="2026", code=code,
            date_debut=debut and datetime(2026, 6, debut), date_fin=fin and datetime(2026, 6, fin),
            nbr_jour_by_user=jours, nbr_heure_by_user=heures,
        ))
        self.db.commit()

    def test_mois_complet(self):
        _, lignes = self._calculer(contrat=26_000)
        ligne = lignes["TRANSPORT"]
        self.assertEqual((ligne.base_s, ligne.taux_s, ligne.montant_pr), (26, 1_000, 26_000))

    def test_absences_et_conges_retires_de_la_base(self):
        self._absence("MALADIE", 1, 3, jours=3)
        self._absence("CONGES", 8, 14, jours=7)  # dont un dimanche, le 14
        bulletin, lignes = self._calculer(contrat=26_000)
        self.assertEqual((lignes["TRANSPORT"].base_s, lignes["TRANSPORT"].montant_pr), (17, 17_000))
        sans = bulletin.net_a_payer - 17_000
        self.assertAlmostEqual(self._calculer()[0].net_a_payer, sans, places=2)

    def test_absence_de_la_fiche_salarie(self):
        self.db.add(M.SalarieAbsence(
            salarie_id=self.contrat.salarie_id, type_absence="Congés payés",
            date_debut_absence=date(2026, 5, 25), date_fin_absence=date(2026, 6, 7)))
        _, lignes = self._calculer(contrat=26_000)
        self.assertEqual(lignes["TRANSPORT"].base_s, 20)

    def test_prime_exceptionnelle_non_proratisee(self):
        self._absence("MALADIE", 1, 6, jours=6)
        _, lignes = self._calculer(contrat=26_000, prime=10_000)
        self.assertEqual(lignes["TRANSPORT"].montant_pr, 20_000)
        self.assertEqual(lignes["TRANSPORT_PRIME"].montant_pr, 10_000)
        self.assertEqual(lignes["TRANSPORT_PRIME"].libelle, "Transport")

    def test_mode_net_ne_compense_pas_le_transport_perdu(self):
        self.contrat.mode_calcul = "net"
        self._absence("CONGES", 1, 6, jours=6)
        bulletin, _ = self._calculer(contrat=26_000)
        self.assertAlmostEqual(bulletin.net_a_payer, 294_000, delta=0.11)

    def test_decompte_des_jours(self):
        def absence(debut=None, fin=None, jours=0.0, heures=0.0):
            return M.Absence(date_debut=debut, date_fin=fin, nbr_jour_by_user=jours, nbr_heure_by_user=heures)
        j = lambda mois, jour: datetime(2026, mois, jour)
        for nom, mois, absences, attendu in (
            ("aucune", 6, [], 26),
            ("dimanche seul", 6, [absence(j(6, 7), j(6, 7), 1)], 26),
            ("demi-journée", 6, [absence(j(6, 1), j(6, 1), 0.5)], 25.5),
            ("heures sans date", 6, [absence(heures=4)], 25.5),
            ("jours sans date", 6, [absence(jours=3)], 23),
            ("même jour saisi deux fois", 6, [absence(j(6, 1), j(6, 3), 3), absence(j(6, 3), j(6, 4), 2)], 22),
            ("à cheval sur deux mois", 6, [absence(j(6, 29), j(7, 10), 12)], 24),
            ("février entier", 2, [absence(j(2, 1), j(2, 28), 28)], 0),
            ("juillet entier", 7, [absence(j(7, 1), j(7, 31), 31)], 0),
        ):
            with self.subTest(nom):
                self.assertEqual(jours_travailles(absences, 2026, mois), attendu)

    def test_simulation_avec_absence(self):
        simulation = simuler_bulletin(SimulationInput(
            salaire_mensuel=300_000, mode_calcul="base", indemnite_transport=26_000,
            absences=[{"code": "MALADIES", "nbr_heures": 4, "nbr_jours": 0}, {"code": "CONGES", "nbr_jours": 2, "nbr_heures": 0}],
        ), self.db)
        ligne = next(l for l in simulation.lignes if l.code == "TRANSPORT")
        self.assertEqual((ligne.base_s, ligne.montant_pr), (23.5, 23_500))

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
        self.assertEqual([l.code for l in simulation.lignes][-3:], ["TRANSPORT", "TRANSPORT_PRIME", "TELEPHONE"])


if __name__ == "__main__":
    unittest.main()
