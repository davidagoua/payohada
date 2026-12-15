"""Routes internes de la Console (`/api/v1/internal`) et journal d'audit."""
import unittest
from unittest import mock

from tests import base  # noqa: F401 - configure l'environnement de test
from tests.base import (
    API, DEFAULT_PASSWORD, SessionLocal, auth_headers, client, make_tenant, make_user, reset_database,
)

from app.config import settings
from app.models import models as M

CLE = "cle-de-service-des-tests-0123456789abcdef"
ENTETES = {"X-Service-Key": CLE}

PROPRIETAIRE = {
    "email": "Proprio@Cabinet-Alpha.ci",
    "prenom": "Awa",
    "nom": "Koné",
    "mot_de_passe_initial": "Initial-2026!xyz",
    "cabinet_nom": "Cabinet Alpha",
    "cabinet_telephone": "0102030405",
    "cabinet_ville": "Abidjan",
    "type_cabinet": "cabinet",
}


class _AvecCle(unittest.TestCase):
    def setUp(self):
        reset_database()
        cle = mock.patch.object(settings, "INTERNAL_SERVICE_KEY", CLE)
        cle.start()
        self.addCleanup(cle.stop)
        self.db = SessionLocal()
        self.addCleanup(self.db.close)


class CleDeServiceTests(_AvecCle):
    def test_sans_cle_configuree_les_routes_n_existent_pas(self):
        with mock.patch.object(settings, "INTERNAL_SERVICE_KEY", ""):
            r = client.get(f"{API}/internal/usage", headers=ENTETES)
        self.assertEqual(r.status_code, 404)

    def test_cle_absente_ou_fausse_refusee(self):
        self.assertEqual(client.get(f"{API}/internal/usage").status_code, 401)
        r = client.get(f"{API}/internal/usage", headers={"X-Service-Key": CLE + "x"})
        self.assertEqual(r.status_code, 401)

    def test_jeton_utilisateur_ne_remplace_pas_la_cle(self):
        cabinet = make_user(self.db, "cab@exemple.ci")
        r = client.get(f"{API}/internal/usage", headers=auth_headers(cabinet))
        self.assertEqual(r.status_code, 401)

    def test_routes_absentes_de_l_openapi(self):
        with mock.patch.object(settings, "DEBUG", True):
            chemins = client.app.openapi()["paths"]
        self.assertFalse([c for c in chemins if "/internal/" in c])

    def test_alias_health(self):
        r = client.get(f"{API}/health")
        self.assertIn(r.status_code, (200, 503))
        self.assertIn("composants", r.json())


class ProprietaireTests(_AvecCle):
    def _creer(self, **modif):
        return client.post(f"{API}/internal/proprietaire", headers=ENTETES, json={**PROPRIETAIRE, **modif})

    def test_creation_puis_reprise_en_409(self):
        with mock.patch("app.services.email.send_email") as envoi:
            r = self._creer()
            self.assertEqual(r.status_code, 201, r.text)
            corps = r.json()
            self.assertEqual(corps["email"], "proprio@cabinet-alpha.ci")
            self.assertTrue(corps["must_change_password"])
            self.assertEqual(corps["proprietaire_id"], corps["id"])
            # La Console remet elle-même le mot de passe : pas d'e-mail.
            envoi.assert_not_called()

            self.assertEqual(self._creer().status_code, 409)

        compte = self.db.query(M.Utilisateur).filter_by(email="proprio@cabinet-alpha.ci").one()
        self.assertEqual(compte.role, "cabinet")
        self.assertIsNone(compte.cabinet_owner_id)
        self.assertEqual(self.db.query(M.Utilisateur).count(), 1)

    def test_le_mot_de_passe_initial_permet_de_se_connecter(self):
        self.assertEqual(self._creer().status_code, 201)
        r = client.post(f"{API}/auth/login", json={
            "email": PROPRIETAIRE["email"], "password": PROPRIETAIRE["mot_de_passe_initial"],
        })
        self.assertEqual(r.status_code, 200, r.text)

    def test_la_page_de_connexion_affiche_le_cabinet_de_l_instance(self):
        self.assertEqual(client.get(f"{API}/auth/espace").json(), {"cabinet_nom": None, "type_cabinet": None})
        self._creer()
        self.assertEqual(
            client.get(f"{API}/auth/espace").json(),
            {"cabinet_nom": PROPRIETAIRE["cabinet_nom"], "type_cabinet": "cabinet"},
        )

    def test_plus_d_inscription_publique_ni_d_espace_plateforme(self):
        r = client.post(f"{API}/auth/signup-cabinet", json={
            "prenom": "A", "nom": "B", "email": "x@exemple.ci", "password": "Secret!2026", "cabinet_nom": "X",
        })
        self.assertIn(r.status_code, (404, 405))
        self.assertEqual(client.get(f"{API}/platform/cabinets").status_code, 404)
        self.assertEqual(self.db.query(M.Utilisateur).count(), 0)

    def test_sous_domaine_des_anciennes_consoles_ignore(self):
        self.assertEqual(self._creer(sous_domaine="cabinet-alpha").status_code, 201)

    def test_un_seul_proprietaire_par_instance(self):
        self.assertEqual(self._creer().status_code, 201)
        r = self._creer(email="autre@cabinet-beta.ci")
        self.assertEqual(r.status_code, 400)

    def test_adresse_d_un_autre_compte_n_est_pas_un_succes(self):
        make_user(self.db, "proprio@cabinet-alpha.ci", role="client")
        self.assertEqual(self._creer().status_code, 400)

    def test_entreprise_cree_sa_societe(self):
        r = self._creer(type_cabinet="entreprise")
        self.assertEqual(r.status_code, 201, r.text)
        self.assertEqual(self.db.query(M.Dossier).filter_by(utilisateur_id=r.json()["id"]).count(), 1)

    def test_mot_de_passe_faible_refuse(self):
        self.assertEqual(self._creer(mot_de_passe_initial="court").status_code, 422)

    def test_creation_journalisee(self):
        r = self._creer()
        entree = self.db.query(M.JournalAudit).filter_by(action="compte.proprietaire.creer").one()
        self.assertEqual(entree.acteur, "console")
        self.assertEqual(entree.objet_id, str(r.json()["id"]))
        self.assertNotIn("mot_de_passe_initial", entree.apres)
        self.assertNotIn(PROPRIETAIRE["mot_de_passe_initial"], str(entree.apres))


