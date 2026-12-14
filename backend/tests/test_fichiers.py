"""Stockage des fichiers des cabinets (S3 externe en production).

Les fichiers sont rangés sous le préfixe de leur cabinet ; seule l'API les
lit, après contrôle de portée. Ces tests tournent sur le stockage configuré
par le harnais : dossier jetable, ou stockage S3 si S3_ENDPOINT_TESTS est défini.
"""
import io
import unittest
from datetime import date

from tests import base  # noqa: F401 - configure l'environnement de test
from tests.base import API, SessionLocal, auth_headers, client, make_tenant, reset_database

from app.models import models as M
from app.services import fichiers


class FichiersCabinetsTests(unittest.TestCase):
    def setUp(self):
        reset_database()
        self.db = SessionLocal()
        self.a = make_tenant(self.db, "fichiers-a")
        self.b = make_tenant(self.db, "fichiers-b")
        self.stockage = fichiers.stockage()

    def tearDown(self):
        self.db.close()

    def _deposer(self, tenant, contenu=b"%PDF-1.4 contrat"):
        r = client.post(
            f"{API}/salaries/{tenant['salarie'].id}/upload-document",
            headers=auth_headers(tenant["user"]),
            files={"file": ("contrat.pdf", io.BytesIO(contenu), "application/pdf")},
        )
        self.assertEqual(r.status_code, 200, r.text)
        return r.json()["url"].rsplit("/", 1)[-1]

    def test_document_range_sous_le_prefixe_du_cabinet(self):
        nom = self._deposer(self.a)
        cle = f"cabinets/{self.a['user'].id}/salaries/{self.a['salarie'].id}/{nom}"
        self.assertEqual(self.stockage.lire(cle), b"%PDF-1.4 contrat")

    def test_telechargement_et_cloisonnement(self):
        nom = self._deposer(self.a)
        r = client.get(f"{API}/salaries/documents/{nom}", headers=auth_headers(self.a["user"]))
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.content, b"%PDF-1.4 contrat")
        self.assertEqual(r.headers["content-type"], "application/pdf")
        r = client.get(f"{API}/salaries/documents/{nom}", headers=auth_headers(self.b["user"]))
        self.assertEqual(r.status_code, 403)

    def test_document_absent(self):
        nom = f"{self.a['salarie'].id}_inconnu.pdf"
        r = client.get(f"{API}/salaries/documents/{nom}", headers=auth_headers(self.a["user"]))
        self.assertEqual(r.status_code, 404)

    def test_suppression_d_un_archivage_supprime_le_fichier(self):
        nom = self._deposer(self.a)
        archive = M.ArchivageDocument(
            salarie_id=self.a["salarie"].id, type_document="Contrat",
            fichier_joint=f"/api/v1/salaries/documents/{nom}", date_ajout=date(2026, 1, 5),
        )
        self.db.add(archive)
        self.db.commit()
        cle = f"cabinets/{self.a['user'].id}/salaries/{self.a['salarie'].id}/{nom}"
        self.assertTrue(self.stockage.existe(cle))
        r = client.delete(f"{API}/salaries/archivages/{archive.id}", headers=auth_headers(self.a["user"]))
        self.assertEqual(r.status_code, 204, r.text)
        self.assertFalse(self.stockage.existe(cle))

    def test_fichier_d_import_dans_le_stockage_du_cabinet(self):
        r = client.post(
            f"{API}/imports/analyser",
            headers=auth_headers(self.a["user"]),
            data={"dossier_id": str(self.a["dossier"].id), "type_import": "etablissements"},
            files={"fichier": ("etabs.csv", "code;raison_sociale\nE9;Test\n".encode(), "text/csv")},
        )
        self.assertEqual(r.status_code, 201, r.text)
        job = self.db.get(M.ImportJob, r.json()["job"]["id"])
        self.assertTrue(job.fichier_chemin.startswith(f"cabinets/{self.a['user'].id}/imports/"))
        self.assertTrue(self.stockage.existe(job.fichier_chemin))

    def test_diagnostic_sonde_le_stockage(self):
        r = client.get(f"{API}/imports/diagnostic", headers=auth_headers(self.a["user"]))
        self.assertTrue(r.json()["ecriture_possible"])


class RepriseFichiersLocauxTests(unittest.TestCase):
    """migrer_fichiers.py : anciens fichiers d'uploads/ vers le stockage."""

    def setUp(self):
        reset_database()
        self.db = SessionLocal()
        self.t = make_tenant(self.db, "reprise")

    def tearDown(self):
        self.db.close()

    def test_reprise_idempotente(self):
        import sys
        import tempfile
        from pathlib import Path
        from unittest import mock

        import migrer_fichiers

        source = Path(tempfile.mkdtemp())
        nom = f"{self.t['salarie'].id}_ancien.pdf"
        (source / nom).write_bytes(b"ancien")
        (source / "999999_orphelin.pdf").write_bytes(b"x")
        # Le stockage de test doit être distinct de la source.
        with mock.patch.object(sys, "argv", ["migrer_fichiers.py", "--source", str(source)]):
            self.assertEqual(migrer_fichiers.main(), 0)
            self.assertEqual(migrer_fichiers.main(), 0)
        cle = f"cabinets/{self.t['user'].id}/salaries/{self.t['salarie'].id}/{nom}"
        self.assertEqual(fichiers.stockage().lire(cle), b"ancien")
        r = client.get(f"{API}/salaries/documents/{nom}", headers=auth_headers(self.t["user"]))
        self.assertEqual(r.content, b"ancien")
        self.assertTrue((source / nom).exists(), "la source locale n'est jamais supprimée")


class ClesTests(unittest.TestCase):
    def test_segments_invalides_refuses(self):
        for segment in ("..", ".", "", "a/b"):
            with self.assertRaises(ValueError):
                fichiers.cle_cabinet(1, "salaries", segment)

    def test_traversee_refusee_par_le_stockage(self):
        with self.assertRaises(ValueError):
            fichiers.stockage().lire("../secret")


if __name__ == "__main__":
    unittest.main()
