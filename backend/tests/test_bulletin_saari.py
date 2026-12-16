"""Tests du bulletin de paie au format Sage Saari (HTML puis PDF).

Vérifient la structure du document, la validité du PDF produit et
l'échappement des données saisies : un nom de salarié contenant du HTML ne doit
jamais être interprété, ni dans le PDF, ni dans l'email.
"""
import unittest

from tests import base
from tests.base import (
    API, SessionLocal, auth_headers, client, make_contrat, make_salarie,
    make_tenant, reset_database,
)

from app.models import models as M
from app.services.bulletin_saari import (
    LIGNES_CUMULS,
    AffichageBulletin,
    construire_html_saari,
    generer_pdf_saari,
    html_vers_pdf,
    nom_fichier_bulletin,
)
from app.services.email import _construire_message
from app.services.bulletin_cumuls import compute_bulletin_cumuls
from app.services.payroll import calculate_payslip


class BulletinSaariHtmlTests(unittest.TestCase):
    """Contenu du gabarit HTML, sans passer par la base."""

    def setUp(self):
        reset_database()
        self.db = SessionLocal()
        self.t = make_tenant(self.db, "cabinet-saari")
        self.contrat = self.t["contrat"]
        self.bulletin = calculate_payslip(self.db, self.contrat.id, 6, 2025)
        self.salarie = self.contrat.salarie
        self.etablissement = self.contrat.etablissement

    def tearDown(self):
        self.db.close()

    def _html(self, **kwargs):
        return construire_html_saari(
            self.bulletin,
            contrat=self.contrat,
            salarie=kwargs.pop("salarie", self.salarie),
            etablissement=kwargs.pop("etablissement", self.etablissement),
            dossier=kwargs.pop("dossier", self.t["dossier"]),
            cumuls=kwargs.pop("cumuls", None),
            **kwargs,
        )

    def test_structure_du_document(self):
        html = self._html()
        for attendu in (
            "Bulletin de paie",
            "Bulletin de paie",  # titre
            "Matricule",
            "Désignation",
            "Part salariale",
            "Part patronale",
            "1 — Éléments de salaire brut",
            "2 — Cotisations et retenues",
            "3 — Indemnités et retenues diverses",
            "Net à payer",
            "Cumuls",
            "Congés payés",
        ):
            with self.subTest(attendu=attendu):
                self.assertIn(attendu, html)

    def test_periode_et_montants(self):
        html = self._html()
        self.assertIn("Juin 2025", html)
        # Le brut du contrat de test est de 300 000 F
        self.assertIn("300 000", html)

    def test_lignes_du_bulletin_reparties_par_section(self):
        html = self._html()
        self.assertIn("BASE", html)
        self.assertIn("CNPS_RETRAITE", html)

    def test_echappement_des_donnees_saisies(self):
        """Un nom contenant du HTML ne doit pas être interprété."""
        self.salarie.nom = '<script>alert("xss")</script>'
        self.salarie.prenom = "<b>Intrus</b>"
        html = self._html()

        minuscule = html.lower()
        self.assertNotIn("<script>", minuscule)
        self.assertNotIn("<b>intrus</b>", minuscule)
        # Les chevrons sont bien neutralisés en entités HTML
        self.assertIn("&lt;script&gt;", minuscule)
        self.assertIn("&lt;b&gt;intrus&lt;/b&gt;", minuscule)

    def test_cumuls_absents_ne_cassent_pas_le_rendu(self):
        html = self._html(cumuls=None)
        self.assertIn("Cumuls", html)
        self.assertIn("Net à payer", html)

    def test_informations_retirees_du_bulletin(self):
        self.etablissement.siret = "CI-ABJ-2020-B-1234"
        self.etablissement.numero_cotisant = "1234567"
        self.etablissement.ape = "4711"
        html = self._html()
        for retire in (
            "NIF", "Code établissement", "N° employeur CNPS", "Code activité",
            "CI-ABJ-2020-B-1234", "1234567", "Situation familiale",
            "Enfants à charge", "Date de naissance", "Régime",
        ):
            with self.subTest(retire=retire):
                self.assertNotIn(retire, html)
        self.assertNotIn(("RICF", "ricf"), LIGNES_CUMULS)

    def test_affichage_par_defaut(self):
        html = self._html()
        self.assertIn(self.etablissement.raison_sociale.upper(), html.upper())
        self.assertIn("(Signature et cachet)", html)

    def test_choix_des_informations_employeur_et_des_signatures(self):
        self.etablissement.telephone = "+225 27 20 00 00 00"
        self.etablissement.sigle = "SIGLE-DEMO"
        affichage = AffichageBulletin.depuis(["telephone", "inconnu"], signatures=False)
        html = self._html(affichage=affichage)
        self.assertIn("+225 27 20 00 00 00", html)
        self.assertNotIn("SIGLE-DEMO", html)
        self.assertNotIn(f'<div class="raison">', html)
        self.assertNotIn("(Signature et cachet)", html)

    def test_le_reglement_affiche_le_mode_de_paiement_du_salarie(self):
        from app.models import models as M
        mode = self.db.query(M.ModePaiement).filter_by(code="MOBILE_MONEY").first()
        self.salarie.mode_paiement = mode
        self.assertIn("Mobile money", self._html())


