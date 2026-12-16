"""Un recalcul ne doit retenir l'acompte validé qu'une seule fois.

La ligne ACOMPTE réunit la part saisie à la main et les demandes validées. La
renvoyer comme montant saisi ajoutait les demandes validées à chaque recalcul.
"""
import unittest
from datetime import date

from tests.base import API, SessionLocal, auth_headers, client, make_tenant, reset_database

from app.models import models as M
from app.routers.salaries_hr import auto_recalculate_payslips
from app.services.payroll import calculate_payslip


class AcompteBase(unittest.TestCase):
    def setUp(self):
        reset_database()
        self.db = SessionLocal()
        self.t = make_tenant(self.db, "cabinet-acompte")
        self.contrat = self.t["contrat"]

    def tearDown(self):
        self.db.close()

    def _valider_demande(self, montant=50_000.0):
        self.db.add(M.DemandeAcompte(
            salarie_id=self.contrat.salarie_id, mois=6, annee="2025",
            montant=montant, statut="validee",
        ))
        self.db.commit()

    def _calculer(self, acompte=0.0):
        return calculate_payslip(self.db, self.contrat.id, 6, 2025, acompte=acompte)

    def _retenu(self, bulletin):
        self.db.refresh(bulletin)
        return sum(l.montant_cs for l in bulletin.lignes if l.code == "ACOMPTE")

    def _recalcul_auto(self):
        auto_recalculate_payslips(
            self.db, self.contrat.salarie_id, date(2025, 6, 2), date(2025, 6, 3)
        )


class AcompteAuRecalculTests(AcompteBase):
    def test_recalcul_automatique_ne_double_pas_l_acompte_valide(self):
        self._valider_demande()
        bulletin = self._calculer()
        net = bulletin.net_a_payer
        for _ in range(2):
            self._recalcul_auto()
            self.assertAlmostEqual(self._retenu(bulletin), 50_000.0, places=2)
            self.assertAlmostEqual(bulletin.net_a_payer, net, places=2)

    def test_recalcul_automatique_conserve_l_acompte_saisi(self):
        self._valider_demande()
        bulletin = self._calculer(acompte=20_000.0)
        self._recalcul_auto()
        self.assertAlmostEqual(self._retenu(bulletin), 70_000.0, places=2)
        self.assertAlmostEqual(bulletin.acompte_saisi, 20_000.0, places=2)

    def test_demande_validee_apres_le_premier_calcul(self):
        bulletin = self._calculer(acompte=20_000.0)
        self._valider_demande()
        self._recalcul_auto()
        self.assertAlmostEqual(self._retenu(bulletin), 70_000.0, places=2)

    def test_recalcul_depuis_l_ecran(self):
        """L'écran renvoie `acompte_saisi` tel que l'API le lui a donné."""
        self._valider_demande()
        saisi = 20_000.0
        for _ in range(3):
            r = client.post(f"{API}/bulletins/calculer", headers=auth_headers(self.t["user"]), json={
                "contrat_id": self.contrat.id, "mois": 6, "annee": 2025, "acompte": saisi,
            })
            self.assertEqual(r.status_code, 200, r.text[:300])
            corps = r.json()
            saisi = corps["acompte_saisi"]
            self.assertEqual(saisi, 20_000.0)
            ligne = next(l for l in corps["lignes"] if l["code"] == "ACOMPTE")
            self.assertEqual(ligne["montant_cs"], 70_000.0)

    def test_bulletin_calcule_avant_le_correctif(self):
        """Sans part saisie mémorisée, elle est déduite de la ligne ACOMPTE."""
        self._valider_demande()
        bulletin = self._calculer(acompte=20_000.0)
        self.db.query(M.VariableBulletin).filter_by(code="ACOMPTE_SAISI").delete()
        self.db.commit()
        self.db.refresh(bulletin)
        self.assertAlmostEqual(bulletin.acompte_saisi, 20_000.0, places=2)


class AcompteSaisiConserveTests(AcompteBase):
    """Un calcul qui ne parle pas d'acompte garde celui déjà saisi."""

    def _poster(self, **champs):
        r = client.post(f"{API}/bulletins/calculer", headers=auth_headers(self.t["user"]), json={
            "contrat_id": self.contrat.id, "mois": 6, "annee": 2025, **champs,
        })
        self.assertEqual(r.status_code, 200, r.text[:300])
        return r.json()

    def test_calcul_en_lot_conserve_l_acompte(self):
        self._valider_demande()
        bulletin = self._calculer(acompte=20_000.0)
        net = bulletin.net_a_payer
        r = client.post(
            f"{API}/dossiers/{self.t['dossier'].id}/bulletins/calculer-lot",
            params={"mois": 6, "annee": 2025}, headers=auth_headers(self.t["user"]),
        )
        self.assertEqual(r.status_code, 202, r.text[:300])
        self.assertEqual(r.json()["resultat"]["total_erreurs"], 0)
        self.db.expire_all()
        self.assertAlmostEqual(self._retenu(bulletin), 70_000.0, places=2)
        self.assertAlmostEqual(bulletin.net_a_payer, net, places=2)

    def test_calcul_sans_acompte_precise_conserve_l_acompte(self):
        self._poster(acompte=20_000.0)
        for champs in ({}, {"acompte": None}):
            with self.subTest(champs=champs):
                self.assertEqual(self._poster(**champs)["acompte_saisi"], 20_000.0)

    def test_zero_explicite_efface_l_acompte(self):
        self._poster(acompte=20_000.0)
        corps = self._poster(acompte=0)
        self.assertEqual(corps["acompte_saisi"], 0.0)
        self.assertNotIn("ACOMPTE", {l["code"] for l in corps["lignes"]})

    def test_premier_calcul_sans_acompte(self):
        self.assertEqual(self._poster()["acompte_saisi"], 0.0)


if __name__ == "__main__":
    unittest.main()
