"""Soldes de congés payés : le calcul, une seule fois.

Il était fait deux fois — dans le bulletin et dans l'estimation du départ — avec
un test qui vérifiait qu'ils tombaient d'accord. Il est désormais produit ici et
consommé partout, y compris par l'espace salarié : un troisième calcul ne peut
plus diverger.
"""
from __future__ import annotations

import calendar
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Optional

from sqlalchemy.orm import Session

from app.models.models import Absence, Contrat, SalarieAbsence, VariableRepriseDossier
from app.services.conges_gratification import JOURS_CONGES_PAR_MOIS

#: Seul ce type d'absence, sur la fiche du salarié, consomme des congés payés.
TYPE_ABSENCE_CONGES = "Congés payés"

#: Codes des congés payés dans les variables du mois, selon l'écran de saisie.
CODES_CONGES_PAYES = ("CONGES", "CONGES_PAYES", "CP", "ABS_CP", "ABS_CONGES")

#: Reprise d'un autre logiciel, rattachée à une année N : solde au 31/12/N-1 et
#: jours pris en N avant la bascule.
CODE_REPRISE_SOLDE = "CONGES_SOLDE"
CODE_REPRISE_PRIS = "CONGES_PRIS"


@dataclass(frozen=True)
class CongesPeriode:
    """Part du solde rattachée à une période : droits, jours imputés, reste."""
    droits: float
    pris: float
    solde: float


@dataclass(frozen=True)
class SoldeConges:
    annee: int
    mois: int
    #: Droits ouverts depuis le début de l'ancienneté jusqu'au mois demandé.
    acquis: float
    #: Jours pris depuis le début de l'ancienneté.
    pris: float
    #: Jours pris sur le mois demandé seulement.
    pris_ce_mois: float
    solde: float
    mois_anciennete: int
    debut_anciennete: date
    #: Vrai lorsque le mois demandé précède le début du contrat.
    periode_avant_contrat: bool
    #: Jours restant au 31 décembre précédent, toutes années confondues ; `None`
    #: si le salarié n'avait encore aucun droit ni congé à cette date.
    annee_passee: Optional[CongesPeriode]
    #: Droits ouverts depuis le 1er janvier. La somme des deux soldes vaut `solde`.
    annee_en_cours: CongesPeriode


def _en_date(valeur) -> Optional[date]:
    if valeur is None:
        return None
    if isinstance(valeur, datetime):
        return valeur.date()
    if isinstance(valeur, date):
        return valeur
    try:
        return datetime.strptime(str(valeur)[:10], "%Y-%m-%d").date()
    except (TypeError, ValueError):
        return None


def debut_anciennete(contrat: Contrat, annee: int) -> date:
    """Date de départ de l'ancienneté, à défaut le 1er janvier de l'année.

    La date d'ancienneté prime sur la date de début de contrat : une reprise
    d'ancienneté ne doit pas être ignorée.
    """
    return (
        _en_date(contrat.date_anciennete or contrat.date_debut_contrat)
        or date(annee, 1, 1)
    )


def _ventiler_par_annee(
    acquis: float, pris: float, acquis_avant: float, pris_avant: float,
    avec_reprise: bool = False,
) -> tuple[Optional[CongesPeriode], CongesPeriode]:
    """Sépare le report des années passées des droits de l'année en cours.

    Les jours pris dans l'année consomment d'abord le report, le plus ancien.
    """
    report = acquis_avant - pris_avant
    pris_annee = pris - pris_avant
    pris_sur_report = min(max(report, 0.0), pris_annee)

    def periode(droits: float, jours_pris: float) -> CongesPeriode:
        return CongesPeriode(
            droits=round(droits, 2),
            pris=round(jours_pris, 2),
            solde=round(droits - jours_pris, 2),
        )

    annee_passee = periode(report, pris_sur_report) if avec_reprise or acquis_avant or pris_avant else None
    return annee_passee, periode(acquis - acquis_avant, pris_annee - pris_sur_report)


def est_conge_paye(code: Optional[str]) -> bool:
    """Vrai si ce code d'absence, saisi dans les variables du mois, est un congé payé."""
    return str(code or "").strip().upper() in CODES_CONGES_PAYES


def est_conge_remunere(code: Optional[str]) -> bool:
    """Vrai si l'absence est payée comme un congé, donc sans perte de salaire.

    Couvre les codes des variables du mois et les motifs libres des fiches
    salariés (« CONGES_ANNUELS »…). Un congé sans solde reste déduit.
    """
    motif = str(code or "").upper()
    return est_conge_paye(motif) or ("CONGE" in motif and "SANS" not in motif)


@dataclass(frozen=True)
class RepriseConges:
    """Situation des congés reprise de l'ancien logiciel."""
    #: Année de reprise et solde au 31 décembre précédent ; `None` sans reprise.
    annee: Optional[int]
    solde: float
    #: Jours pris dans l'année avant l'arrivée dans PayOHADA, par année.
    pris: dict[int, float]


def reprise_conges(db: Session, contrat: Contrat, annee: int) -> RepriseConges:
    """Reprise la plus récente applicable à l'année demandée."""
    soldes: dict[int, float] = {}
    pris: dict[int, float] = {}
    lignes = (
        db.query(VariableRepriseDossier)
        .filter(
            VariableRepriseDossier.contrat_id == contrat.id,
            VariableRepriseDossier.code.in_((CODE_REPRISE_SOLDE, CODE_REPRISE_PRIS)),
        )
        .order_by(VariableRepriseDossier.id)
        .all()
    )
    for ligne in lignes:
        if not str(ligne.annee or "").isdigit() or int(ligne.annee) > annee:
            continue
        cible = soldes if ligne.code == CODE_REPRISE_SOLDE else pris
        cible[int(ligne.annee)] = float(ligne.valeur or 0.0)

    annee_reprise = max(soldes, default=None)
    return RepriseConges(
        annee=annee_reprise,
        solde=soldes.get(annee_reprise, 0.0),
        pris={a: j for a, j in pris.items() if annee_reprise is None or a >= annee_reprise},
    )