class BulletinSaariPdfTests(unittest.TestCase):
    """Conversion HTML → PDF et validité du fichier produit."""

    def setUp(self):
        reset_database()
        self.db = SessionLocal()
        self.t = make_tenant(self.db, "cabinet-saari-pdf")
        self.contrat = self.t["contrat"]
        self.bulletin = calculate_payslip(self.db, self.contrat.id, 6, 2025)
        self.salarie = self.contrat.salarie
        self.etablissement = self.contrat.etablissement

    def tearDown(self):
        self.db.close()

    def test_pdf_valide(self):
        pdf = generer_pdf_saari(
            self.bulletin,
            contrat=self.contrat,
            salarie=self.salarie,
            etablissement=self.contrat.etablissement,
            dossier=self.t["dossier"],
        )
        self.assertTrue(pdf.startswith(b"%PDF-"))
        self.assertTrue(pdf.rstrip().endswith(b"%%EOF"))
        self.assertGreater(len(pdf), 2000, "PDF suspicieusement petit")

    def test_pdf_contient_les_donnees_du_bulletin(self):
        from io import BytesIO

        pdf = generer_pdf_saari(
            self.bulletin, contrat=self.contrat, salarie=self.salarie,
            etablissement=self.contrat.etablissement, dossier=self.t["dossier"],
        )
        try:
            from pypdf import PdfReader
        except ImportError:  # pragma: no cover
            self.skipTest("pypdf indisponible")

        lecteur = PdfReader(BytesIO(pdf))
        self.assertGreaterEqual(len(lecteur.pages), 1)
        texte = "".join(page.extract_text() for page in lecteur.pages)

        for attendu in ("BASE", "NET À PAYER", "CUMULS", "Matricule"):
            with self.subTest(attendu=attendu):
                self.assertIn(attendu, texte)
        self.assertIn(self.salarie.matricule, texte)

    def test_html_minimal_produit_un_pdf(self):
        """Un HTML très simple reste convertible (pas de dépendance au gabarit)."""
        pdf = html_vers_pdf("<html><body><p>ok</p></body></html>")
        self.assertTrue(pdf.startswith(b"%PDF-"))

    def test_echec_de_conversion_leve_une_exception(self):
        """Une erreur du moteur ne doit jamais produire un PDF vide en silence."""
        from unittest import mock

        from xhtml2pdf import pisa

        faux_resultat = mock.Mock()
        faux_resultat.err = 1  # le moteur signale au moins une erreur
        with mock.patch.object(pisa, "CreatePDF", return_value=faux_resultat):
            with self.assertRaises(RuntimeError) as contexte:
                html_vers_pdf("<html><body>x</body></html>")
        self.assertIn("PDF", str(contexte.exception))

    def test_le_taux_horaire_n_est_pas_affiche_en_pourcentage(self):
        """Régression : la ligne BASE affichait « 1 730,8 % » au lieu de « 1 730,80 ».

        `taux_s` vaut un taux horaire en francs pour les lignes de rémunération,
        et un pourcentage seulement pour les cotisations.
        """
        from app.services.bulletin_saari import construire_html_saari

        html = construire_html_saari(
            self.bulletin, contrat=self.contrat, salarie=self.salarie,
            etablissement=self.contrat.etablissement, dossier=self.t["dossier"],
        )
        # Taux horaire du salaire de base : 300 000 / 173,33 ≈ 1 730,80
        self.assertNotIn("1730,8 %", html)
        self.assertIn("1 730,80", html)
        # Les cotisations conservent bien leur pourcentage
        self.assertIn("6,3 %", html)

    def test_adresse_etablissement_en_relation(self):
        """Régression : `Etablissement.adresse` est une relation, pas un dict.

        Les fixtures laissaient `adresse` à None, si bien que la lecture par
        `dict.get()` ne plantait jamais en test… mais échouait en production.
        """
        from app.models import models as M
        from app.services.bulletin_saari import construire_html_saari

        self.db.add(M.AdresseEtablissement(
            etablissement_id=self.etablissement.id,
            adresse_postale="Boulevard Valéry Giscard d'Estaing",
            adresse_postale2="Zone 4, Immeuble Alpha",
            code_postal="01 BP 4521",
            ville="Abidjan",
            pays="Côte d'Ivoire",
        ))
        self.db.commit()
        self.db.refresh(self.etablissement)

        html = construire_html_saari(
            self.bulletin, contrat=self.contrat, salarie=self.salarie,
            etablissement=self.etablissement, dossier=self.t["dossier"],
        )
        self.assertIn("Boulevard Valéry Giscard d&#x27;Estaing", html)
        self.assertIn("Zone 4, Immeuble Alpha", html)
        self.assertIn("01 BP 4521 Abidjan", html)
        # Le pays de l'établissement n'est plus imprimé.
        self.assertNotIn("Côte d&#x27;Ivoire", html)

        # Le PDF doit se générer sans erreur avec une adresse réelle
        pdf = generer_pdf_saari(
            self.bulletin, contrat=self.contrat, salarie=self.salarie,
            etablissement=self.etablissement, dossier=self.t["dossier"],
        )
        self.assertTrue(pdf.startswith(b"%PDF-"))

    def test_etablissement_sans_adresse_ne_casse_pas(self):
        """Un établissement sans adresse enregistrée doit rester imprimable."""
        self.assertIsNone(self.etablissement.adresse)
        html = construire_html_saari(
            self.bulletin, contrat=self.contrat, salarie=self.salarie,
            etablissement=self.etablissement, dossier=self.t["dossier"],
        )
        self.assertIn("Bulletin de paie", html)

    def test_les_cumuls_sont_repartis_en_deux_blocs_sans_perte(self):
        """Les treize cumuls tiennent sur sept lignes à deux colonnes.

        Régression : empilés, ils repoussaient la mention légale sur une seconde
        page. La répartition ne doit perdre aucune ligne au passage.
        """
        from app.services.bulletin_saari import LIGNES_CUMULS, construire_html_saari

        html = construire_html_saari(
            self.bulletin, contrat=self.contrat, salarie=self.salarie,
            etablissement=self.etablissement, dossier=self.t["dossier"],
        )
        # Chaque libellé reste présent, une seule fois (les apostrophes sont
        # échappées en entités HTML par le gabarit)
        import html as _html

        for libelle, _ in LIGNES_CUMULS:
            with self.subTest(libelle=libelle):
                self.assertEqual(html.count(f"<td>{_html.escape(libelle)}</td>"), 1)

        # Six en-têtes : deux blocs de Libellé / Mensuel / Annuel
        entete = html.split('<div class="cadre-titre">Cumuls</div>')[1].split("</thead>")[0]
        self.assertEqual(entete.count("<th "), 6)
        # Treize cumuls depuis le retrait du RICF.
        self.assertEqual(len(LIGNES_CUMULS), 13)

    def test_la_premiere_page_n_est_pas_blanche(self):
        """Régression : un saut de page appliqué au premier élément laissait une
        page blanche en tête, si bien que chaque bulletin envoyé par email
        commençait par une page vide.

        L'ancien test se contentait de chercher le contenu « quelque part » dans
        le document, ce qui masquait le défaut.
        """
        from io import BytesIO

        pdf = generer_pdf_saari(
            self.bulletin, contrat=self.contrat, salarie=self.salarie,
            etablissement=self.contrat.etablissement, dossier=self.t["dossier"],
        )
        try:
            from pypdf import PdfReader
        except ImportError:  # pragma: no cover
            self.skipTest("pypdf indisponible")

        premiere = PdfReader(BytesIO(pdf)).pages[0].extract_text()
        self.assertGreater(
            len(premiere), 100,
            "la première page est vide : un saut de page parasite a été appliqué",
        )
        self.assertIn("BULLETIN DE PAIE", premiere)

    def test_un_mois_courant_tient_sur_une_page(self):
        """Un bulletin mensuel ordinaire doit tenir sur une seule page.

        Régression : le cadre des cumuls empilait ses quatorze lignes et
        repoussait la mention légale sur une deuxième page presque vide.
        """
        from io import BytesIO

        from app.models import models as M

        # Un mois courant : une prime et quelques heures supplémentaires
        self.db.add(M.Prime(contrat_id=self.contrat.id, code="PRIME_REND",
                            libelle="Prime de rendement", montant=75_000.0,
                            mois=6, annee="2025"))
        for code, nombre in (("HS_15", 8.0), ("HS_50", 4.0)):
            self.db.add(M.HeureSupplementaire(
                contrat_id=self.contrat.id, code=code, nombre=nombre,
                mois=6, annee="2025",
            ))
        self.db.commit()
        bulletin = calculate_payslip(self.db, self.contrat.id, 6, 2025)

        pdf = generer_pdf_saari(
            bulletin, contrat=self.contrat, salarie=self.salarie,
            etablissement=self.etablissement, dossier=self.t["dossier"],
            cumuls=compute_bulletin_cumuls(self.db, bulletin),
        )
        try:
            from pypdf import PdfReader
        except ImportError:  # pragma: no cover
            self.skipTest("pypdf indisponible")

        lecteur = PdfReader(BytesIO(pdf))
        self.assertEqual(len(lecteur.pages), 1, "le bulletin déborde sur une 2e page")
        texte = lecteur.pages[0].extract_text()
        for attendu in ("CUMULS", "NET À PAYER", "Le salarié", "limitation de durée"):
            with self.subTest(attendu=attendu):
                self.assertIn(attendu, texte)

    def test_bulletin_volumineux_ne_perd_aucune_ligne(self):
        """Un bulletin de plusieurs pages doit rester complet."""
        from io import BytesIO

        from app.models import models as M

        for i in range(12):
            self.db.add(M.Prime(
                contrat_id=self.contrat.id, code=f"PRIME_{i:02d}",
                libelle=f"Prime {i+1}", montant=15_000.0, mois=6, annee="2025",
            ))
        self.db.commit()
        bulletin = calculate_payslip(self.db, self.contrat.id, 6, 2025)

        pdf = generer_pdf_saari(
            bulletin, contrat=self.contrat, salarie=self.salarie,
            etablissement=self.contrat.etablissement, dossier=self.t["dossier"],
        )
        try:
            from pypdf import PdfReader
        except ImportError:  # pragma: no cover
            self.skipTest("pypdf indisponible")

        lecteur = PdfReader(BytesIO(pdf))
        texte = "".join(p.extract_text() for p in lecteur.pages)
        for i in range(12):
            with self.subTest(prime=i):
                self.assertIn(f"PRIME_{i:02d}", texte)
        self.assertIn("NET À PAYER", texte)
        self.assertIn("CUMULS", texte)
        self.assertIn("Le salarié", texte)

    def test_taux_inferieurs_a_un_pour_cent(self):
        """Régression : 0,4 % s'affichait « 40 % » (TA, TFC, maternité)."""
        from app.services.bulletin_saari import _taux

        attendus = {"TA": "0,4 %", "TFC": "0,6 %", "CNPS_MATERNITE": "0,75 %",
                    "CN": "1,5 %", "CNPS_RETRAITE": "7,7 %"}
        bulletin = calculate_payslip(self.db, self.contrat.id, 6, 2025)
        affiches = {l.code: _taux(l.taux_p) for l in bulletin.lignes if l.code in attendus}
        self.assertEqual(affiches, attendus)

    def test_le_bulletin_affiche_le_cumul_des_conges(self):
        """Régression : le bulletin affichait 2,5 j figés au lieu du cumul.

        Le gabarit lisait `mensuel.conges_acquis`, qui est l'acquisition du
        mois, au lieu de `annuel.conges_acquis`, qui est le cumul depuis
        l'embauche.
        """
        from app.services.bulletin_cumuls import compute_bulletin_cumuls
        from app.services.bulletin_saari import construire_html_saari

        self.contrat.date_debut_contrat = "2025-01-01"
        self.db.commit()

        affichages = []
        for mois in (1, 6):
            bulletin = calculate_payslip(self.db, self.contrat.id, mois, 2025)
            cumuls = compute_bulletin_cumuls(self.db, bulletin)
            html = construire_html_saari(
                bulletin, contrat=self.contrat, salarie=self.salarie,
                etablissement=self.etablissement, dossier=self.t["dossier"],
                cumuls=cumuls,
            )
            self.assertIn("Droits acquis (cumul)", html)
            affichages.append((mois, cumuls.annuel.conges_acquis, html))

        # Mois 1 : 2,5 j — mois 6 : 15 j. Les deux valeurs doivent apparaître.
        self.assertIn("2,50 j", affichages[0][2])
        self.assertIn("15 j", affichages[1][2])
        self.assertEqual(affichages[0][1], 2.5)
        self.assertEqual(affichages[1][1], 15.0)

    def test_nom_de_fichier(self):
        nom = nom_fichier_bulletin(self.salarie, self.bulletin)
        self.assertTrue(nom.startswith("bulletin_paie_"))
        self.assertTrue(nom.endswith("-2025.pdf"))
        self.assertIn(self.salarie.matricule, nom)

    def test_nom_de_fichier_neutralise_les_caracteres_dangereux(self):
        self.salarie.matricule = 'M/001 "test"\r\nX-Injection: oui'
        nom = nom_fichier_bulletin(self.salarie, self.bulletin)
        for interdit in ('/', '"', "\r", "\n", ":"):
            self.assertNotIn(interdit, nom)
        self.assertTrue(nom.startswith("bulletin_paie_"))