class AdministrateurTests(_AvecCle):
    ADMIN = {
        "email": "coadmin@cabinet-alpha.ci", "prenom": "Yao", "nom": "N'Guessan",
        "mot_de_passe_initial": "Initial-2026!abc",
    }

    def test_sans_proprietaire_refuse(self):
        r = client.post(f"{API}/internal/administrateurs", headers=ENTETES, json=self.ADMIN)
        self.assertEqual(r.status_code, 400)

    def test_ajout_puis_reprise_en_409(self):
        proprio = client.post(f"{API}/internal/proprietaire", headers=ENTETES, json=PROPRIETAIRE).json()
        r = client.post(f"{API}/internal/administrateurs", headers=ENTETES, json=self.ADMIN)
        self.assertEqual(r.status_code, 201, r.text)
        self.assertEqual(r.json()["proprietaire_id"], proprio["id"])
        self.assertTrue(r.json()["must_change_password"])
        r = client.post(f"{API}/internal/administrateurs", headers=ENTETES, json=self.ADMIN)
        self.assertEqual(r.status_code, 409)
        compte = self.db.query(M.Utilisateur).filter_by(email=self.ADMIN["email"]).one()
        self.assertEqual(compte.cabinet_owner_id, proprio["id"])
        self.assertEqual(compte.role, "cabinet")

    def test_base_a_plusieurs_cabinets_exige_le_proprietaire(self):
        make_user(self.db, "a@cabinet.ci")
        make_user(self.db, "b@cabinet.ci")
        r = client.post(f"{API}/internal/administrateurs", headers=ENTETES, json=self.ADMIN)
        self.assertEqual(r.status_code, 400)
        r = client.post(
            f"{API}/internal/administrateurs", headers=ENTETES,
            json={**self.ADMIN, "proprietaire_email": "b@cabinet.ci"},
        )
        self.assertEqual(r.status_code, 201, r.text)


class UsageTests(_AvecCle):
    def test_compteurs_agreges_sans_donnees_nominatives(self):
        t = make_tenant(self.db, "alpha")
        r = client.post(f"{API}/bulletins/calculer", headers=auth_headers(t["user"]), json={
            "contrat_id": t["contrat"].id, "mois": 6, "annee": 2025,
        })
        self.assertEqual(r.status_code, 200, r.text)

        r = client.get(f"{API}/internal/usage", headers=ENTETES, params={"mois": 6, "annee": 2025})
        self.assertEqual(r.status_code, 200, r.text)
        usage = r.json()
        self.assertEqual(usage["utilisateurs"], 1)
        self.assertEqual(usage["utilisateurs_par_role"], {"cabinet": 1})
        self.assertEqual((usage["societes"], usage["etablissements"], usage["salaries_actifs"]), (1, 1, 1))
        self.assertEqual((usage["bulletins_mois"], usage["bulletins_valides_mois"]), (1, 0))
        self.assertIsNotNone(usage["derniere_activite"])
        texte = r.text.lower()
        for interdit in ("alpha@", "net_a_payer", "salaire", t["salarie"].nom.lower()):
            self.assertNotIn(interdit, texte)


