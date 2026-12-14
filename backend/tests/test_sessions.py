"""Sessions : jeton d'accès court, jeton de rafraîchissement en cookie httpOnly.

Couvre l'ouverture de session, la rotation à usage unique, la détection de
rejeu, la déconnexion et la révocation au changement de mot de passe.
"""
import unittest
from datetime import timedelta
from unittest import mock

import jwt
from fastapi.testclient import TestClient

from tests import base  # noqa: F401 - configure l'environnement de test
from tests.base import API, DEFAULT_PASSWORD, SessionLocal, app, make_user, reset_database

from app.config import settings
from app.services import stockage
from app.services.security import create_access_token

COOKIE = settings.REFRESH_COOKIE_NAME


class SessionsTests(unittest.TestCase):
    def setUp(self):
        reset_database()
        db = SessionLocal()
        self.user = make_user(db, "session@exemple.ci")
        db.close()
        # HTTPS : le cookie est Secure, un client HTTP ne le renverrait pas.
        self.client = TestClient(app, base_url="https://testserver")

    def _connexion(self, client=None):
        client = client or self.client
        r = client.post(f"{API}/auth/login", json={"email": "session@exemple.ci", "password": DEFAULT_PASSWORD})
        self.assertEqual(r.status_code, 200, r.text)
        return r

    def _me(self, jeton, client=None):
        return (client or self.client).get(f"{API}/auth/me", headers={"Authorization": f"Bearer {jeton}"})

    def test_connexion_pose_un_cookie_httponly_et_un_jeton_court(self):
        r = self._connexion()
        entete = r.headers["set-cookie"]
        self.assertIn(f"{COOKIE}=", entete)
        for attribut in ("HttpOnly", "Secure", "SameSite=strict", f"Path={settings.REFRESH_COOKIE_PATH}"):
            self.assertIn(attribut.lower(), entete.lower())
        corps = r.json()
        self.assertEqual(corps["expires_in"], settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60)
        self.assertNotIn("refresh_token", corps)
        charge = jwt.decode(corps["access_token"], options={"verify_signature": False})
        self.assertEqual(charge["typ"], "access")
        self.assertTrue(charge["jti"])
        self.assertEqual(self._me(corps["access_token"]).status_code, 200)

    def test_rafraichissement_renouvelle_les_deux_jetons(self):
        acces = self._connexion().json()["access_token"]
        ancien_cookie = self.client.cookies.get(COOKIE)

        r = self.client.post(f"{API}/auth/refresh")
        self.assertEqual(r.status_code, 200, r.text)
        self.assertNotEqual(r.json()["access_token"], acces)
        self.assertEqual(r.json()["user"]["email"], "session@exemple.ci")
        self.assertNotEqual(self.client.cookies.get(COOKIE), ancien_cookie)
        self.assertEqual(self._me(r.json()["access_token"]).status_code, 200)

    def test_onglets_simultanes_toleres_pendant_le_delai_de_grace(self):
        self._connexion()
        commun = self.client.cookies.get(COOKIE)
        onglet_b = TestClient(app, base_url="https://testserver")
        self.assertEqual(self.client.post(f"{API}/auth/refresh").status_code, 200)
        # Le second onglet présente le même cookie, déjà échangé, juste après.
        r = onglet_b.post(f"{API}/auth/refresh", json={"refresh_token": commun})
        self.assertEqual(r.status_code, 200, r.text)
        # Les deux sessions restent utilisables.
        self.assertEqual(self.client.post(f"{API}/auth/refresh").status_code, 200)
        self.assertEqual(onglet_b.post(f"{API}/auth/refresh").status_code, 200)

    def test_jeton_rejoue_revoque_toute_la_famille(self):
        delai, settings.REFRESH_REUSE_GRACE_SECONDS = settings.REFRESH_REUSE_GRACE_SECONDS, -1
        self.addCleanup(setattr, settings, "REFRESH_REUSE_GRACE_SECONDS", delai)
        self._connexion()
        vole = self.client.cookies.get(COOKIE)
        self.assertEqual(self.client.post(f"{API}/auth/refresh").status_code, 200)
        legitime = self.client.cookies.get(COOKIE)

        # L'attaquant rejoue l'ancien jeton (client sans cookie) : refusé…
        attaquant = TestClient(app, base_url="https://testserver")
        r = attaquant.post(f"{API}/auth/refresh", json={"refresh_token": vole})
        self.assertEqual(r.status_code, 401)
        # … et la session légitime issue de la même connexion est fermée aussi.
        r = attaquant.post(f"{API}/auth/refresh", json={"refresh_token": legitime})
        self.assertEqual(r.status_code, 401)

    def test_rafraichissement_sans_cookie_refuse(self):
        r = self.client.post(f"{API}/auth/refresh")
        self.assertEqual(r.status_code, 401)

    def test_deconnexion_non_annulee_par_le_delai_de_grace(self):
        acces = self._connexion().json()["access_token"]
        ancien = self.client.cookies.get(COOKIE)
        self.assertEqual(self.client.post(f"{API}/auth/refresh").status_code, 200)
        self.client.post(f"{API}/auth/logout", headers={"Authorization": f"Bearer {acces}"})
        autre = TestClient(app, base_url="https://testserver")
        self.assertEqual(autre.post(f"{API}/auth/refresh", json={"refresh_token": ancien}).status_code, 401)

    def test_deconnexion_revoque_acces_et_rafraichissement(self):
        acces = self._connexion().json()["access_token"]
        r = self.client.post(f"{API}/auth/logout", headers={"Authorization": f"Bearer {acces}"})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(self._me(acces).status_code, 401)
        self.assertEqual(self.client.post(f"{API}/auth/refresh").status_code, 401)

    def test_changement_de_mot_de_passe_ferme_les_autres_sessions(self):
        autre_appareil = TestClient(app, base_url="https://testserver")
        self._connexion(autre_appareil)
        acces = self._connexion().json()["access_token"]

        r = self.client.post(
            f"{API}/auth/change-password",
            json={"old_password": DEFAULT_PASSWORD, "new_password": "Nouveau!Secret42"},
            headers={"Authorization": f"Bearer {acces}"},
        )
        self.assertEqual(r.status_code, 200, r.text)
        self.assertIn("access_token", r.json())
        self.assertEqual(autre_appareil.post(f"{API}/auth/refresh").status_code, 401)
        self.assertEqual(self.client.post(f"{API}/auth/refresh").status_code, 200)

    def test_compte_desactive_ne_peut_plus_rafraichir(self):
        self._connexion()
        db = SessionLocal()
        db.query(type(self.user)).filter_by(id=self.user.id).update({"is_active": False})
        db.commit()
        db.close()
        self.assertEqual(self.client.post(f"{API}/auth/refresh").status_code, 401)

    def test_jeton_sans_type_access_refuse(self):
        jeton = jwt.encode({"sub": self.user.supabase_uid, "exp": 9_999_999_999}, settings.JWT_SECRET, algorithm="HS256")
        self.assertEqual(self._me(jeton).status_code, 401)

    def test_jeton_expire_refuse(self):
        jeton = create_access_token({"sub": self.user.supabase_uid}, expires_delta=timedelta(seconds=-1))
        self.assertEqual(self._me(jeton).status_code, 401)


