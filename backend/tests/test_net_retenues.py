"""Mode net : les sommes récupérées sur le salarié ne changent pas le brut.

Un acompte ou une autre retenue se déduit du net négocié. Si la résolution
net -> brut en tenait compte, le brut monterait pour les compenser et
l'employeur les paierait une seconde fois.
"""
import unittest

from tests.base import SessionLocal, make_tenant, reset_database

from app.models import models as M
from app.schemas.bulletin import SimulationInput
from app.services.payroll import calculate_payslip
from app.services.simulation_paie import simuler_bulletin

CIBLE = 263_600.0
RETENUE = 50_000.0


class RetenuesEnModeNetTests(unittest.TestCase):
    def setUp(self):
        reset_database()
        self.db = SessionLocal()
        self.contrat = make_tenant(self.db, "cabinet-net")["contrat"]
        self.contrat.mode_calcul = "net"
        self.contrat.type_salaire = "Mensuel"
        self.contrat.salaire_mensuel = CIBLE
        self.db.commit()
        temoin = calculate_payslip(self.db, self.contrat.id, 5, 2025)
        self.brut_temoin = temoin.salaire_brut
        self.assertAlmostEqual(temoin.net_a_payer, CIBLE, delta=0.11)

    def tearDown(self):
        self.db.close()

    def _verifier(self, bulletin, retenues=RETENUE):
        self.assertAlmostEqual(bulletin.salaire_brut, self.brut_temoin, places=2)
        self.assertAlmostEqual(bulletin.net_a_payer, CIBLE - retenues, delta=0.11)

    def _autre_retenue(self):
        self.db.add(M.Option(
            contrat_id=self.contrat.id, mois=6, annee="2025",
            code="AUTRE_RETENUE", libelle="Retenue", valeur_numerique=RETENUE,
        ))
        self.db.commit()

    def test_acompte_saisi(self):
        self._verifier(calculate_payslip(self.db, self.contrat.id, 6, 2025, acompte=RETENUE))

    def test_demande_d_acompte_validee(self):
        self.db.add(M.DemandeAcompte(
            salarie_id=self.contrat.salarie_id,
            mois=6, annee="2025", montant=RETENUE, statut="validee",
        ))
        self.db.commit()
        self._verifier(calculate_payslip(self.db, self.contrat.id, 6, 2025))

    def test_autre_retenue(self):
        self._autre_retenue()
        self._verifier(calculate_payslip(self.db, self.contrat.id, 6, 2025))

    def test_acompte_et_autre_retenue_cumules(self):
        self._autre_retenue()
        self._verifier(
            calculate_payslip(self.db, self.contrat.id, 6, 2025, acompte=RETENUE),
            retenues=2 * RETENUE,
        )

    def test_simulation_avec_acompte(self):
        def simuler(acompte):
            return simuler_bulletin(SimulationInput(
                mode_calcul="net", type_salaire="Mensuel",
                salaire_mensuel=CIBLE, acompte=acompte,
            ), self.db)

        sans, avec = simuler(0.0), simuler(RETENUE)
        self.assertAlmostEqual(sans.net_a_payer, CIBLE, delta=0.11)
        self.assertAlmostEqual(avec.salaire_brut, sans.salaire_brut, places=2)
        self.assertAlmostEqual(avec.net_a_payer, CIBLE - RETENUE, delta=0.11)


if __name__ == "__main__":
    unittest.main()
