"""Tâches de fond : routes de suivi, envoi d'e-mails en lot, file PostgreSQL et worker."""
import threading
import time
import unittest
from datetime import datetime, timedelta, timezone
from unittest import mock

from tests import base  # noqa: F401 - configure l'environnement de test
from tests.base import (
    API, DATABASE_URL_TESTS, SessionLocal, auth_headers, client, make_tenant, make_user, reset_database,
)

from app import taches
from app.config import settings
from app.models import models as M
from app.services.fichiers import cle_cabinet, stockage
from app.services.payroll import calculate_payslip


class SuiviTachesTests(unittest.TestCase):
    def setUp(self):
        smtp = mock.patch.object(settings, "SMTP_HOST", "smtp.exemple.ci")
        smtp.start()
        self.addCleanup(smtp.stop)
        reset_database()
        self.db = SessionLocal()
        self.t = make_tenant(self.db, "taches")
        self.entetes = auth_headers(self.t["user"])
        self.bulletin = calculate_payslip(self.db, self.t["contrat"].id, 6, 2025)

    def tearDown(self):
        self.db.close()

    def _envoyer(self, ids, destinataire="employe", utilisateur=None):
        return client.post(
            f"{API}/bulletins/envoyer-lot", headers=auth_headers(utilisateur or self.t["user"]),
            json={"bulletin_ids": ids, "destinataire": destinataire},
        )

    def test_envoi_en_lot_rapporte_chaque_echec(self):
        self.t["salarie"].email = "salarie@exemple.ci"
        self.db.commit()
        with mock.patch("app.services.envoi_bulletins.send_email", return_value=(True, "ok")) as envoi:
            r = self._envoyer([self.bulletin.id])
        self.assertEqual(r.status_code, 202, r.text)
        resultat = r.json()["resultat"]
        self.assertEqual((resultat["envoyes"], resultat["total_erreurs"]), (1, 0))
        self.assertEqual(envoi.call_args.args[0], "salarie@exemple.ci")

        self.t["salarie"].email = None
        self.db.commit()
        with mock.patch("app.services.envoi_bulletins.send_email", return_value=(True, "ok")) as envoi:
            resultat = self._envoyer([self.bulletin.id]).json()["resultat"]
        envoi.assert_not_called()
        self.assertEqual((resultat["envoyes"], resultat["total_erreurs"]), (0, 1))
        self.assertIn("pas d'adresse email", resultat["erreurs"][0]["message"])

    def test_envoi_smtp_en_echec_n_arrete_pas_le_lot(self):
        self.t["salarie"].email = "salarie@exemple.ci"
        self.db.commit()
        with mock.patch("app.services.envoi_bulletins.send_email", return_value=(False, "SMTP HS")):
            resultat = self._envoyer([self.bulletin.id, self.bulletin.id], "gestionnaire").json()["resultat"]
        # Doublon ignoré, échec SMTP rapporté.
        self.assertEqual((resultat["total"], resultat["total_erreurs"]), (1, 1))
        self.assertIn("SMTP HS", resultat["erreurs"][0]["message"])

    def test_envoi_sans_smtp_echoue_d_emblee(self):
        with mock.patch.object(settings, "SMTP_HOST", ""), \
                mock.patch("app.services.envoi_bulletins.piece_jointe_bulletin") as pdf:
            tache = self._envoyer([self.bulletin.id]).json()
        pdf.assert_not_called()
        self.assertEqual(tache["statut"], "echouee")
        self.assertIn("SMTP_HOST", tache["erreur"])

    def test_envoi_en_lot_interdit_a_un_client(self):
        client_user = make_user(self.db, "client-taches@exemple.ci", role="client", dossier_id=self.t["dossier"].id)
        self.assertEqual(self._envoyer([self.bulletin.id], utilisateur=client_user).status_code, 403)

    def test_liste_des_taches_de_l_utilisateur(self):
        with mock.patch("app.services.envoi_bulletins.send_email", return_value=(True, "ok")):
            tache = self._envoyer([self.bulletin.id], "gestionnaire").json()
        mes_taches = client.get(f"{API}/taches", headers=self.entetes).json()
        self.assertEqual([t["id"] for t in mes_taches], [tache["id"]])
        self.assertEqual(client.get(f"{API}/taches", params={"actives": True}, headers=self.entetes).json(), [])
        autre = make_tenant(self.db, "taches-autre")
        self.assertEqual(client.get(f"{API}/taches", headers=auth_headers(autre["user"])).json(), [])
        self.assertEqual(client.get(f"{API}/taches/inconnue", headers=self.entetes).status_code, 404)

    def test_pas_de_fichier_pour_une_tache_sans_fichier(self):
        with mock.patch("app.services.envoi_bulletins.send_email", return_value=(True, "ok")):
            tache = self._envoyer([self.bulletin.id], "gestionnaire").json()
        r = client.get(f"{API}/taches/{tache['id']}/fichier", headers=self.entetes)
        self.assertEqual(r.status_code, 404)


