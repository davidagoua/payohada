"""Assistant : relais authentifié vers n8n (le navigateur n'en connaît plus l'URL)."""
import json
import unittest
from unittest import mock

import httpx

from tests import base  # noqa: F401 - configure l'environnement de test
from tests.base import SessionLocal, auth_headers, client, make_user, reset_database

from app.config import settings
from app.routers import assistant as module_assistant
from app.services.rate_limit import reinitialiser_tous_les_limiteurs

WEBHOOK = "https://n8n.exemple.ci/webhook/assistant"


class FauxN8n:
    """Transport httpx qui joue le webhook et mémorise les requêtes reçues."""

    def __init__(self, statut=200, lignes=None):
        self.statut = statut
        self.lignes = lignes if lignes is not None else [
            {"type": "begin"}, {"type": "item", "content": "Bon"}, {"type": "item", "content": "jour"}, {"type": "end"},
        ]
        self.requetes = []

    def __call__(self, requete: httpx.Request) -> httpx.Response:
        self.requetes.append(requete)
        corps = "".join(json.dumps(l) + "\n" for l in self.lignes).encode()
        return httpx.Response(self.statut, stream=httpx.ByteStream(corps), headers={"content-type": "application/x-ndjson"})


class AssistantTests(unittest.TestCase):
    def setUp(self):
        reset_database()
        reinitialiser_tous_les_limiteurs()
        self.addCleanup(reinitialiser_tous_les_limiteurs)
        self.db = SessionLocal()
        self.addCleanup(self.db.close)
        self.user = make_user(self.db, "assistant@exemple.ci", role="cabinet")
        self.autre = make_user(self.db, "autre@exemple.ci", role="cabinet")
        self.n8n = FauxN8n()
        vrai_client = httpx.AsyncClient
        self.patches = [
            mock.patch.object(settings, "ASSISTANT_WEBHOOK_URL", WEBHOOK),
            mock.patch.object(settings, "ASSISTANT_WEBHOOK_SECRET", "secret-n8n"),
            mock.patch.object(
                module_assistant.httpx, "AsyncClient",
                lambda **kw: vrai_client(transport=httpx.MockTransport(self.n8n), **kw),
            ),
        ]
        for p in self.patches:
            p.start()
            self.addCleanup(p.stop)

    def _envoyer(self, user=None, **corps):
        corps = {"message": "Bonjour", "conversation": "conv_1", **corps}
        return client.post("/api/v1/assistant/messages", json=corps, headers=auth_headers(user or self.user))

    def test_authentification_requise(self):
        r = client.post("/api/v1/assistant/messages", json={"message": "x", "conversation": "c"})
        self.assertIn(r.status_code, (401, 403))
        self.assertEqual(self.n8n.requetes, [])

    def test_relaie_le_flux_et_cloisonne_la_conversation(self):
        r = self._envoyer()
        self.assertEqual(r.status_code, 200, r.text)
        contenus = [json.loads(l).get("content", "") for l in r.text.splitlines() if l]
        self.assertEqual("".join(contenus), "Bonjour")
        envoye = json.loads(self.n8n.requetes[0].content)
        self.assertEqual(envoye["chatInput"], "Bonjour")
        self.assertEqual(envoye["sessionId"], f"u{self.user.id}_conv_1")
        self.assertEqual(self.n8n.requetes[0].headers["X-Payohada-Secret"], "secret-n8n")
        self._envoyer(user=self.autre)
        self.assertEqual(json.loads(self.n8n.requetes[1].content)["sessionId"], f"u{self.autre.id}_conv_1")

    def test_etat(self):
        r = client.get("/api/v1/assistant/etat", headers=auth_headers(self.user))
        self.assertEqual(r.json(), {"disponible": True})
        with mock.patch.object(settings, "ASSISTANT_WEBHOOK_URL", ""):
            self.assertEqual(client.get("/api/v1/assistant/etat", headers=auth_headers(self.user)).json(), {"disponible": False})
            self.assertEqual(self._envoyer().status_code, 503)

    def test_validation(self):
        self.assertEqual(self._envoyer(message="").status_code, 422)
        self.assertEqual(self._envoyer(message="x" * 4001).status_code, 422)
        self.assertEqual(self._envoyer(conversation="../autre").status_code, 422)
        self.assertEqual(self.n8n.requetes, [])

    def test_erreur_du_webhook(self):
        self.n8n.statut = 500
        r = self._envoyer()
        self.assertEqual(r.status_code, 502)
        self.assertNotIn("n8n.exemple.ci", r.text)

    def test_quota_par_compte(self):
        with mock.patch.object(module_assistant.assistant_minute_limiter, "max_attempts", 2):
            self.assertEqual(self._envoyer().status_code, 200)
            self.assertEqual(self._envoyer().status_code, 200)
            r = self._envoyer()
            self.assertEqual(r.status_code, 429)
            self.assertIn("assistant", r.json()["detail"])
            self.assertEqual(self._envoyer(user=self.autre).status_code, 200)


if __name__ == "__main__":
    unittest.main()
