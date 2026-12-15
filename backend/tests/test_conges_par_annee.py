"""Cumuls de congés du bulletin : report de l'année passée et année en cours."""
import unittest
from datetime import date, datetime
from io import BytesIO

from pypdf import PdfReader

from tests.base import API, SessionLocal, auth_headers, client, make_tenant, reset_database

from app.models import models as M
from app.services.bulletin_cumuls import compute_bulletin_cumuls
from app.services.bulletin_saari import construire_html_saari, generer_pdf_saari
from app.services.conges import CongesPeriode, solde_conges
from app.services.payroll import calculate_payslip


class CongesBase(unittest.TestCase):
    def setUp(self):
        reset_database()
        self.db = SessionLocal()
        self.t = make_tenant(self.db, "cabinet-conges-annee")
        self.contrat = self.t["contrat"]
        self._embauche("2024-07-01")

    def tearDown(self):
        self.db.close()

    def _embauche(self, jour):
        self.contrat.date_anciennete = None
        self.contrat.date_debut_contrat = jour
        self.db.commit()

    def _conges(self, debut, fin):
        self.db.add(M.SalarieAbsence(
            salarie_id=self.contrat.salarie_id, type_absence="Congés payés",
            date_debut_absence=debut, date_fin_absence=fin,
        ))
        self.db.commit()

    def _solde(self, mois=6):
        solde = solde_conges(self.db, self.contrat, 2025, mois)
        total = solde.annee_en_cours.solde + (solde.annee_passee.solde if solde.annee_passee else 0)
        self.assertAlmostEqual(total, solde.solde, places=2)
        return solde


class CongesParAnneeTests(CongesBase):
    def test_report_et_annee_en_cours(self):
        solde = self._solde()
        self.assertEqual(solde.annee_passee, CongesPeriode(15.0, 0.0, 15.0))
        self.assertEqual(solde.annee_en_cours, CongesPeriode(15.0, 0.0, 15.0))

    def test_pas_de_report_si_embauche_dans_l_annee(self):
        self._embauche("2025-01-01")
        solde = self._solde()
        self.assertIsNone(solde.annee_passee)
        self.assertEqual(solde.annee_en_cours.droits, 15.0)

    def test_sans_date_de_contrat_pas_de_report_invente(self):
        self._embauche(None)
        self.assertIsNone(self._solde().annee_passee)

    def test_les_jours_pris_consomment_d_abord_le_report(self):
        self._conges(date(2025, 3, 1), date(2025, 3, 20))  # 20 jours
        solde = self._solde()
        self.assertEqual(solde.annee_passee, CongesPeriode(15.0, 15.0, 0.0))
        self.assertEqual(solde.annee_en_cours, CongesPeriode(15.0, 5.0, 10.0))

    def test_conges_a_cheval_sur_deux_annees(self):
        self._conges(date(2024, 12, 30), date(2025, 1, 3))  # 2 jours puis 3
        solde = self._solde()
        self.assertEqual(solde.annee_passee, CongesPeriode(13.0, 3.0, 10.0))
        self.assertEqual(solde.annee_en_cours, CongesPeriode(15.0, 0.0, 15.0))

    def test_report_negatif_si_conges_anticipes(self):
        self._conges(date(2024, 12, 1), date(2024, 12, 20))  # 20 pour 15 acquis
        self._conges(date(2025, 2, 1), date(2025, 2, 2))
        solde = self._solde()
        self.assertEqual(solde.annee_passee, CongesPeriode(-5.0, 0.0, -5.0))
        self.assertEqual(solde.annee_en_cours, CongesPeriode(15.0, 2.0, 13.0))

    def _rendu(self):
        bulletin = calculate_payslip(self.db, self.contrat.id, 6, 2025)
        return dict(
            bulletin=bulletin, contrat=self.contrat, salarie=self.contrat.salarie,
            etablissement=self.t["etablissement"], dossier=self.t["dossier"],
            cumuls=compute_bulletin_cumuls(self.db, bulletin),
        )

    def test_le_bulletin_affiche_les_deux_annees_sur_une_page(self):
        pages = PdfReader(BytesIO(generer_pdf_saari(**self._rendu()))).pages
        texte = pages[0].extract_text()
        self.assertEqual(len(pages), 1)
        self.assertIn("Année passée (report au 31/12/2024)", texte)
        self.assertIn("Année en cours (2025)", texte)

    def test_le_bulletin_omet_l_annee_passee_sans_report(self):
        self._embauche("2025-01-01")
        html = construire_html_saari(**self._rendu())
        self.assertNotIn("Année passée", html)
        self.assertIn("Année en cours (2025)", html)


