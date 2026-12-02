"""Congés payés et gratification annuelle — réglementation ivoirienne.

Textes appliqués :

* **Code du travail (loi n° 2015-532), art. 25.1 et 25.2** — acquisition de
  **2,2 jours ouvrables par mois** de service effectif, majorations
  d'ancienneté.
* **Convention collective interprofessionnelle, art. 71 et 72** — salaire
  journalier = salaire mensuel moyen / 30 ; indemnité calculée sur les jours
  **calendaires**.
* **Décret n° 98-39 du 28 janvier 1998, art. 12, 14 et 16** — allocation
  principale égale à **1/12** de la rémunération totale de la période de
  référence ; les jours restants sont valorisés au prorata.
* **Convention collective interprofessionnelle, art. 53** — gratification
  annuelle au moins égale aux **3/4 du salaire minimum conventionnel mensuel**
  de la catégorie, proratisée selon le temps de service (année de 360 jours).

Les calculs sont exécutés par le moteur de paie (sidecar Go, gRPC) ; ce module
en expose l'interface Python historique et les référentiels. Les constantes
ci-dessous servent aux estimations de solde (fiche salarié, cumuls) et doivent
rester alignées sur celles du moteur (`moteur-paie/internal/calcul/conges.go`).
"""
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Optional, Sequence

from app.moteur import appeler, pb
from app.services.indemnites_rupture import _en_date, jours_service_360

# ─────────────────────────────────────────────
#  CONSTANTES
# ─────────────────────────────────────────────

#: Jours ouvrables acquis par mois de service effectif.
#:
#: Le minimum légal est de 2,2 jours (Code du travail, art. 25.1). La
#: convention collective applicable en accorde 2,5 : une disposition plus
#: favorable au salarié, qui prévaut sur le minimum légal. C'est cette valeur
#: qui fait foi dans toute l'application ; elle est importée par le calcul du
#: bulletin et par l'estimation du solde de congés au départ, afin qu'une
#: modification ne puisse pas en laisser une copie divergente ailleurs.
JOURS_CONGES_PAR_MOIS = 2.5

#: Minimum légal, conservé pour référence et pour les contrôles.
JOURS_CONGES_PAR_MOIS_LEGAL = 2.2

#: Diviseur du salaire mensuel pour obtenir le salaire journalier (art. 71).
DIVISEUR_SALAIRE_JOURNALIER = 30

#: Coefficient de conversion jours ouvrables → jours calendaires.
#: 24 jours ouvrables correspondent à 30 jours calendaires (24 × 1,25 = 30).
COEFFICIENT_OUVRABLES_CALENDAIRES = 1.25

#: Fraction de la rémunération totale constituant l'allocation principale
#: (décret n° 98-39, art. 12).
FRACTION_ALLOCATION_PRINCIPALE = 1.0 / 12.0

#: Majorations d'ancienneté (0 à 8 jours) : portées par le moteur.

#: Méthodes de valorisation de l'indemnité de congés.
METHODE_CONVENTIONNELLE = "conventionnelle"
METHODE_DECRET = "decret"
METHODES_CONGEES = (METHODE_CONVENTIONNELLE, METHODE_DECRET)

#: Taux minimal de la gratification annuelle (art. 53).
TAUX_GRATIFICATION_MINIMUM = 0.75

#: Base annuelle conventionnelle pour le prorata.
BASE_ANNUELLE_JOURS = 360

#: Jours conventionnels par mois.
JOURS_CONVENTIONNELS_PAR_MOIS = 30


# ─────────────────────────────────────────────
#  CONGÉS PAYÉS
# ─────────────────────────────────────────────

def majoration_anciennete(annees_revolues: float) -> int:
    """Jours de congés supplémentaires acquis au titre de l'ancienneté.

    Barème : < 5 ans → 0 ; 5 à < 10 → 1 ; 10 à < 15 → 2 ; 15 à < 20 → 3 ;
    20 à < 25 → 5 ; 25 à < 30 → 7 ; ≥ 30 → 8.
    """
    return calculer_conges_payes([], 0, anciennete_annees=annees_revolues).jours_anciennete_indicatifs


@dataclass
class ResultatConges:
    """Droits acquis et valorisation de l'indemnité de congés payés."""
    remuneration_totale: float
    nombre_mois_remuneres: int
    salaire_mensuel_moyen: float
    salaire_journalier: float
    mois_service: float
    jours_principaux_acquis: float
    jours_supplementaires: float
    total_jours_acquis: float
    jours_pris: float
    solde_jours_ouvrables: float
    solde_jours_calendaires: float
    jours_anciennete_indicatifs: int
    #: Montant par la méthode conventionnelle (art. 71-72).
    montant_conventionnel: float
    #: Montant par la méthode du décret n° 98-39 (art. 12, 14, 16).
    montant_decret: float
    methode_retenue: str
    montant_retenu: float
    allocation_principale: float = 0.0
    comparaison: str = ""
    alertes: list[str] = field(default_factory=list)


