"""Génération du bulletin de paie au format Sage Saari, en HTML puis en PDF.

Le même gabarit HTML sert à l'aperçu et à la pièce jointe envoyée par email :
il n'y a donc qu'une seule source de vérité pour la mise en page, reprise du
composant Vue `BulletinPaieSaari.vue`.

La conversion HTML → PDF est assurée par xhtml2pdf (reportlab), retenu parce
qu'il est **entièrement en Python** : WeasyPrint exige pango, cairo, gobject et
harfbuzz, bibliothèques système absentes de l'environnement et coûteuses à
ajouter à l'image de déploiement.

Contrainte de rendu : xhtml2pdf ne gère pas les boîtes flex ni `border-collapse`.
La mise en page n'utilise donc que des tableaux, comme un état imprimé classique.
"""
from __future__ import annotations

import base64
import html as _html
from datetime import datetime
from dataclasses import dataclass, field
from io import BytesIO
from typing import Any, Iterable, Optional, Sequence

MOIS_LABELS = (
    "Janvier", "Février", "Mars", "Avril", "Mai", "Juin",
    "Juillet", "Août", "Septembre", "Octobre", "Novembre", "Décembre",
)

#: Codes rattachés aux cotisations et retenues (alignés sur le moteur de paie).
CODES_COTISATIONS = (
    "IBS", "RICF", "CNPS_RETRAITE", "CMU_S", "CN", "TA", "TFC",
    "CNPS_PF", "CNPS_AT", "CNPS_MATERNITE", "CMU_P",
)
CODES_NET = (
    "TRANSPORT", "TRANSPORT_PRIME", "TELEPHONE", "ACOMPTE", "FRAIS_PROFESSIONNELS", "AUTRE_RETENUE",
)

LIGNES_CUMULS = (
    ("Heures / jours travaillés", "heures_jours"),
    ("Heures supplémentaires", "heures_supp"),
    ("Jours d'absence", "jours_absences"),
    ("Salaire brut", "salaire_brut"),
    ("Brut imposable (ITS)", "brut_imposable"),
    ("Brut CNPS", "brut_cnps"),
    ("Base congés payés", "brut_conges"),
    ("Impôt sur salaires (ITS)", "ibs"),
    ("CMU", "cmu"),
    ("Retraite CNPS", "cot_retraite"),
    # Le « mensuel » est l'acquisition du mois, l'« annuel » le cumul depuis
    # l'embauche : les libellés le disent, faute de quoi on lisait un 2,5 figé.
    ("Congés acquis (mois / cumul)", "conges_acquis"),
    ("Congés pris (mois / cumul)", "conges_pris"),
    ("Solde de congés disponible", "conges_solde"),
)

#: Informations de l'employeur qu'on peut choisir d'afficher dans l'en-tête :
#: (clé, libellé, affichée par défaut). Même liste que
#: `frontend/app/utils/bulletinAffichage.ts`.
INFOS_EMPLOYEUR = (
    ("logo", "Logo", True),
    ("raison_sociale", "Raison sociale", True),
    ("sigle", "Sigle", False),
    ("adresse", "Adresse", True),
    ("activite", "Activité", True),
    ("numero_rccm", "N° RCCM", False),
    ("telephone", "Téléphone", False),
    ("email", "Email", False),
    ("site_web", "Site web", False),
)
CLES_INFOS_EMPLOYEUR = tuple(cle for cle, _, _ in INFOS_EMPLOYEUR)


@dataclass(frozen=True)
class AffichageBulletin:
    """Ce que l'utilisateur choisit d'afficher sur le bulletin imprimé."""

    infos_employeur: frozenset = field(
        default_factory=lambda: frozenset(cle for cle, _, defaut in INFOS_EMPLOYEUR if defaut)
    )
    signatures: bool = True

    @classmethod
    def depuis(cls, infos_employeur: Optional[Iterable[str]] = None, signatures: bool = True):
        if infos_employeur is None:
            return cls(signatures=signatures)
        return cls(
            infos_employeur=frozenset(c for c in infos_employeur if c in CLES_INFOS_EMPLOYEUR),
            signatures=signatures,
        )