class PieceJointeEmailTests(unittest.TestCase):
    """La pièce jointe doit cohabiter avec le corps HTML du message."""

    def test_message_sans_piece_jointe_inchange(self):
        message = _construire_message("a@b.ci", "Sujet", "<p>x</p>", ())
        self.assertEqual(message.get_content_type(), "multipart/alternative")

    def test_message_avec_piece_jointe_conserve_le_html(self):
        import email

        pdf = b"%PDF-1.4\n%%EOF\n"
        message = _construire_message(
            "a@b.ci", "Bulletin", "<p>Bonjour</p>",
            [("bulletin_paie_M1_06-2025.pdf", pdf, "application/pdf")],
        )
        self.assertEqual(message.get_content_type(), "multipart/mixed")

        relu = email.message_from_string(message.as_string())
        corps = None
        pieces = []
        for partie in relu.walk():
            if partie.get_content_maintype() == "multipart":
                continue
            if partie.get_content_type() == "text/html":
                corps = partie.get_payload(decode=True)
            if partie.get_filename():
                pieces.append(partie)

        self.assertIsNotNone(corps, "le corps HTML a disparu")
        self.assertIn(b"Bonjour", corps)
        self.assertEqual(len(pieces), 1)
        self.assertEqual(pieces[0].get_filename(), "bulletin_paie_M1_06-2025.pdf")
        self.assertEqual(pieces[0].get_content_type(), "application/pdf")
        self.assertEqual(pieces[0].get_payload(decode=True), pdf)