@unittest.skipUnless(DATABASE_URL_TESTS, "nécessite PostgreSQL (DATABASE_URL_TESTS)")
class FilePostgresTests(unittest.TestCase):
    """Mode « file » : réservation SKIP LOCKED, reprise et purge, worker."""

    def setUp(self):
        reset_database()
        self.db = SessionLocal()
        self.t = make_tenant(self.db, "file")
        patch = mock.patch.object(settings, "TACHES_EXECUTION", "file")
        patch.start()
        self.addCleanup(patch.stop)

    def tearDown(self):
        self.db.close()

    def _soumettre(self, n=1):
        return [
            taches.soumettre(
                self.db, type_tache="calcul_paie", libelle="Calcul", utilisateur_id=self.t["user"].id,
                parametres={"contrat_ids": [self.t["contrat"].id], "mois": 6, "annee": 2025},
            ).id
            for _ in range(n)
        ]

    def test_la_tache_attend_le_worker(self):
        (tache_id,) = self._soumettre()
        self.assertEqual(self.db.get(M.Tache, tache_id).statut, "en_attente")
        self.assertEqual(self.db.query(M.BulletinPaie).count(), 0)
        self.assertEqual(taches.reserver(), tache_id)
        self.assertIsNone(taches.reserver())
        taches.executer(tache_id)
        self.db.expire_all()
        tache = self.db.get(M.Tache, tache_id)
        self.assertEqual((tache.statut, tache.tentatives, tache.progression), ("terminee", 1, 1))
        self.assertEqual(self.db.query(M.BulletinPaie).count(), 1)

    def test_reservations_concurrentes_sans_doublon(self):
        ids = set(self._soumettre(40))
        reservees, verrou = [], threading.Lock()

        def reserver_tout():
            while (tache_id := taches.reserver()) is not None:
                with verrou:
                    reservees.append(tache_id)

        fils = [threading.Thread(target=reserver_tout) for _ in range(6)]
        for f in fils:
            f.start()
        for f in fils:
            f.join()
        self.assertEqual(sorted(reservees), sorted(ids))

    def test_tache_interrompue_declaree_en_echec(self):
        (tache_id,) = self._soumettre()
        taches.reserver()
        self.db.query(M.Tache).update({"battement_le": datetime.now(timezone.utc) - timedelta(minutes=10)})
        self.db.commit()
        self.assertEqual(taches.recuperer_interrompues(), 1)
        self.db.expire_all()
        tache = self.db.get(M.Tache, tache_id)
        self.assertEqual(tache.statut, "echouee")
        self.assertIn("interrompu", tache.erreur)
        taches.executer(tache_id)  # une tâche finie n'est jamais rejouée
        self.assertEqual(self.db.query(M.BulletinPaie).count(), 0)

    def test_purge_des_taches_anciennes_et_de_leurs_fichiers(self):
        ancienne, recente = self._soumettre(2)
        cle = cle_cabinet(self.t["user"].id, "exports", f"{ancienne}.pdf")
        stockage().deposer(cle, b"%PDF-")
        self.db.query(M.Tache).filter(M.Tache.id == ancienne).update({
            "statut": "terminee", "fichier_cle": cle,
            "fin_le": datetime.now(timezone.utc) - timedelta(days=settings.TACHES_RETENTION_JOURS + 1),
        })
        self.db.commit()
        self.assertEqual(taches.purger(), 1)
        self.assertFalse(stockage().existe(cle))
        self.assertEqual([t.id for t in self.db.query(M.Tache)], [recente])

    def test_worker_execute_la_file(self):
        from app.taches.worker import Worker

        ids = self._soumettre(3)
        worker = Worker(parallelisme=2)
        with mock.patch("app.taches.worker.ATTENTE_FILE_VIDE", 0.05):
            fil = threading.Thread(target=worker.lancer)
            fil.start()
            try:
                limite = time.monotonic() + 30
                while time.monotonic() < limite:
                    self.db.expire_all()
                    statuts = {t.statut for t in self.db.query(M.Tache)}
                    if statuts == {"terminee"}:
                        break
                    time.sleep(0.1)
            finally:
                worker.arret.set()
                fil.join(timeout=30)
        self.assertFalse(fil.is_alive())
        self.assertEqual({self.db.get(M.Tache, i).statut for i in ids}, {"terminee"})


if __name__ == "__main__":
    unittest.main()