LIBELLES_TYPE_CONTRAT = {
    10: "CDI", 20: "CDD", 29: "CDD", 30: "CDD",
    40: "Stage", 50: "Apprentissage",
}


# ─────────────────────────────────────────────
#  OUTILS DE FORMATAGE
# ─────────────────────────────────────────────

def _echappe(valeur: Any) -> str:
    """Échappe toute donnée destinée au HTML (noms, libellés saisis…)."""
    if valeur is None:
        return ""
    return _html.escape(str(valeur))


def _entier(valeur: Any) -> str:
    """Montant en francs CFA, séparateur de milliers, sans décimale."""
    try:
        nombre = float(valeur or 0)
    except (TypeError, ValueError):
        return ""
    if nombre == 0:
        return ""
    return f"{round(nombre):,}".replace(",", " ")


def _nombre(valeur: Any) -> str:
    """Nombre décimal lisible (heures, jours, bases)."""
    if valeur is None or valeur == "":
        return ""
    try:
        nombre = float(valeur)
    except (TypeError, ValueError):
        return ""
    if nombre == 0:
        return ""
    if abs(nombre - round(nombre)) < 1e-9:
        return f"{round(nombre):,}".replace(",", " ")
    return f"{nombre:,.2f}".replace(",", " ").replace(".", ",")


def _taux(valeur: Any, pourcentage: bool = True) -> str:
    """Met en forme la colonne « Taux ».

    La sémantique de `taux_s` dépend de la nature de la ligne : un pourcentage
    pour les cotisations et retenues (6,3 %), mais un **taux horaire ou
    journalier en francs** pour les lignes de rémunération (1 730,80 F/h). Le
    suffixe « % » ne doit donc apparaître que sur les premières, faute de quoi le
    bulletin afficherait « 1 730,8 % », ce qui n'a aucun sens.
    """
    if valeur is None or valeur == "":
        return ""
    try:
        nombre = float(valeur)
    except (TypeError, ValueError):
        return ""
    if nombre == 0:
        return ""

    if not pourcentage:
        return _nombre(nombre)

    # Les taux sont enregistrés en pourcentage : 0,4 vaut 0,4 %, pas 40 %.
    texte = f"{nombre:.3f}".rstrip("0").rstrip(".")
    return f"{texte.replace('.', ',')} %"


def _date(valeur: Any) -> str:
    if not valeur:
        return "—"
    if isinstance(valeur, datetime):
        return valeur.strftime("%d/%m/%Y")
    try:
        return datetime.strptime(str(valeur)[:10], "%Y-%m-%d").strftime("%d/%m/%Y")
    except ValueError:
        return _echappe(valeur)


def _valeur(source: Any, cle: str) -> Any:
    """Lit un cumul sur un objet Pydantic, un dataclass ou un dictionnaire."""
    if source is None:
        return None
    if isinstance(source, dict):
        return source.get(cle)
    return getattr(source, cle, None)


def _libelle_periode(bulletin: Any) -> str:
    mois = int(getattr(bulletin, "mois", 0) or 0)
    annee = getattr(bulletin, "annee", "")
    if not 1 <= mois <= 12:
        return "—"
    return f"{MOIS_LABELS[mois - 1]} {annee}"


def _champ(source: Any, cle: str) -> Any:
    """Lit un attribut quel que soit le support : objet, dataclass ou dictionnaire.

    `Etablissement.adresse` est une relation vers `AdresseEtablissement` (table
    dédiée), donc un objet ; mais les mêmes données peuvent transiter sous forme
    de dictionnaire selon l'appelant.
    """
    if source is None:
        return None
    if isinstance(source, dict):
        return source.get(cle)
    return getattr(source, cle, None)


def _logo_data_url(dossier: Any) -> Optional[str]:
    """Logo de l'entreprise en data URL, ou `None` s'il n'y en a pas."""
    type_image = getattr(dossier, "logo_type", None)
    contenu = getattr(dossier, "logo", None) if type_image else None
    if not contenu:
        return None
    return f"data:{type_image};base64,{base64.b64encode(contenu).decode('ascii')}"