class BulletinPdfApiTests(unittest.TestCase):
    """L'endpoint de téléchargement et son cloisonnement."""

    def setUp(self):
        reset_database()
        self.db = SessionLocal()
        self.t = make_tenant(self.db, "cabinet-saari-api")
        self.contrat = self.t["contrat"]
        self.bulletin = calculate_payslip(self.db, self.contrat.id, 6, 2025)
        self.entetes = auth_headers(self.t["user"])

    def tearDown(self):
        self.db.close()

    def test_telechargement_du_pdf(self):
        r = client.get(f"{API}/bulletins/{self.bulletin.id}/pdf", headers=self.entetes)
        self.assertEqual(r.status_code, 200, r.text[:200])
        self.assertEqual(r.headers["content-type"], "application/pdf")
        # « inline » permet de consulter et d'imprimer sans téléchargement préalable
        self.assertIn("inline", r.headers["content-disposition"])
        self.assertIn("bulletin_paie_", r.headers["content-disposition"])
        self.assertTrue(r.content.startswith(b"%PDF-"))

    def test_cloisonnement_entre_cabinets(self):
        autre = make_tenant(self.db, "cabinet-saari-autre")
        r = client.get(f"{API}/bulletins/{self.bulletin.id}/pdf",
                       headers=auth_headers(autre["user"]))
        self.assertEqual(r.status_code, 403)

    def test_bulletin_inexistant(self):
        r = client.get(f"{API}/bulletins/999999/pdf", headers=self.entetes)
        self.assertEqual(r.status_code, 404)