class JournalAuditTests(_AvecCle):
    def _journal(self, **params):
        r = client.get(f"{API}/internal/journal", headers=ENTETES, params=params)
        self.assertEqual(r.status_code, 200, r.text)
        return r.json()

    def test_constante_creee_modifiee_supprimee(self):
        h = ENTETES
        r = client.post(f"{API}/internal/constantes", headers=h, json={
            "code": "AUDIT_TEST", "description": "Essai", "montant": 10.0, "pays": "CI",
        })
        self.assertEqual(r.status_code, 201, r.text)
        cid = r.json()["id"]
        self.assertEqual(client.put(f"{API}/internal/constantes/{cid}", headers=h, json={"montant": 12.5}).status_code, 200)
        self.assertEqual(client.delete(f"{API}/internal/constantes/{cid}", headers=h).status_code, 204)

        entrees = self._journal(objet_type="constante", objet_id=str(cid))
        self.assertEqual([e["action"] for e in entrees], ["constante.supprimer", "constante.modifier", "constante.creer"])
        suppression, modification, creation = entrees
        self.assertEqual(creation["apres"]["montant"], 10.0)
        # Une modification ne garde que les champs changés.
        self.assertEqual(modification["avant"], {"montant": 10.0})
        self.assertEqual(modification["apres"], {"montant": 12.5})
        self.assertEqual(suppression["avant"]["code"], "AUDIT_TEST")
        self.assertEqual({e["acteur"] for e in entrees}, {"console"})
        self.assertEqual({e["utilisateur_id"] for e in entrees}, {None})
        self.assertTrue(all(e["adresse_ip"] for e in entrees))

    def test_adresse_reelle_derriere_le_proxy(self):
        client.post(f"{API}/internal/constantes", headers={**ENTETES, "X-Forwarded-For": "41.202.10.7, 10.0.0.2"}, json={
            "code": "AUDIT_IP", "description": "Essai", "montant": 1.0, "pays": "CI",
        })
        self.assertEqual(self._journal(action="constante.creer")[0]["adresse_ip"], "41.202.10.7")

    def test_operation_refusee_non_journalisee(self):
        cabinet = make_user(self.db, "cab@exemple.ci")
        donnees = {"code": "REFUS", "description": "x", "montant": 1.0, "pays": "CI"}
        # Plus d'écriture par l'application ; la route interne exige la clé.
        self.assertEqual(client.post(f"{API}/constantes", headers=auth_headers(cabinet), json=donnees).status_code, 405)
        self.assertEqual(
            client.post(f"{API}/internal/constantes", headers=auth_headers(cabinet), json=donnees).status_code, 401
        )
        self.assertEqual(self._journal(), [])

    def test_plan_de_paie_modifie(self):
        plan = self.db.query(M.PlanPaie).first()
        r = client.put(f"{API}/internal/plan-paie/{plan.id}", headers=ENTETES, json={"libelle": "Nouveau libellé"})
        self.assertEqual(r.status_code, 200, r.text)
        entree = self._journal(objet_type="plan_paie")[0]
        self.assertEqual(entree["action"], "plan_paie.modifier")
        self.assertEqual(entree["apres"], {"libelle": "Nouveau libellé"})

    def test_validation_et_invalidation_du_bulletin(self):
        t = make_tenant(self.db, "alpha")
        h = auth_headers(t["user"])
        bulletin = client.post(f"{API}/bulletins/calculer", headers=h, json={
            "contrat_id": t["contrat"].id, "mois": 6, "annee": 2025,
        }).json()
        self.assertEqual(client.put(f"{API}/bulletins/{bulletin['id']}/valider", headers=h).status_code, 200)
        # Revalider un bulletin déjà validé ne crée pas de seconde entrée.
        client.put(f"{API}/bulletins/{bulletin['id']}/valider", headers=h)
        self.assertEqual(client.put(f"{API}/bulletins/{bulletin['id']}/invalider", headers=h).status_code, 200)

        entrees = self._journal(objet_type="bulletin")
        self.assertEqual([e["action"] for e in entrees], ["bulletin.invalider", "bulletin.valider"])
        invalidation, validation = entrees
        self.assertEqual(validation["dossier_id"], t["dossier"].id)
        self.assertEqual(validation["avant"], {"statut": "calcule"})
        self.assertEqual(validation["apres"], {
            "statut": "valide", "salarie_id": t["salarie"].id, "contrat_id": t["contrat"].id,
            "mois": 6, "annee": 2025,
        })
        self.assertEqual(invalidation["avant"], {"statut": "valide"})
        self.assertEqual(invalidation["apres"]["statut"], "brouillon")
        self.assertEqual(self._journal(dossier_id=t["dossier"].id)[0]["id"], invalidation["id"])

    def test_pagination(self):
        h = ENTETES
        for i in range(3):
            client.post(f"{API}/internal/constantes", headers=h, json={
                "code": f"PAGE_{i}", "description": "x", "montant": 1.0, "pays": "CI",
            })
        premiere = self._journal(limite=2)
        self.assertEqual(len(premiere), 2)
        suite = self._journal(limite=2, avant_id=premiere[-1]["id"])
        self.assertEqual(len(suite), 1)


if __name__ == "__main__":
    unittest.main()
