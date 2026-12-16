"""Régime ITS / CNPS des primes : frais d'emploi, franchises, frais réels."""
import unittest

from tests.base import API, SessionLocal, auth_headers, client, make_tenant, reset_database

from app.database_seeder import seed_database
from app.models import models as M
from app.schemas.bulletin import SimulationInput
from app.services.payroll import calculate_payslip
from app.services.simulation_paie import simuler_bulletin

SMIG_HORAIRE = 75_000 / 173.33


class RegimesPrimesTests(unittest.TestCase):
    def setUp(self):
        reset_database()
        self.db = SessionLocal()
        self.t = make_tenant(self.db, "cabinet-primes")
        self.contrat = self.t["contrat"]
        self.contrat.type_salaire = "Mensuel"
        self.contrat.salaire_mensuel = 400_000.0
        self.contrat.sursalaire = 0.0
        self.db.commit()

    def tearDown(self):
        self.db.close()

    def _bases(self, *primes):
        """Bases (ITS, CNPS) pour des primes (code, montant, options)."""
        self.db.query(M.Prime).delete()
        for code, montant, *options in primes:
            self.db.add(M.Prime(contrat_id=self.contrat.id, mois=6, annee="2026", code=code,
                                libelle=code, montant=montant, **(options[0] if options else {})))
        self.db.commit()
        self.bulletin = calculate_payslip(self.db, self.contrat.id, 6, 2026)
        lignes = {l.code: l for l in self.bulletin.lignes}
        return lignes["IBS"].base_s, lignes["CNPS_RETRAITE"].base_s

    def _verifier(self, obtenu, its, cnps):
        self.assertAlmostEqual(obtenu[0], its, delta=0.01)
        self.assertAlmostEqual(obtenu[1], cnps, delta=0.01)

    EXEMPLE = (
        ("PRIME_ANCIENNETE", 20_000),
        ("PRIME_PANIER", 20_000, {"nombre": 10}),
        ("PRIME_SALISSURE", 9_000),
        ("REPRESENTATION", 80_000, {"frais_justifies": True}),
    )

    def test_exemple_du_classeur(self):
        """Feuille « Simulation », hors transport : celui-ci n'entre dans aucune base.

        Le classeur retient 494 100 F et 530 393,87 F parce qu'il soumet
        l'excédent de transport (20 000 F).
        """
        self.contrat.indemnite_transport = 50_000.0
        self._verifier(self._bases(*self.EXEMPLE), 476_100, 510_393.87)
        self.assertEqual(self.bulletin.net_imposable, 476_100)

    def test_exemple_du_classeur_en_simulation(self):
        simulation = simuler_bulletin(SimulationInput(
            salaire_mensuel=400_000, mode_calcul="base", indemnite_transport=50_000,
            primes=[{"code": c, "montant": m, **(o[0] if o else {})} for c, m, *o in self.EXEMPLE],
        ), self.db)
        bases = {l.code: l.base_s for l in simulation.lignes}
        self._verifier((simulation.net_imposable, bases["CNPS_RETRAITE"]), 476_100, 510_393.87)

    def test_sans_justificatif_tout_est_impose(self):
        self._verifier(self._bases(("REPRESENTATION", 80_000)), 480_000, 480_000)

    def test_un_seul_plafond_pour_tous_les_forfaits(self):
        justifie = {"frais_justifies": True}
        bases = self._bases(("REPRESENTATION", 50_000, justifie), ("MISSION", 50_000, justifie))
        self._verifier(bases, 450_000, 500_000)

    def test_forfait_sous_le_plafond(self):
        self._verifier(self._bases(("REPRESENTATION", 10_000, {"frais_justifies": True})), 400_000, 410_000)

    def test_plafond_hors_avantages_en_nature(self):
        self.db.add(M.Option(contrat_id=self.contrat.id, mois=6, annee="2026",
                             code="AVANTAGE_LOGEMENT", libelle="Logement", valeur_numerique=100_000))
        self.db.commit()
        bases = self._bases(("REPRESENTATION", 100_000, {"frais_justifies": True}))
        self._verifier(bases, 550_000, 600_000)

    def test_panier_selon_le_nombre(self):
        self._verifier(self._bases(("PRIME_PANIER", 20_000)), 420_000, 420_000)
        self._verifier(self._bases(("PRIME_PANIER", 20_000, {"nombre": 2})),
                       420_000, 420_000 - 6 * SMIG_HORAIRE)
        self._verifier(self._bases(("PRIME_PANIER", 2_000, {"nombre": 22})), 402_000, 400_000)

    def test_franchise_mensuelle_une_seule_fois(self):
        bases = self._bases(("PRIME_SALISSURE", 10_000), ("PRIME_SALISSURE", 10_000))
        self._verifier(bases, 420_000, 420_000 - 13 * SMIG_HORAIRE)

    def test_tenue_et_outillage(self):
        justifie = {"frais_justifies": True}
        bases = self._bases(("PRIME_TENUE", 10_000, justifie), ("PRIME_OUTILLAGE", 10_000, justifie))
        self._verifier(bases, 400_000, 420_000 - 17 * SMIG_HORAIRE)

    def test_frais_reels(self):
        self._verifier(self._bases(("FRAIS_REELS", 60_000, {"frais_justifies": True})), 400_000, 400_000)
        self._verifier(self._bases(("FRAIS_REELS", 60_000)), 460_000, 460_000)

    def test_telephone_du_contrat_hors_des_bases(self):
        self.contrat.dotation_telephonique = 50_000.0
        self._verifier(self._bases(), 400_000, 400_000)

    def test_rubrique_au_regime_transport_hors_du_brut(self):
        poste = self.db.query(M.PlanPaie).filter_by(code="PRIME_EXC", pays="CI").one()
        poste.regime_its = poste.regime_cnps = "TRANSPORT"
        self._verifier(self._bases(("PRIME_EXC", 10_000)), 400_000, 400_000)
        self.assertEqual(self.bulletin.salaire_brut, 400_000)

    def test_prime_hors_plan_de_paie_soumise(self):
        self._verifier(self._bases(("BP01", 50_000, {"frais_justifies": True})), 450_000, 450_000)

    def test_regime_modifiable_dans_le_plan_de_paie(self):
        poste = self.db.query(M.PlanPaie).filter_by(code="PRIME_EXC", pays="CI").one()
        poste.regime_its = "FORFAIT_10"
        self.assertEqual(self._bases(("PRIME_EXC", 10_000, {"frais_justifies": True}))[0], 400_000)

    def test_mode_net_atteint_la_cible(self):
        self.contrat.mode_calcul = "net"
        self.contrat.indemnite_transport = 50_000.0
        self._bases(*self.EXEMPLE)
        self.assertAlmostEqual(self.bulletin.net_a_payer, 400_000, delta=0.11)

    def test_rubrique_existante_completee_sans_ecraser_un_reglage(self):
        def poste(code):
            return self.db.query(M.PlanPaie).filter_by(code=code, pays="CI").one()
        ancien, regle = poste("PRIME_PANIER"), poste("PRIME_SALISSURE")
        ancien.regime_its = ancien.regime_cnps = ancien.franchise_cnps_heures = None
        regle.regime_cnps = "SOUMIS"
        self.db.commit()
        seed_database(self.db)
        self.db.refresh(ancien), self.db.refresh(regle)
        self.assertEqual((ancien.regime_cnps, ancien.franchise_cnps_heures), ("FRANCHISE", 3.0))
        self.assertEqual(regle.regime_cnps, "SOUMIS")

    def test_api_justificatif_conserve_et_regime_controle(self):
        entetes = auth_headers(self.t["user"])
        base = {"code": "REPRESENTATION", "montant": 80_000, "mois": 6, "annee": "2026"}
        prime = client.post(f"{API}/contrats/{self.contrat.id}/primes", headers=entetes,
                            json={**base, "frais_justifies": True}).json()
        self.assertTrue(prime["frais_justifies"])
        modifiee = client.put(f"{API}/contrats/primes/{prime['id']}", headers=entetes,
                              json={**base, "montant": 70_000})
        self.assertEqual(modifiee.status_code, 200)
        self.assertTrue(modifiee.json()["frais_justifies"])
        postes = client.get(f"{API}/plan-paie", headers=entetes).json()
        self.assertEqual(next(p for p in postes if p["code"] == "REPRESENTATION")["regime_its"], "FORFAIT_10")


if __name__ == "__main__":
    unittest.main()