class RepriseCongesTests(CongesBase):
    """Solde repris d'un autre logiciel : il remplace tout l'historique."""

    def setUp(self):
        super().setUp()
        self._embauche("2015-01-01")
        self.url = f"{API}/contrats/{self.contrat.id}/reprise-conges"
        self.entetes = auth_headers(self.t["user"])

    def _reprendre(self, annee=2025, **valeurs):
        r = client.put(self.url, headers=self.entetes, json={"annee": annee, **valeurs})
        self.assertEqual(r.status_code, 200, r.text[:300])
        self.db.expire_all()
        return r.json()

    def test_sans_reprise_le_report_compte_dix_ans(self):
        self.assertEqual(self._solde().annee_passee.solde, 300.0)

    def test_le_solde_repris_remplace_l_historique(self):
        self._conges(date(2024, 8, 1), date(2024, 8, 10))  # déjà dans le solde repris
        self._reprendre(solde=12.5)
        solde = self._solde()
        self.assertEqual(solde.annee_passee, CongesPeriode(12.5, 0.0, 12.5))
        self.assertEqual(solde.annee_en_cours, CongesPeriode(15.0, 0.0, 15.0))
        self.assertEqual(solde.mois_anciennete, 126)  # l'ancienneté reste entière

    def test_jours_pris_avant_la_bascule(self):
        self._reprendre(solde=12.5, pris=4)
        self._conges(date(2025, 5, 5), date(2025, 5, 7))
        self.assertEqual(self._solde().annee_passee, CongesPeriode(12.5, 7.0, 5.5))

    def test_l_annee_suivante_reporte_le_solde_de_la_reprise(self):
        self._reprendre(solde=12.5, pris=4)
        solde = solde_conges(self.db, self.contrat, 2026, 2)
        # 12,5 repris + 30 acquis en 2025 − 4 pris
        self.assertEqual(solde.annee_passee.solde, 38.5)
        self.assertEqual(solde.annee_en_cours.droits, 5.0)
        self.assertEqual(solde.solde, 43.5)

    def test_reprise_sans_effet_sur_les_annees_anterieures(self):
        avant = solde_conges(self.db, self.contrat, 2024, 12)
        self._reprendre(solde=12.5)
        self.assertEqual(solde_conges(self.db, self.contrat, 2024, 12), avant)

    def test_solde_repris_nul_ou_negatif(self):
        for valeur in (0.0, -3.0):
            with self.subTest(valeur=valeur):
                self._reprendre(solde=valeur)
                self.assertEqual(self._solde().annee_passee.solde, valeur)

    def test_contrat_sans_date(self):
        self._embauche(None)
        self._reprendre(annee=2024, solde=10)
        self.assertEqual(self._solde().annee_passee.solde, 40.0)

    def test_enregistrer_remplace_et_vider_supprime(self):
        self._reprendre(annee=2024, solde=20, pris=1)
        self.assertEqual(self._reprendre(solde=8), {"annee": 2025, "solde": 8.0, "pris": None})
        self.assertEqual(self.db.query(M.VariableRepriseDossier).count(), 1)
        self.assertEqual(client.get(self.url, headers=self.entetes).json()["solde"], 8.0)
        self.assertIsNone(self._reprendre())
        self.assertIsNone(client.get(self.url, headers=self.entetes).json())

    def test_les_autres_reprises_sont_conservees(self):
        self.db.add(M.VariableRepriseDossier(
            contrat_id=self.contrat.id, code="CUMUL_BRUT", annee="2025", valeur=1000.0))
        self.db.commit()
        self._reprendre(solde=8)
        self._reprendre()
        self.assertEqual([r.code for r in self.db.query(M.VariableRepriseDossier)], ["CUMUL_BRUT"])

    def test_reserve_au_cabinet_du_dossier(self):
        autre = make_tenant(self.db, "autre-cabinet")["user"]
        r = client.put(self.url, headers=auth_headers(autre), json={"annee": 2025, "solde": 1})
        self.assertIn(r.status_code, (403, 404))


class CongesSaisisSurLeBulletinTests(CongesBase):
    """Un congé saisi dans les variables du mois réduit le solde, une seule fois."""

    def _variable(self, code="CONGES", debut=None, fin=None, jours=0.0, heures=0.0, mois=6):
        self.db.add(M.Absence(
            contrat_id=self.contrat.id, code=code, mois=mois, annee="2025",
            date_debut=debut and datetime(*debut), date_fin=fin and datetime(*fin),
            nbr_jour_by_user=jours, nbr_heure_by_user=heures,
        ))
        self.db.commit()

    def test_chaque_code_de_conge_paye_est_deduit(self):
        for rang, code in enumerate(("CONGES", "CP", "ABS_CP"), start=1):
            self._variable(code=code, jours=2)
            with self.subTest(code=code):
                solde = self._solde()
                self.assertEqual((solde.pris, solde.pris_ce_mois), (2.0 * rang, 2.0 * rang))

    def test_les_autres_absences_ne_comptent_pas(self):
        for code in ("MALADIE", "MAT", "CONG_PARENTAL", "SANS_SOLDE", "CSS"):
            self._variable(code=code, jours=5)
        self.assertEqual(self._solde().pris, 0.0)

    def test_dates_ou_heures_a_defaut_de_jours(self):
        self._variable(debut=(2025, 6, 2), fin=(2025, 6, 4))
        self.assertEqual(self._solde().pris, 3.0)
        self._variable(heures=16)
        self.assertEqual(self._solde().pris, 5.0)

    def test_conge_aussi_sur_la_fiche_compte_une_fois(self):
        self._conges(date(2025, 6, 2), date(2025, 6, 5))
        self._variable(debut=(2025, 6, 2), fin=(2025, 6, 5), jours=4)
        self.assertEqual(self._solde().pris, 4.0)
        # Saisie qui déborde de deux jours sur la fiche
        self._variable(debut=(2025, 6, 4), fin=(2025, 6, 7), jours=4)
        self.assertEqual(self._solde().pris, 6.0)

    def test_un_mois_futur_ne_compte_pas_encore(self):
        self._variable(jours=5, mois=7)
        self.assertEqual(self._solde(mois=6).pris, 0.0)
        self.assertEqual(self._solde(mois=7).pris, 5.0)



if __name__ == "__main__":
    unittest.main()