class BulletinPdfLotTests(unittest.TestCase):
    """Édition groupée : plusieurs bulletins dans un seul PDF, un par page.

    L'édition est une tâche de fond : la route renvoie la tâche, le PDF se
    télécharge ensuite sur /taches/{id}/fichier.
    """

    def _pdf(self, corps: dict):
        r = client.post(f"{API}/bulletins/pdf-lot", headers=self.entetes, json=corps)
        self.assertEqual(r.status_code, 202, r.text[:300])
        tache = r.json()
        self.assertEqual(tache["statut"], "terminee", tache)
        fichier = client.get(f"{API}/taches/{tache['id']}/fichier", headers=self.entetes)
        self.assertEqual(fichier.status_code, 200, fichier.text[:300])
        return tache, fichier

    def setUp(self):
        reset_database()
        self.db = SessionLocal()
        self.t = make_tenant(self.db, "cabinet-saari-lot")
        self.entetes = auth_headers(self.t["user"])
        self.bulletins = []
        # Trois salariés distincts du même cabinet
        for index in range(3):
            salarie = make_salarie(
                self.db, self.t["etablissement"], matricule=f"LOT{index}",
                nom=f"NOM{index}", prenom=f"Prenom{index}",
            )
            contrat = make_contrat(
                self.db, self.t["dossier"], self.t["etablissement"], salarie,
                numero=f"CLOT{index}", salaire_mensuel=200_000.0 + index * 50_000,
            )
            self.bulletins.append(calculate_payslip(self.db, contrat.id, 6, 2025))

    def tearDown(self):
        self.db.close()

    def test_lot_de_trois_bulletins(self):
        from io import BytesIO

        tache, r = self._pdf({"bulletin_ids": [b.id for b in self.bulletins]})
        self.assertEqual(r.headers["content-type"], "application/pdf")
        self.assertEqual(tache["resultat"]["nombre_bulletins"], 3)
        self.assertTrue(r.content.startswith(b"%PDF-"))

        try:
            from pypdf import PdfReader
        except ImportError:  # pragma: no cover
            self.skipTest("pypdf indisponible")

        lecteur = PdfReader(BytesIO(r.content))
        self.assertGreaterEqual(len(lecteur.pages), 3, "un bulletin par page attendu")
        texte = "".join(p.extract_text() for p in lecteur.pages)
        for index in range(3):
            with self.subTest(salarie=index):
                self.assertIn(f"LOT{index}", texte)
        # La numérotation « Bulletin 1 / 3 » n'apparaît plus.
        self.assertNotIn("1 / 3", texte)

    def test_le_lot_respecte_les_choix_d_affichage(self):
        from io import BytesIO

        _, r = self._pdf({
            "bulletin_ids": [b.id for b in self.bulletins],
            "affichage": {"infos_employeur": ["adresse"], "signatures": False},
        })
        try:
            from pypdf import PdfReader
        except ImportError:  # pragma: no cover
            self.skipTest("pypdf indisponible")
        texte = "".join(p.extract_text() for p in PdfReader(BytesIO(r.content)).pages)
        self.assertNotIn("Signature et cachet", texte)

    def test_aucune_page_blanche_en_tete_du_lot(self):
        from io import BytesIO

        _, r = self._pdf({"bulletin_ids": [b.id for b in self.bulletins]})
        try:
            from pypdf import PdfReader
        except ImportError:  # pragma: no cover
            self.skipTest("pypdf indisponible")
        premiere = PdfReader(BytesIO(r.content)).pages[0].extract_text()
        self.assertIn("BULLETIN DE PAIE", premiere)
        self.assertGreater(len(premiere), 100)

    def test_cloisonnement_entre_cabinets(self):
        """Un bulletin étranger fait échouer tout le lot."""
        autre = make_tenant(self.db, "cabinet-saari-lot-autre")
        r = client.post(
            f"{API}/bulletins/pdf-lot", headers=self.entetes,
            json={"bulletin_ids": [self.bulletins[0].id, 999999]},
        )
        self.assertEqual(r.status_code, 404)

    def test_le_pdf_suit_l_ordre_demande(self):
        from io import BytesIO
        from pypdf import PdfReader

        _, r = self._pdf({"bulletin_ids": [b.id for b in reversed(self.bulletins)]})
        pages = [p.extract_text() for p in PdfReader(BytesIO(r.content)).pages]
        positions = [next(i for i, t in enumerate(pages) if f"LOT{n}" in t) for n in (2, 1, 0)]
        self.assertEqual(positions, sorted(positions))

    def test_le_fichier_n_est_visible_que_de_son_auteur(self):
        tache, _ = self._pdf({"bulletin_ids": [self.bulletins[0].id]})
        autre = make_tenant(self.db, "cabinet-saari-lot-curieux")
        for url in (f"{API}/taches/{tache['id']}", f"{API}/taches/{tache['id']}/fichier"):
            with self.subTest(url=url):
                self.assertEqual(client.get(url, headers=auth_headers(autre["user"])).status_code, 404)

    def test_liste_vide_refusee(self):
        r = client.post(f"{API}/bulletins/pdf-lot", headers=self.entetes,
                        json={"bulletin_ids": []})
        self.assertEqual(r.status_code, 422)


