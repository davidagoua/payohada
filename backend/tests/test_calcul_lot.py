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
        self.assertEqual(r.status_code, 202, r.text)
        tache = r.json()
        self.assertEqual((tache["statut"], tache["progression"], tache["total"]), ("terminee", 4, 4))
        self.assertEqual((tache["resultat"]["total_calcules"], tache["resultat"]["total_erreurs"]), (4, 0))
        self.assertEqual(
            sorted(b.contrat_id for b in self.db.query(M.BulletinPaie)), sorted(c.id for c in self.contrats),
        )

    def test_moteur_indisponible_rien_n_est_ecrit(self):
        with mock.patch.object(payroll, "appeler", side_effect=MoteurIndisponible("arrêté")):
            r = client.post(self._url(), params={"mois": 6, "annee": 2025}, headers=auth_headers(self.t["user"]))
        self.assertEqual(r.status_code, 202, r.text)
        self.assertEqual(r.json()["statut"], "echouee")
        self.assertIn("moteur de paie est indisponible", r.json()["erreur"])
        self.assertEqual(self.db.query(M.BulletinPaie).count(), 0)

    def test_calcul_unitaire_moteur_indisponible_503(self):
        # Ni 400 (erreur de saisie) ni bulletin écrit : 503, compté par les alertes.
        with mock.patch.object(payroll, "appeler", side_effect=MoteurIndisponible("arrêté")):
            r = client.post(f"{API}/bulletins/calculer", headers=auth_headers(self.t["user"]),
                            json={"contrat_id": self.contrats[0].id, "mois": 6, "annee": 2025})
        self.assertEqual(r.status_code, 503, r.text)
        self.assertEqual(self.db.query(M.BulletinPaie).count(), 0)

    def test_selection_avec_commentaire_et_erreurs_detaillees(self):
        valide = calculate_payslip(self.db, self.contrats[1].id, 6, 2025)
        valide.statut = "valide"
        self.db.commit()
        r = client.post(
            f"{API}/bulletins/calculer-selection", headers=auth_headers(self.t["user"]),
            json={"contrat_ids": [c.id for c in self.contrats], "mois": 6, "annee": 2025, "commentaire": "Lot"},
        )
        self.assertEqual(r.status_code, 202, r.text)
        resultat = r.json()["resultat"]
        self.assertEqual((resultat["total_calcules"], resultat["total_erreurs"]), (3, 1))
        erreur = resultat["erreurs"][0]
        self.assertEqual((erreur["contrat_id"], erreur["matricule"]), (self.contrats[1].id, "L001"))
        self.assertIn("validé", erreur["message"])
        commentaires = {b.contrat_id: b.commentaire for b in self.db.query(M.BulletinPaie)}
        self.assertEqual(commentaires[self.contrats[0].id], "Lot")
        self.assertIsNone(commentaires[self.contrats[1].id])

    def test_selection_refusee_si_un_contrat_est_hors_de_portee(self):
        autre = make_tenant(self.db, "lot-autre")
        r = client.post(
            f"{API}/bulletins/calculer-selection", headers=auth_headers(self.t["user"]),
            json={"contrat_ids": [self.contrats[0].id, autre["contrat"].id], "mois": 6, "annee": 2025},
        )
        self.assertEqual(r.status_code, 403, r.text)
        self.assertEqual(self.db.query(M.Tache).count(), 0)

    def test_recalcul_remplace_les_lignes_sans_doublon(self):
        premiers = calculer_bulletins(self.db, [(c.id, 6, 2025, 0.0) for c in self.contrats])
        lignes = self.db.query(M.LigneBulletinPaie).count()
        seconds = calculer_bulletins(self.db, [(c.id, 6, 2025, 0.0) for c in self.contrats])
        self.assertEqual([b.id for b in premiers], [b.id for b in seconds])
        self.assertEqual(self.db.query(M.LigneBulletinPaie).count(), lignes)
        self.assertEqual(self.db.query(M.VariableBulletin).count(), 4 * len(self.contrats))

    def test_plusieurs_periodes_dans_un_lot(self):
        c = self.contrats[0]
        issues = calculer_bulletins(self.db, [(c.id, 5, 2025, 0.0), (c.id, 6, 2025, 0.0)])
        self.assertEqual([(b.mois, b.annee) for b in issues], [(5, 2025), (6, 2025)])

    def test_nombre_de_requetes_independant_du_nombre_de_contrats(self):
        """Lecture et écriture groupées : pas de requêtes par bulletin."""
        from sqlalchemy import event

        from tests.base import engine

        def compter(ids):
            n = {"requetes": 0}
            ecoute = lambda *a, **k: n.__setitem__("requetes", n["requetes"] + 1)  # noqa: E731
            event.listen(engine, "before_cursor_execute", ecoute)
            try:
                calculer_bulletins(self.db, [(cid, 6, 2025, 0.0) for cid in ids])
            finally:
                event.remove(engine, "before_cursor_execute", ecoute)
            return n["requetes"]

        tous = [c.id for c in self.contrats]
        compter(tous)  # premier calcul : création des bulletins
        self.assertEqual(compter(tous[:1]), compter(tous))


if __name__ == "__main__":
    unittest.main()