def _jours_fiche_salarie(
    db: Session, contrat: Contrat, depuis: Optional[date], jusqu_a: date
) -> set[date]:
    """Jours de congés enregistrés sur la fiche du salarié (demandes validées comprises)."""
    jours: set[date] = set()
    absences = db.query(SalarieAbsence).filter(
        SalarieAbsence.salarie_id == contrat.salarie_id,
        SalarieAbsence.type_absence == TYPE_ABSENCE_CONGES,
    )
    for absence in absences:
        debut, fin = _en_date(absence.date_debut_absence), _en_date(absence.date_fin_absence)
        if debut and fin:
            jours |= _jours_entre(max(debut, depuis) if depuis else debut, min(fin, jusqu_a))
    return jours


def _jours_entre(debut: date, fin: date) -> set[date]:
    return {debut + timedelta(days=i) for i in range((fin - debut).days + 1)}


def _heures_par_jour(contrat: Contrat) -> float:
    """Durée d'une journée de travail : même règle que le moteur (`heuresParJour`)."""
    horaires = contrat.horaires
    if horaires:
        hebdo = contrat.jours_hebdomadaires
        jours = float((hebdo.jours_hebdo if hebdo else None) or 5.0)
        if horaires.horaire_hebdo:
            return round(float(horaires.horaire_hebdo) / jours, 4)
        if horaires.horaire_travail:
            return round(float(horaires.horaire_travail) * 12 / 52 / jours, 4)
    return 8.0


def _jours_variables_du_mois(
    db: Session, contrat: Contrat, jours_fiche: set[date]
) -> dict[tuple[int, int], float]:
    """Congés saisis dans les variables d'un mois, par (année, mois).

    Un congé déjà enregistré sur la fiche du salarié n'est pas compté une
    seconde fois : seuls les jours qui n'y figurent pas sont retenus.
    """
    totaux: dict[tuple[int, int], float] = {}
    for absence in db.query(Absence).filter(Absence.contrat_id == contrat.id):
        if not est_conge_paye(absence.code) or not absence.mois or not str(absence.annee or "").isdigit():
            continue
        periode = (int(absence.annee), int(absence.mois))
        debut, fin = _en_date(absence.date_debut), _en_date(absence.date_fin)
        dates = _jours_entre(debut, fin) if debut and fin else set()

        jours = float(absence.nbr_jour_by_user or 0.0)
        if not jours and absence.nbr_heure_by_user:
            jours = absence.nbr_heure_by_user / _heures_par_jour(contrat)
        jours = jours or float(len(dates))

        if dates:
            jours *= len(dates - jours_fiche) / len(dates)
        else:
            jours -= sum((j.year, j.month) == periode for j in jours_fiche)
        totaux[periode] = totaux.get(periode, 0.0) + max(0.0, jours)
    return totaux


def solde_conges(db: Session, contrat: Contrat, annee: int, mois: int) -> SoldeConges:
    """Droits acquis, jours pris et solde à la fin du mois demandé.

    Avec une reprise, tout ce qui précède l'année de reprise est remplacé par
    le solde repris : ni droits ni congés antérieurs ne sont recomptés.
    """
    debut = debut_anciennete(contrat, annee)
    mois_anciennete = max(0, (annee - debut.year) * 12 + (mois - debut.month) + 1)

    reprise = reprise_conges(db, contrat, annee)
    depuis = date(reprise.annee, 1, 1) if reprise.annee else None
    debut_droits = debut
    if depuis:
        date_connue = contrat.date_anciennete or contrat.date_debut_contrat
        debut_droits = max(debut, depuis) if date_connue else depuis

    def acquis_a(annee_fin: int, mois_fin: int) -> float:
        nb_mois = (annee_fin - debut_droits.year) * 12 + (mois_fin - debut_droits.month) + 1
        return round(reprise.solde + max(0, nb_mois) * JOURS_CONGES_PAR_MOIS, 2)

    fin_reference = date(annee, mois, calendar.monthrange(annee, mois)[1])
    jours_fiche = _jours_fiche_salarie(db, contrat, depuis, fin_reference)
    par_mois = {
        periode: jours
        for periode, jours in _jours_variables_du_mois(db, contrat, jours_fiche).items()
        if periode <= (annee, mois) and (depuis is None or periode[0] >= depuis.year)
    }
    for jour in jours_fiche:
        periode = (jour.year, jour.month)
        par_mois[periode] = par_mois.get(periode, 0.0) + 1

    pris = sum(par_mois.values()) + sum(reprise.pris.values())
    pris_avant = sum(j for (a, _), j in par_mois.items() if a < annee) + sum(
        j for a, j in reprise.pris.items() if a < annee
    )
    acquis = acquis_a(annee, mois)
    annee_passee, annee_en_cours = _ventiler_par_annee(
        acquis, pris, acquis_a(annee - 1, 12), pris_avant, avec_reprise=reprise.annee is not None,
    )

    return SoldeConges(
        annee=annee,
        mois=mois,
        acquis=acquis,
        pris=round(pris, 2),
        pris_ce_mois=round(par_mois.get((annee, mois), 0.0), 2),
        solde=round(acquis - pris, 2),
        mois_anciennete=mois_anciennete,
        debut_anciennete=debut,
        periode_avant_contrat=mois_anciennete <= 0,
        annee_passee=annee_passee,
        annee_en_cours=annee_en_cours,
    )