def _adresse_etablissement(etablissement: Any) -> list[str]:
    """Lignes d'adresse de l'établissement, dans l'ordre d'impression."""
    if etablissement is None:
        return []
    brut = getattr(etablissement, "adresse", None)
    if not brut:
        return []
    if isinstance(brut, str):
        return [brut]

    ville_ligne = " ".join(
        filter(None, [_champ(brut, "code_postal"), _champ(brut, "ville")])
    )
    morceaux = [
        _champ(brut, "adresse_postale"),
        _champ(brut, "adresse_postale2"),
        _champ(brut, "complement_adresse"),
        ville_ligne,
    ]
    return [str(m) for m in morceaux if m]


# ─────────────────────────────────────────────
#  GABARIT HTML
# ─────────────────────────────────────────────

_STYLES = """
@page { size: A4 portrait; margin: 8mm 7mm 9mm 7mm; }
body { font-family: Helvetica, Arial, sans-serif; font-size: 7.5pt;
       color: #000; line-height: 1.3; }
table { width: 100%; }
td, th { border: 0.4pt solid #8a8a8a; padding: 1.1pt 2.2pt; vertical-align: top; }
th { background-color: #ececec; font-weight: bold; }
.groupe th { font-size: 7pt; text-align: center; text-transform: uppercase; }
.pat { background-color: #f6f6f6; }
.num { text-align: right; }
.code { font-family: Courier, monospace; font-size: 7pt; }
.section td { background-color: #dcdcdc; font-weight: bold; font-size: 7pt;
              text-transform: uppercase; }
.total td { background-color: #ededed; font-weight: bold; }
.synthese td { background-color: #f6f6f6; font-weight: bold; }
.net td { background-color: #1a1a1a; color: #ffffff; font-weight: bold;
          font-size: 9.5pt; text-transform: uppercase; }
.entete td { border: 0.8pt solid #000; }
.logo { margin-bottom: 3pt; }
.raison { font-size: 10.5pt; font-weight: bold; text-transform: uppercase; }
.titre-doc { font-size: 12pt; font-weight: bold; text-transform: uppercase;
             text-align: right; }
.periode { font-size: 10pt; font-weight: bold; text-transform: uppercase;
           border: 0.8pt solid #000; padding: 1.2pt 4pt; }
.ident th { background-color: transparent; border: 0; color: #444;
            font-weight: normal; text-align: left; width: 34%; padding-left: 0; }
.ident td { border: 0; font-weight: bold; }
.fort { font-weight: bold; }
.cadre { border: 0.8pt solid #000; margin-top: 5pt; }
.cadre-titre { background-color: #dcdcdc; font-weight: bold; font-size: 7pt;
               text-transform: uppercase; padding: 1.4pt 3pt;
               border-bottom: 0.8pt solid #000; }
.mentions { font-size: 6.5pt; color: #333; text-align: justify; }
.signature { text-align: center; padding-top: 13pt; }
.bloc-salarie th { background-color: #ececec; font-weight: normal; color: #333;
                   white-space: nowrap; width: 13%; }
.saut { page-break-before: always; }
"""


def _lignes_tableau(lignes: Sequence[Any]) -> str:
    """Construit les lignes du tableau des rubriques.

    Le taux n'est présenté en pourcentage que pour les cotisations et retenues :
    sur les lignes de rémunération, c'est un taux horaire ou journalier libellé
    en francs.
    """
    morceaux = []
    for ligne in lignes:
        est_cotisation = str(ligne.code or "").upper() in CODES_COTISATIONS
        morceaux.append(
            "<tr>"
            f'<td class="code">{_echappe(ligne.code)}</td>'
            f"<td>{_echappe(ligne.libelle or ligne.code)}</td>"
            f'<td class="num">{_nombre(ligne.base_s)}</td>'
            f'<td class="num">{_taux(ligne.taux_s, est_cotisation)}</td>'
            f'<td class="num">{_entier(ligne.montant_pr)}</td>'
            f'<td class="num">{_entier(ligne.montant_cs)}</td>'
            f'<td class="num pat">{_nombre(ligne.base_p)}</td>'
            f'<td class="num pat">{_taux(ligne.taux_p, True)}</td>'
            f'<td class="num pat">{_entier(ligne.montant_cp)}</td>'
            "</tr>"
        )
    return "".join(morceaux)


