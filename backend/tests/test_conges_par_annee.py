"""Cumuls de congés du bulletin : report de l'année passée et année en cours."""
import unittest
from datetime import date
from io import BytesIO

from pypdf import PdfReader

from tests.base import SessionLocal, make_tenant, reset_database

from app.models import models as M
from app.services.bulletin_cumuls import compute_bulletin_cumuls
from app.services.bulletin_saari import construire_html_saari, generer_pdf_saari
from app.services.conges import CongesPeriode, solde_conges
from app.services.payroll import calculate_payslip


class CongesParAnneeTests(unittest.TestCase):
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


if __name__ == "__main__":
    unittest.main()