class EnvoiBulletinParEmailTests(unittest.TestCase):
    """Le bulletin envoyé par email doit porter la pièce jointe au format Saari.

    L'envoi SMTP est intercepté : on vérifie ce que l'application transmet
    réellement au service d'email, sans dépendre d'un serveur.
    """

    def setUp(self):
        reset_database()
        self.db = SessionLocal()
        self.t = make_tenant(self.db, "cabinet-saari-mail")
        self.contrat = self.t["contrat"]
        self.bulletin = calculate_payslip(self.db, self.contrat.id, 6, 2025)
        self.entetes = auth_headers(self.t["user"])
        self.salarie = self.contrat.salarie
        self.salarie.email = "salarie@exemple.ci"
        self.db.commit()

        self.appels = []

        def faux_send_email(to_email, subject, html_content, pieces_jointes=None):
            self.appels.append({
                "to": to_email, "subject": subject, "html": html_content,
                "pieces_jointes": list(pieces_jointes or []),
            })
            return True, "ok"

        import app.services.envoi_bulletins as routeur
        self._originel = routeur.send_email
        routeur.send_email = faux_send_email

    def tearDown(self):
        import app.services.envoi_bulletins as routeur
        routeur.send_email = self._originel
        self.db.close()

    def test_envoi_a_l_employe_joint_le_pdf_saari(self):
        r = client.post(
            f"{API}/bulletins/{self.bulletin.id}/envoyer-employe", headers=self.entetes
        )
        self.assertEqual(r.status_code, 200, r.text[:300])
        self.assertEqual(len(self.appels), 1, "l'email n'a pas été transmis")

        appel = self.appels[0]
        self.assertEqual(appel["to"], "salarie@exemple.ci")
        self.assertEqual(len(appel["pieces_jointes"]), 1, "aucune pièce jointe")

        nom, contenu, type_mime = appel["pieces_jointes"][0]
        self.assertTrue(nom.startswith("bulletin_paie_"), nom)
        self.assertTrue(nom.endswith(".pdf"), nom)
        self.assertIn(self.salarie.matricule, nom)
        self.assertEqual(type_mime, "application/pdf")
        self.assertTrue(contenu.startswith(b"%PDF-"), "la pièce jointe n'est pas un PDF")
        self.assertGreater(len(contenu), 2000)

        # Le corps du message reste présent, en HTML
        self.assertIn("<html", appel["html"].lower())

        # La réponse annonce la pièce jointe
        self.assertEqual(r.json()["piece_jointe"], nom)

        # Le corps du message annonce lui aussi le PDF joint, et ne renvoie plus
        # le salarié vers son espace de gestion pour un document qu'il a sous
        # les yeux.
        self.assertIn("en pièce jointe", appel["html"])
        self.assertNotIn("espace de gestion", appel["html"])

    def test_le_pdf_joint_porte_les_donnees_du_bulletin(self):
        """Le PDF envoyé n'est pas une coquille vide : il contient le bulletin."""
        client.post(
            f"{API}/bulletins/{self.bulletin.id}/envoyer-employe", headers=self.entetes
        )
        contenu = self.appels[0]["pieces_jointes"][0][1]
        try:
            from pypdf import PdfReader
        except ImportError:  # pragma: no cover
            self.skipTest("pypdf indisponible")
        from io import BytesIO

        texte = "".join(p.extract_text() for p in PdfReader(BytesIO(contenu)).pages)
        self.assertIn("BULLETIN DE PAIE", texte)
        self.assertIn("NET À PAYER", texte)
        self.assertIn(self.salarie.matricule, texte)

    def test_envoi_au_gestionnaire_joint_aussi_le_pdf(self):
        r = client.post(
            f"{API}/bulletins/{self.bulletin.id}/envoyer-gestionnaire",
            headers=self.entetes,
        )
        self.assertEqual(r.status_code, 200, r.text[:300])
        self.assertEqual(len(self.appels[0]["pieces_jointes"]), 1)
        self.assertEqual(self.appels[0]["pieces_jointes"][0][2], "application/pdf")

    def test_l_email_part_sans_piece_jointe_si_la_generation_echoue(self):
        """Une panne de génération ne doit pas priver le salarié de sa notification."""
        import app.services.envoi_bulletins as routeur
        from app.services import bulletin_saari

        originel = bulletin_saari.generer_pdf_saari
        routeur.generer_pdf_saari = lambda *a, **k: (_ for _ in ()).throw(
            RuntimeError("panne simulée")
        )
        try:
            r = client.post(
                f"{API}/bulletins/{self.bulletin.id}/envoyer-employe",
                headers=self.entetes,
            )
        finally:
            routeur.generer_pdf_saari = originel

        self.assertEqual(r.status_code, 200, r.text[:300])
        self.assertEqual(len(self.appels), 1, "l'email aurait dû partir quand même")
        self.assertEqual(self.appels[0]["pieces_jointes"], [])
        self.assertIn("sans pièce jointe", r.json()["message"])
        # Le corps ne doit pas promettre une pièce jointe absente
        self.assertNotIn("en pièce jointe", self.appels[0]["html"])
        self.assertIn("espace de gestion", self.appels[0]["html"])


if __name__ == "__main__":
    unittest.main()