class PrefixeRedisTests(unittest.TestCase):
    """Redis mutualisé : les clés de deux cabinets ne doivent pas se mélanger."""

    def test_prefixe_derive_du_nom_de_base_quand_il_est_vide(self):
        with mock.patch.object(settings, "REDIS_PREFIXE", ""), \
                mock.patch.object(settings, "DATABASE_URL", "postgresql://u:p@postgres:5432/cabinet_alpha"):
            self.assertEqual(stockage.prefixe_redis(), "payohada:cabinet_alpha:")
            self.assertEqual(stockage.cle("refresh", "jeton"), "payohada:cabinet_alpha:refresh:jeton")

        with mock.patch.object(settings, "REDIS_PREFIXE", ""), \
                mock.patch.object(settings, "DATABASE_URL", "postgresql://u:p@postgres:5432/cabinet_beta"):
            self.assertEqual(stockage.prefixe_redis(), "payohada:cabinet_beta:")

    def test_prefixe_explicite_prioritaire_et_normalise(self):
        with mock.patch.object(settings, "REDIS_PREFIXE", "payohada:perso"), \
                mock.patch.object(settings, "DATABASE_URL", "postgresql://u:p@postgres:5432/cabinet_alpha"):
            self.assertEqual(stockage.prefixe_redis(), "payohada:perso:")
            self.assertEqual(stockage.cle("famille", "x"), "payohada:perso:famille:x")

    def test_sqlite_garde_le_prefixe_historique(self):
        with mock.patch.object(settings, "REDIS_PREFIXE", ""), \
                mock.patch.object(settings, "DATABASE_URL", "sqlite:///./paie.db"):
            self.assertEqual(stockage.prefixe_redis(), "payohada:")


if __name__ == "__main__":
    unittest.main()
