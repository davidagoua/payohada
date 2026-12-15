"""Observabilité : métriques Prometheus et filtrage des événements Bugsink."""
import unittest
import uuid
from datetime import datetime, timedelta, timezone
from unittest import mock

from tests import base  # noqa: F401 - configure l'environnement de test
from tests.base import SessionLocal, auth_headers, client, make_tenant, reset_database

from app import observabilite
from app.config import settings
from app.models import models as M

CLE = "cle-de-service-des-tests-0123456789abcdef"


def _valeurs(texte: str, nom: str) -> dict[str, float]:
    """Séries `nom{...} valeur` du texte d'exposition, indexées par leurs étiquettes."""
    series = {}
    for ligne in texte.splitlines():
        if ligne.startswith(nom + "{") or ligne.startswith(nom + " "):
            cle, _, valeur = ligne.rpartition(" ")
            series[cle[len(nom):]] = float(valeur)
    return series


class MetriquesTests(unittest.TestCase):
    def setUp(self):
        reset_database()
        self.db = SessionLocal()
        self.addCleanup(self.db.close)
        p = mock.patch.object(settings, "INTERNAL_SERVICE_KEY", CLE)
        p.start()
        self.addCleanup(p.stop)
        # Les sondes réseau (moteur, Redis, S3) ne concernent pas ces tests.
        s = mock.patch.object(observabilite, "_sondes", return_value={"moteur_paie": True, "redis": True, "fichiers": False})
        s.start()
        self.addCleanup(s.stop)

    def _metriques(self, **entetes) -> str:
        r = client.get("/api/v1/internal/metriques", headers=entetes or {"Authorization": f"Bearer {CLE}"})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertTrue(r.headers["content-type"].startswith("text/plain"))
        return r.text

    def test_cle_requise(self):
        self.assertEqual(client.get("/api/v1/internal/metriques").status_code, 401)
        self.assertEqual(
            client.get("/api/v1/internal/metriques", headers={"Authorization": "Bearer faux"}).status_code, 401
        )
        self._metriques(**{"X-Service-Key": CLE})
        with mock.patch.object(settings, "INTERNAL_SERVICE_KEY", ""):
            self.assertEqual(client.get("/api/v1/internal/metriques").status_code, 404)

    def test_requetes_http_par_gabarit_de_route(self):
        t = make_tenant(self.db, "metriques")
        avant = _valeurs(self._metriques(), "payohada_http_requetes_total")
        client.get(f"/api/v1/salaries/{t['salarie'].id}", headers=auth_headers(t["user"]))
        client.get("/api/v1/salaries/999999", headers=auth_headers(t["user"]))
        client.get("/api/v1/chemin-inconnu")
        apres = _valeurs(self._metriques(), "payohada_http_requetes_total")

        def delta(fragment):
            return sum(v - avant.get(k, 0) for k, v in apres.items() if fragment in k)

        self.assertEqual(delta('route="/api/v1/salaries/{salarie_id}",statut="200"'), 1)
        self.assertEqual(delta('route="/api/v1/salaries/{salarie_id}",statut="404"'), 1)
        self.assertEqual(delta('route="non_routee"'), 1)
        # Jamais l'identifiant réel dans une étiquette.
        self.assertFalse(any(f'/salaries/{t["salarie"].id}"' in k or '/salaries/999999"' in k for k in apres))

    def test_etat_des_taches_et_composants(self):
        t = make_tenant(self.db, "taches")
        maintenant = datetime.now(timezone.utc)
        for statut, type_, cree, debut, fin in (
            ("en_attente", "calcul", maintenant - timedelta(minutes=5), None, None),
            ("en_attente", "calcul", maintenant - timedelta(minutes=1), None, None),
            ("echouee", "envoi", maintenant - timedelta(minutes=30), maintenant - timedelta(minutes=30), maintenant - timedelta(minutes=29)),
            ("echouee", "envoi", maintenant - timedelta(hours=3), maintenant - timedelta(hours=3), maintenant - timedelta(hours=3)),
            ("terminee", "calcul", maintenant - timedelta(minutes=20), maintenant - timedelta(minutes=20), maintenant - timedelta(minutes=20) + timedelta(seconds=10)),
            ("terminee", "calcul", maintenant - timedelta(minutes=10), maintenant - timedelta(minutes=10), maintenant - timedelta(minutes=10) + timedelta(seconds=30)),
        ):
            self.db.add(M.Tache(id=str(uuid.uuid4()), parametres={}, type=type_, libelle="essai", statut=statut, utilisateur_id=t["user"].id,
                                created_at=cree, debut_le=debut, fin_le=fin))
        self.db.commit()
        texte = self._metriques()
        self.assertEqual(_valeurs(texte, "payohada_taches")['{statut="en_attente"}'], 2)
        self.assertEqual(_valeurs(texte, "payohada_taches")['{statut="echouee"}'], 2)
        self.assertGreaterEqual(_valeurs(texte, "payohada_taches_attente_max_secondes")[""], 290)
        self.assertEqual(_valeurs(texte, "payohada_taches_echouees_1h"), {'{type="envoi"}': 1})
        self.assertAlmostEqual(_valeurs(texte, "payohada_taches_duree_moyenne_1h_secondes")['{type="calcul"}'], 20, delta=1)
        composants = _valeurs(texte, "payohada_composant_disponible")
        self.assertEqual(composants['{composant="base"}'], 1)
        self.assertEqual(composants['{composant="fichiers"}'], 0)
        self.assertEqual(len(_valeurs(texte, "payohada_info")), 1)

    def test_appels_au_moteur(self):
        avant = _valeurs(self._metriques(), "payohada_moteur_appels_total")
        from app.moteur import client as moteur

        with mock.patch.object(moteur, "_obtenir_stub") as stub:
            stub.return_value.Essai.return_value = "ok"
            moteur.appeler("Essai", object())
        apres = _valeurs(self._metriques(), "payohada_moteur_appels_total")
        cle = '{methode="Essai",resultat="ok"}'
        self.assertEqual(apres[cle] - avant.get(cle, 0), 1)