def calculer_conges_payes(
    remunerations: Sequence[Optional[float]],
    mois_service: float,
    *,
    jours_supplementaires: float = 0.0,
    jours_pris: float = 0.0,
    anciennete_annees: float = 0.0,
    methode: str = METHODE_CONVENTIONNELLE,
    montant_manuel: Optional[float] = None,
) -> ResultatConges:
    """Calcule les droits à congés et l'indemnité correspondante.

    `remunerations` : les mois de la période de référence (les valeurs `None`
    sont ignorées). `mois_service` : mois de service effectif ouvrant droit.
    `methode` : `conventionnelle` (art. 71-72) ou `decret` (décret n° 98-39).
    `montant_manuel` : court-circuite le calcul lorsqu'un montant a déjà été
    validé par le gestionnaire.
    """
    requete = pb.CongesPayesRequest(
        remunerations=[
            pb.ValeurOptionnelle(valeur=float(r)) if r is not None and r != "" else pb.ValeurOptionnelle()
            for r in remunerations
        ],
        mois_service=float(mois_service or 0),
        jours_supplementaires=float(jours_supplementaires or 0),
        jours_pris=float(jours_pris or 0),
        anciennete_annees=float(anciennete_annees or 0),
        methode=methode or "",
    )
    if montant_manuel is not None:
        requete.montant_manuel = float(montant_manuel)
    r = appeler("CalculerCongesPayes", requete)
    return ResultatConges(
        remuneration_totale=r.remuneration_totale,
        nombre_mois_remuneres=r.nombre_mois_remuneres,
        salaire_mensuel_moyen=r.salaire_mensuel_moyen,
        salaire_journalier=r.salaire_journalier,
        mois_service=r.mois_service,
        jours_principaux_acquis=r.jours_principaux_acquis,
        jours_supplementaires=r.jours_supplementaires,
        total_jours_acquis=r.total_jours_acquis,
        jours_pris=r.jours_pris,
        solde_jours_ouvrables=r.solde_jours_ouvrables,
        solde_jours_calendaires=r.solde_jours_calendaires,
        jours_anciennete_indicatifs=r.jours_anciennete_indicatifs,
        montant_conventionnel=r.montant_conventionnel,
        montant_decret=r.montant_decret,
        methode_retenue=r.methode_retenue,
        montant_retenu=r.montant_retenu,
        allocation_principale=r.allocation_principale,
        comparaison=r.comparaison,
        alertes=list(r.alertes),
    )


def droits_conges_acquis(
    mois_service: float,
    *,
    jours_supplementaires: float = 0.0,
    jours_pris: float = 0.0,
) -> dict:
    """Raccourci : droits acquis, solde ouvrable et solde calendaire."""
    r = calculer_conges_payes(
        [], mois_service, jours_supplementaires=jours_supplementaires, jours_pris=jours_pris,
    )
    return {
        "jours_principaux_acquis": r.jours_principaux_acquis,
        "total_jours_acquis": r.total_jours_acquis,
        "solde_jours_ouvrables": r.solde_jours_ouvrables,
        "solde_jours_calendaires": r.solde_jours_calendaires,
    }


# ─────────────────────────────────────────────
#  GRATIFICATION ANNUELLE (art. 53)
# ─────────────────────────────────────────────

@dataclass
class ResultatGratification:
    """Gratification annuelle (prime de fin d'année)."""
    smhc_mensuel: float
    jours_service: float
    prorata: float
    minimum_annuel_temps_plein: float
    minimum_conventionnel_proratise: float
    montant_par_taux_entreprise: float
    montant_fixe_entreprise_proratise: float
    meilleur_montant_entreprise: float
    gratification_retenue: float
    alertes: list[str] = field(default_factory=list)


def calculer_gratification(
    smhc_mensuel: float,
    jours_service: float,
    *,
    taux_entreprise: float = 0.0,
    montant_fixe_annuel_entreprise: float = 0.0,
    jours_a_deduire: float = 0.0,
) -> ResultatGratification:
    """Gratification annuelle minimale et avantages d'entreprise éventuels.

    Le minimum conventionnel se calcule sur le **salaire minimum conventionnel
    mensuel de la catégorie** (SMHC) : `SMHC × 75 %`, proratisé au temps de
    service sur une base de 360 jours. Le montant le plus favorable au salarié
    entre ce minimum et l'avantage d'entreprise (taux ou montant fixe) est retenu.
    """
    r = appeler("CalculerGratification", pb.GratificationRequest(
        smhc_mensuel=float(smhc_mensuel or 0.0),
        jours_service=float(jours_service or 0),
        taux_entreprise=float(taux_entreprise or 0.0),
        montant_fixe_annuel_entreprise=float(montant_fixe_annuel_entreprise or 0.0),
        jours_a_deduire=float(jours_a_deduire or 0),
    ))
    return ResultatGratification(
        smhc_mensuel=r.smhc_mensuel,
        jours_service=r.jours_service,
        prorata=r.prorata,
        minimum_annuel_temps_plein=r.minimum_annuel_temps_plein,
        minimum_conventionnel_proratise=r.minimum_conventionnel_proratise,
        montant_par_taux_entreprise=r.montant_par_taux_entreprise,
        montant_fixe_entreprise_proratise=r.montant_fixe_entreprise_proratise,
        meilleur_montant_entreprise=r.meilleur_montant_entreprise,
        gratification_retenue=r.gratification_retenue,
        alertes=list(r.alertes),
    )


def jours_service_annuels(
    date_embauche,
    date_sortie,
    annee: int,
) -> int:
    """Jours de service retenus dans `annee`, bornés à 360.

    La période prise en compte va du 1er janvier (ou de l'embauche si elle est
    postérieure) au 31 décembre (ou à la sortie si elle est antérieure).
    """
    debut = _en_date(date_embauche)
    sortie = _en_date(date_sortie)
    premier = date(annee, 1, 1)
    dernier = date(annee, 12, 31)

    borne_debut = max(debut, premier) if debut else premier
    borne_fin = min(sortie, dernier) if sortie else dernier

    if borne_fin < borne_debut:
        return 0
    return min(jours_service_360(borne_debut, borne_fin), BASE_ANNUELLE_JOURS)


def jours_depuis_mois(mois: float) -> float:
    """Convertit un nombre de mois en jours conventionnels (30 jours/mois)."""
    return max(0.0, float(mois or 0.0)) * JOURS_CONVENTIONNELS_PAR_MOIS