def _corps_bulletin(
    bulletin: Any,
    contrat: Any = None,
    salarie: Any = None,
    etablissement: Any = None,
    dossier: Any = None,
    cumuls: Any = None,
    affichage: Optional[AffichageBulletin] = None,
) -> str:
    """Produit le contenu HTML du bulletin (sans l'habillage du document).

    Séparé de `construire_html_saari` afin de pouvoir enchaîner plusieurs
    bulletins dans un même document PDF.

    `cumuls` est fourni par l'appelant (`services/bulletin_cumuls.compute_bulletin_cumuls`) afin que ce
    module reste sans dépendance au routeur ni à la session de base de données.
    """
    lignes = list(getattr(bulletin, "lignes", None) or [])

    def est_cotisation(code: Any) -> bool:
        return str(code or "").upper() in CODES_COTISATIONS

    def est_net(code: Any) -> bool:
        c = str(code or "").upper()
        return c in CODES_NET or c.startswith("RET_")

    elements_brut = [l for l in lignes if not est_cotisation(l.code) and not est_net(l.code)]
    cotisations = [l for l in lignes if est_cotisation(l.code)]
    retenues = [l for l in lignes if est_net(l.code)]

    cumul_mensuel = getattr(cumuls, "mensuel", None)
    cumul_annuel = getattr(cumuls, "annuel", None)

    # ── En-tête ──────────────────────────────────────────────────────
    affichage = affichage or AffichageBulletin()
    infos = affichage.infos_employeur
    lignes_employeur = []
    if "logo" in infos:
        logo = _logo_data_url(dossier)
        if logo:
            lignes_employeur.append(
                f'<div class="logo"><img src="{logo}" style="max-height:38pt; max-width:130pt"/></div>'
            )
    if "raison_sociale" in infos:
        raison_sociale = (
            getattr(etablissement, "raison_sociale", None)
            or getattr(dossier, "nom_dossier", None)
            or "—"
        )
        lignes_employeur.append(f'<div class="raison">{_echappe(raison_sociale)}</div>')
    if "sigle" in infos and getattr(etablissement, "sigle", None):
        lignes_employeur.append(f"<div>{_echappe(etablissement.sigle)}</div>")
    if "adresse" in infos:
        lignes_employeur.extend(f"<div>{_echappe(l)}</div>" for l in _adresse_etablissement(etablissement))
    for cle, libelle in (("activite", None), ("numero_rccm", "RCCM"), ("telephone", "Tél."),
                         ("email", None), ("site_web", None)):
        valeur = getattr(etablissement, cle, None) if cle in infos else None
        if valeur:
            texte = f"{libelle} : {valeur}" if libelle else valeur
            lignes_employeur.append(f"<div>{_echappe(texte)}</div>")

    mode_paiement = getattr(salarie, "mode_paiement", None)
    reglement = getattr(mode_paiement, "libelle", None) or "—"

    entete = f"""
    <table class="entete">
      <tr>
        <td style="width:57%">
          {''.join(lignes_employeur)}
        </td>
        <td style="width:43%; text-align:right">
          <div class="titre-doc">Bulletin de paie</div>
          <div style="margin-top:3pt"><span class="periode">{_echappe(_libelle_periode(bulletin))}</span></div>
          <table class="ident" style="margin-top:3pt">
            <tr><th style="text-align:right">Payé le</th>
                <td style="text-align:right">{_date(getattr(bulletin, 'date_versement', None))}</td></tr>
            <tr><th style="text-align:right">Règlement</th>
                <td style="text-align:right">{_echappe(reglement)}</td></tr>
          </table>
        </td>
      </tr>
    </table>"""

    # ── Bloc salarié ─────────────────────────────────────────────────
    poste = getattr(contrat, "poste_salaire", None)
    categorie = " / ".join(
        filter(None, [
            getattr(poste, "categorie_professionnelle", None) if poste else None,
            getattr(poste, "echelon_categorie", None) if poste else None,
        ])
    ) or "—"
    type_contrat = LIBELLES_TYPE_CONTRAT.get(
        getattr(contrat, "type_contrat_travail", None), "—"
    )
    horaires = getattr(contrat, "horaires", None)
    if getattr(contrat, "unite_temps", None) == "Jours":
        base_temps = "30,00 jours / mois"
    else:
        base_temps = f"{_nombre(getattr(horaires, 'horaire_travail', None) or 173.33)} heures / mois"

    nom_complet = " ".join(
        filter(None, [
            (getattr(salarie, "nom", "") or "").upper(),
            getattr(salarie, "prenom", "") or "",
        ])
    )

    bloc_salarie = f"""
    <table class="bloc-salarie" style="margin-top:4pt">
      <tr>
        <th>Matricule</th><td class="code">{_echappe(getattr(salarie, 'matricule', None) or '—')}</td>
        <th>Nom et prénoms</th><td colspan="3" class="fort">{_echappe(nom_complet)}</td>
      </tr>
      <tr>
        <th>Emploi</th><td colspan="3">{_echappe(getattr(contrat, 'emploi', None) or '—')}</td>
        <th>Catégorie / échelon</th><td>{_echappe(categorie)}</td>
      </tr>
      <tr>
        <th>Type de contrat</th><td>{_echappe(type_contrat)}</td>
        <th>Date d'entrée</th><td>{_date(getattr(contrat, 'date_debut_contrat', None))}</td>
        <th>Base de temps</th><td>{_echappe(base_temps)}</td>
      </tr>
      <tr>
        <th>N° CNPS salarié</th>
        <td class="code">{_echappe(getattr(salarie, 'numero_securite_sociale', None) or '—')}</td>
        <th>Nationalité</th><td colspan="3">{_echappe(getattr(salarie, 'nationalite', None) or '—')}</td>
      </tr>
    </table>"""

    # ── Tableau des rubriques ────────────────────────────────────────
    tableau = f"""
    <table style="margin-top:4pt">
      <thead>
        <tr class="groupe">
          <th rowspan="2" style="width:11%">Code</th>
          <th rowspan="2">Désignation</th>
          <th colspan="4">Part salariale</th>
          <th colspan="3" class="pat">Part patronale</th>
        </tr>
        <tr class="groupe">
          <th style="width:8%">Base</th><th style="width:7%">Taux</th>
          <th style="width:10%">Gain</th><th style="width:10%">Retenue</th>
          <th class="pat" style="width:8%">Base</th>
          <th class="pat" style="width:7%">Taux</th>
          <th class="pat" style="width:10%">Montant</th>
        </tr>
      </thead>
      <tbody>
        <tr class="section"><td colspan="9">1 — Éléments de salaire brut</td></tr>
        {_lignes_tableau(elements_brut)}
        <tr class="total">
          <td colspan="4">Total salaire brut</td>
          <td class="num">{_entier(getattr(bulletin, 'salaire_brut', 0))}</td>
          <td></td><td class="pat"></td><td class="pat"></td>
          <td class="num pat">{_entier(getattr(bulletin, 'cotisations_patronales', 0))}</td>
        </tr>
        <tr class="section"><td colspan="9">2 — Cotisations et retenues</td></tr>
        {_lignes_tableau(cotisations)}
        <tr class="section"><td colspan="9">3 — Indemnités et retenues diverses</td></tr>
        {_lignes_tableau(retenues) or '<tr><td colspan="9">Néant</td></tr>'}
      </tbody>
      <tfoot>
        <tr class="total">
          <td colspan="4">Total des retenues salariales</td>
          <td></td>
          <td class="num">{_entier(getattr(bulletin, 'cotisations_salariales', 0))}</td>
          <td colspan="3" class="pat"></td>
        </tr>
        <tr class="synthese">
          <td colspan="4">Brut imposable (ITS)</td>
          <td colspan="2" class="num">{_entier(getattr(bulletin, 'net_imposable', 0))}</td>
          <td colspan="3" class="pat"></td>
        </tr>
        <tr class="net">
          <td colspan="4">Net à payer</td>
          <td colspan="2" class="num">{_entier(getattr(bulletin, 'net_a_payer', 0))}</td>
          <td colspan="3" class="pat"></td>
        </tr>
      </tfoot>
    </table>"""

    # ── Cadre des cumuls ─────────────────────────────────────────────
    # Présenté en deux blocs côte à côte : empiler les quatorze lignes fait
    # déborder le bulletin sur une seconde page, alors qu'un mois courant doit
    # tenir sur une seule.
    def cellules_cumul(entree) -> str:
        if entree is None:
            return '<td colspan="3" style="border:0"></td>'
        libelle, cle = entree
        return (
            f"<td>{_echappe(libelle)}</td>"
            f'<td class="num">{_nombre(_valeur(cumul_mensuel, cle))}</td>'
            f'<td class="num">{_nombre(_valeur(cumul_annuel, cle))}</td>'
        )

    moitie = (len(LIGNES_CUMULS) + 1) // 2
    corps_cumuls = "".join(
        "<tr>"
        + cellules_cumul(LIGNES_CUMULS[i])
        + cellules_cumul(LIGNES_CUMULS[i + moitie] if i + moitie < len(LIGNES_CUMULS) else None)
        + "</tr>"
        for i in range(moitie)
    )
    # Congés par année : report de l'année passée, s'il existe, et année en cours.
    def jours(valeur: Any) -> str:
        return f"{_nombre(valeur) or '0'} j"

    corps_conges = "".join(
        f"<tr><td>{_echappe(p.libelle)}</td>"
        f'<td class="num">{jours(p.droits)}</td>'
        f'<td class="num">{jours(p.pris)}</td>'
        f'<td class="num fort">{jours(p.solde)}</td></tr>'
        for p in getattr(cumuls, "conges_par_annee", None) or []
    )
    tableau_conges = f"""
      <table>
        <thead>
          <tr>
            <th style="width:49%">Cumul des congés payés</th><th style="width:17%">Droits</th>
            <th style="width:17%">Pris</th><th style="width:17%">Solde</th>
          </tr>
        </thead>
        <tbody>{corps_conges}</tbody>
      </table>""" if corps_conges else ""
    cadre_cumuls = f"""
    <div class="cadre">
      <div class="cadre-titre">Cumuls</div>
      <table>
        <thead>
          <tr>
            <th style="width:26%">Libellé</th><th style="width:11%">Mensuel</th>
            <th style="width:13%">Annuel</th>
            <th style="width:26%">Libellé</th><th style="width:11%">Mensuel</th>
            <th style="width:13%">Annuel</th>
          </tr>
        </thead>
        <tbody>{corps_cumuls}</tbody>
      </table>
      {tableau_conges}
    </div>"""

    # ── Pied ─────────────────────────────────────────────────────────
    signatures = """
      <table style="margin-top:5pt">
        <tr>
          <td style="border:0; width:50%">
            <div class="signature">Le salarié<br/><span style="font-size:6.5pt">(Signature)</span></div>
          </td>
          <td style="border:0; width:50%">
            <div class="signature">L'employeur<br/><span style="font-size:6.5pt">(Signature et cachet)</span></div>
          </td>
        </tr>
      </table>""" if affichage.signatures else ""
    pied = f"""
    <div class="cadre">
      <div class="cadre-titre">Congés payés</div>
      <table>
        <tr>
          <th style="width:22%">Droits acquis (cumul)</th>
          <td class="num" style="width:16%">{_nombre(_valeur(cumul_annuel, 'conges_acquis'))} j</td>
          <th style="width:18%">Pris ce mois</th>
          <td class="num" style="width:14%">{_nombre(_valeur(cumul_mensuel, 'conges_pris'))} j</td>
          <th style="width:16%">Solde disponible</th>
          <td class="num fort">{_nombre(_valeur(cumul_mensuel, 'conges_solde'))} j</td>
        </tr>
      </table>
      {signatures}
      <div class="mentions" style="padding:2pt 3pt">
        Bulletin à conserver sans limitation de durée. Les cotisations sociales sont
        calculées sur la base des taux en vigueur ; l'impôt sur les traitements et
        salaires est calculé selon le barème progressif et le réduit d'impôt pour
        charges de famille.
      </div>
    </div>"""

    return f"{entete}{bloc_salarie}{tableau}{cadre_cumuls}{pied}"


