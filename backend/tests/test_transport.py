"""Transport : exonéré jusqu'au plafond de la ville, excédent soumis."""
import unittest

from tests.base import SessionLocal, make_tenant, reset_database

from app.models import models as M
from app.schemas.bulletin import SimulationInput, SimulationPrimeInput
from app.services.payroll import calculate_payslip
from app.services.simulation_paie import simuler_bulletin
from app.services.transport import plafond_transport


class PlafondTests(unittest.TestCase):
    def test_plafond_selon_la_ville(self):
        for ville, attendu in (
            ("Abidjan", 30_000), ("ABIDJAN - Cocody", 30_000), ("Port-Bouët", 30_000),
            ("Yopougon", 30_000), ("Bouaké", 24_000), ("BOUAKE", 24_000),
            ("San-Pédro", 20_000), ("Grand-Bassam", 20_000), (None, 30_000), ("", 30_000),
        ):
            with self.subTest(ville=ville):
                self.assertEqual(plafond_transport(ville, lambda code, defaut: defaut), attendu)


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

    def _ville(self, ville):
        etab = self.db.get(M.Etablissement, self.contrat.etablissement_id)
        if etab.adresse is None:
            etab.adresse = M.AdresseEtablissement(ville=ville)
        else:
            etab.adresse.ville = ville
        self.db.commit()

    def _calculer(self, contrat=0.0, prime=0.0):
        self.contrat.indemnite_transport = contrat
        self.db.query(M.Prime).delete()
        if prime:
            self.db.add(M.Prime(contrat_id=self.contrat.id, mois=6, annee="2026",
                                code="PRIME_TRANSPORT", libelle="Transport", montant=prime))
        self.db.commit()
        bulletin = calculate_payslip(self.db, self.contrat.id, 6, 2026)
        return bulletin, {ligne.code: ligne for ligne in bulletin.lignes}

    def _verifier_bases(self, lignes, attendu):
        self.assertEqual(lignes["IBS"].base_s, attendu)
        self.assertEqual(lignes["CNPS_RETRAITE"].base_s, attendu)
        for code in ("CN", "TA", "TFC"):
            self.assertEqual(lignes[code].base_p, attendu)

    def test_sous_le_plafond_rien_n_est_impose(self):
        self._ville("Abidjan")
        bulletin, lignes = self._calculer(contrat=30_000)
        self._verifier_bases(lignes, 300_000)
        self.assertEqual(lignes["TRANSPORT"].libelle, "Indemnité de transport")
        self.assertEqual(bulletin.salaire_brut, 300_000)

    def test_excedent_impose(self):
        self._ville("Abidjan")
        bulletin, lignes = self._calculer(contrat=50_000)
        self._verifier_bases(lignes, 320_000)
        self.assertEqual(bulletin.net_imposable, 320_000)
        self.assertIn("20 000 F imposables", lignes["TRANSPORT"].libelle)

    def test_meme_net_au_contrat_ou_en_prime(self):
        for ville in ("Abidjan", "Bouaké", "Korhogo"):
            for montant in (15_000, 30_000, 50_000):
                with self.subTest(ville=ville, montant=montant):
                    self._ville(ville)
                    au_contrat, _ = self._calculer(contrat=montant)
                    net, imposable = au_contrat.net_a_payer, au_contrat.net_imposable
                    en_prime, _ = self._calculer(prime=montant)
                    self.assertAlmostEqual(en_prime.net_a_payer, net, places=2)
                    self.assertEqual(en_prime.net_imposable, imposable)

    def test_un_seul_plafond_pour_les_deux_saisies(self):
        self._ville("Abidjan")
        _, lignes = self._calculer(contrat=30_000, prime=10_000)
        self._verifier_bases(lignes, 310_000)

    def test_plafond_modifiable_par_constante(self):
        self._ville("Abidjan")
        constante = self.db.query(M.Constante).filter_by(code="TRANSPORT_EXO_ABIDJAN", pays="CI").first()
        if constante is None:
            constante = M.Constante(code="TRANSPORT_EXO_ABIDJAN", pays="CI", est_actif=True)
            self.db.add(constante)
        constante.montant = 40_000.0
        _, lignes = self._calculer(contrat=50_000)
        self._verifier_bases(lignes, 310_000)

    def test_mode_net_atteint_la_cible(self):
        self._ville("Abidjan")
        self.contrat.mode_calcul = "net"
        for saisie in ({"contrat": 50_000}, {"prime": 50_000}):
            with self.subTest(**saisie):
                bulletin, _ = self._calculer(**saisie)
                self.assertAlmostEqual(bulletin.net_a_payer, 300_000, delta=0.11)

    def test_simulation_identique_au_bulletin(self):
        self._ville("Bouaké")
        for saisie in ({"contrat": 50_000}, {"prime": 50_000}):
            with self.subTest(**saisie):
                bulletin, _ = self._calculer(**saisie)
                salarie = self.db.get(M.Salarie, self.contrat.salarie_id)
                prime = saisie.get("prime")
                simulation = simuler_bulletin(SimulationInput(
                    salaire_mensuel=300_000, mode_calcul="base", ville="Bouaké",
                    indemnite_transport=saisie.get("contrat", 0),
                    primes=[SimulationPrimeInput(code="PRIME_TRANSPORT", montant=prime)] if prime else [],
                    situation_matrimoniale=salarie.situation_matrimoniale,
                    enfants_charge=salarie.enfants_charge or 0,
                ), self.db)
                self.assertEqual(simulation.net_imposable, 326_000)
                self.assertEqual(simulation.net_imposable, bulletin.net_imposable)
                self.assertAlmostEqual(simulation.net_a_payer, bulletin.net_a_payer, places=2)

    def test_bulletin_du_classeur_its_2026(self):
        """Classeur PAYOHADA_ITS_CI_2026 : base 520 000 F, impôt brut 85 200 F."""
        self._ville("Abidjan")
        self.contrat.salaire_mensuel = 490_000.0
        self.db.add(M.Option(contrat_id=self.contrat.id, mois=6, annee="2026",
                             code="AVANTAGE_ELEC", libelle="Électricité", valeur_numerique=10_000))
        self.db.add(M.Option(contrat_id=self.contrat.id, mois=6, annee="2026",
                             code="FRAIS_PROFESSIONNELS", libelle="Frais", valeur_numerique=15_000))
        for saisie in ({"contrat": 50_000}, {"prime": 50_000}):
            with self.subTest(**saisie):
                _, lignes = self._calculer(**saisie)
                self.assertEqual(lignes["IBS"].base_s, 520_000)
                self.assertEqual(lignes["IBS"].montant_cs, 85_200)


if __name__ == "__main__":
    unittest.main()