class BugsinkTests(unittest.TestCase):
    def test_evenement_nettoye(self):
        evenement = {
            "request": {
                "url": "https://api/x",
                "data": {"salaire": 300000},
                "cookies": {"refresh": "secret"},
                "query_string": "email=a@b.ci",
                "headers": {"Authorization": "Bearer x", "X-Service-Key": "k", "User-Agent": "ua"},
            },
            "user": {"email": "a@b.ci"},
        }
        nettoye = observabilite._nettoyer(evenement, {})
        self.assertEqual(nettoye["request"], {"url": "https://api/x", "headers": {"User-Agent": "ua"}})
        self.assertNotIn("user", nettoye)

    def test_inactif_sans_dsn(self):
        with mock.patch.object(settings, "BUGSINK_DSN", None):
            self.assertFalse(observabilite.initialiser_bugsink("api"))

    def test_initialisation_avec_dsn(self):
        with mock.patch.object(settings, "BUGSINK_DSN", "https://cle@bugsink.exemple.ci/1"), \
             mock.patch("sentry_sdk.init") as init, mock.patch("sentry_sdk.set_tag") as tag:
            self.assertTrue(observabilite.initialiser_bugsink("worker"))
        options = init.call_args.kwargs
        self.assertFalse(options["send_default_pii"])
        self.assertEqual(options["max_request_body_size"], "never")
        self.assertIs(options["before_send"], observabilite._nettoyer)
        tag.assert_any_call("composant", "worker")

    def test_nom_instance(self):
        with mock.patch.object(settings, "INSTANCE_NOM", ""), \
             mock.patch.object(settings, "DATABASE_URL", "postgresql://u:p@h:5432/cab_alpha"):
            self.assertEqual(observabilite.nom_instance(), "cab_alpha")
        with mock.patch.object(settings, "INSTANCE_NOM", "alpha"):
            self.assertEqual(observabilite.nom_instance(), "alpha")


if __name__ == "__main__":
    unittest.main()