def _document(corps: str) -> str:
    """Embarque un ou plusieurs corps de bulletin dans un document A4."""
    return (
        '<html><head><meta charset="utf-8"/>'
        f"<style>{_STYLES}</style></head><body>{corps}</body></html>"
    )


def construire_html_saari(
    bulletin: Any,
    contrat: Any = None,
    salarie: Any = None,
    etablissement: Any = None,
    dossier: Any = None,
    cumuls: Any = None,
    affichage: Optional[AffichageBulletin] = None,
) -> str:
    """Document HTML complet d'un bulletin, au format Sage Saari."""
    return _document(_corps_bulletin(
        bulletin, contrat, salarie, etablissement, dossier, cumuls, affichage
    ))


def construire_html_lot_saari(elements: Sequence[dict]) -> str:
    """Document HTML réunissant plusieurs bulletins, un par page.

    `elements` : une suite de dictionnaires acceptés par `_corps_bulletin`
    (`bulletin`, `contrat`, `salarie`, `etablissement`, `dossier`, `cumuls`,
    `affichage`). Le saut de page n'est appliqué qu'à partir du deuxième
    bulletin : sur le premier, il laisserait une page blanche en tête.
    """
    corps = []
    for index, element in enumerate(elements):
        contenu = _corps_bulletin(**element)
        classes = "bulletin saut" if index else "bulletin"
        corps.append(f'<div class="{classes}">{contenu}</div>')
    return _document("".join(corps))


# ─────────────────────────────────────────────
#  CONVERSION EN PDF
# ─────────────────────────────────────────────

def html_vers_pdf(html: str) -> bytes:
    """Convertit un document HTML en PDF (A4), sans dépendance système."""
    from xhtml2pdf import pisa

    tampon = BytesIO()
    resultat = pisa.CreatePDF(
        BytesIO(html.encode("utf-8")), dest=tampon, encoding="utf-8"
    )
    if resultat.err:
        raise RuntimeError(
            f"Échec de la conversion du bulletin en PDF ({resultat.err} erreur(s))."
        )
    return tampon.getvalue()


def generer_pdf_saari(
    bulletin: Any,
    contrat: Any = None,
    salarie: Any = None,
    etablissement: Any = None,
    dossier: Any = None,
    cumuls: Any = None,
    affichage: Optional[AffichageBulletin] = None,
) -> bytes:
    """Bulletin de paie au format Sage Saari, sous forme de PDF."""
    html = construire_html_saari(
        bulletin, contrat, salarie, etablissement, dossier, cumuls, affichage
    )
    return html_vers_pdf(html)


def generer_pdf_lot_saari(elements: Sequence[dict]) -> bytes:
    """Plusieurs bulletins réunis dans un seul PDF, un par page."""
    return html_vers_pdf(construire_html_lot_saari(elements))


def nom_fichier_bulletin(salarie: Any, bulletin: Any, extension: str = "pdf") -> str:
    """Nom de pièce jointe explicite : bulletin_<matricule>_<MM>-<AAAA>.pdf."""
    matricule = str(getattr(salarie, "matricule", "") or "salarie")
    # On neutralise tout caractère susceptible de perturber un en-tête MIME.
    sur = "".join(c for c in matricule if c.isalnum() or c in "-_") or "salarie"
    mois = int(getattr(bulletin, "mois", 0) or 0)
    annee = getattr(bulletin, "annee", "")
    return f"bulletin_paie_{sur}_{mois:02d}-{annee}.{extension}"
