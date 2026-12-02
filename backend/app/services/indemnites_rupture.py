"""Indemnités de rupture et de décès — réglementation ivoirienne.

Textes appliqués :

* **Décret n° 2017-210 du 30 mars 2017** (qui abroge le décret n° 96-201 du
  7 mars 1996) — indemnité de licenciement et de départ à la retraite :
  - art. 2 : au moins **un an de service effectif** et **absence de faute lourde** ;
  - art. 4 et 5 : barème **30 %** jusqu'à 5 ans, **35 %** de 6 à 10 ans,
    **40 %** au-delà, sur le **salaire global mensuel moyen des 12 mois** ;
    les fractions d'année sont retenues en **mois complets** (mois inférieur) ;
  - art. 5 : le départ à la retraite est indemnisé dans les conditions de
    l'article 4 ;
  - frais funéraires (décès) : **3 ×** le SMHC jusqu'à 5 ans, **4 ×** de 6 à
    10 ans, **6 ×** au-delà.

* **Code du travail (loi n° 2015-532), art. 15.8** — indemnité de fin de CDD :
  **3 %** du total des rémunérations brutes perçues pendant le contrat.

Les calculs sont exécutés par le moteur de paie (sidecar Go, gRPC) ; ce module
en expose l'interface Python historique, les référentiels (motifs, taux) et
les utilitaires de dates servant à préparer les saisies.
"""
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Optional, Sequence

from app.moteur import appeler, pb

# ─────────────────────────────────────────────
#  CONSTANTES RÉGLEMENTAIRES
# ─────────────────────────────────────────────

#: Barème de l'article 4 (30 % / 35 % / 40 %) : porté par le moteur.

#: Ancienneté minimale ouvrant droit à l'indemnité (art. 2), en mois.
ANCIENNETE_MINIMUM_MOIS = 12

#: Limites des tranches pour les frais funéraires, en mois.
LIMITE_FRAIS_FUNERAIRES_TRANCHE_1 = 60    # 5 ans
LIMITE_FRAIS_FUNERAIRES_TRANCHE_2 = 120   # 10 ans

#: Multiplicateurs des frais funéraires appliqués au SMHC mensuel.
MULTIPLICATEURS_FRAIS_FUNERAIRES = {
    "jusqu_a_5_ans": 3,
    "de_6_a_10_ans": 4,
    "au_dela_de_10_ans": 6,
}

#: Taux légal de l'indemnité de fin de CDD (art. 15.8).
TAUX_FIN_CDD = 0.03

#: Motifs pour lesquels l'indemnité de fin de CDD n'est pas due.
MOTIFS_EXCLUSION_FIN_CDD = {
    "refus_cdi_equivalent": (
        "Refus d'un CDI pour le même emploi ou un emploi similaire "
        "à rémunération au moins équivalente"
    ),
    "rupture_initiative_salarie": "Rupture anticipée à l'initiative du salarié",
    "faute_lourde": "Rupture consécutive à une faute lourde du salarié",
    "cdi_conclu": "Un CDI a été conclu à l'issue du CDD",
}

#: Motifs pour lesquels l'indemnité de fin de CDD est due sans réserve.
MOTIFS_FIN_CDD_DUE = {
    "terme_normal_sans_cdi": "Terme normal du contrat, sans conclusion d'un CDI",
}

#: Motifs nécessitant une vérification juridique manuelle.
MOTIFS_FIN_CDD_A_VERIFIER = {
    "autre": "Situation particulière à vérifier juridiquement",
}


# ─────────────────────────────────────────────
#  OUTILS DE DATE
# ─────────────────────────────────────────────

def _en_date(valeur) -> Optional[date]:
    """Convertit une date, un datetime ou une chaîne ISO en `date`."""
    if valeur is None or valeur == "":
        return None
    if isinstance(valeur, datetime):
        return valeur.date()
    if isinstance(valeur, date):
        return valeur
    if isinstance(valeur, str):
        try:
            return datetime.strptime(valeur[:10], "%Y-%m-%d").date()
        except ValueError:
            return None
    return None


def anciennete_en_mois(debut, fin) -> int:
    """Ancienneté en **mois complets**, arrondie au mois inférieur.

    Reproduit la sémantique de `DATEDIF(debut; fin; "m")`, retenue par le
    décret n° 2017-210 (art. 4) : un mois n'est compté que s'il est révolu.
    """
    d, f = _en_date(debut), _en_date(fin)
    if d is None or f is None or f < d:
        return 0
    mois = (f.year - d.year) * 12 + (f.month - d.month)
    if f.day < d.day:
        mois -= 1
    return max(0, mois)


def jours_service_360(debut, fin) -> int:
    """Jours de service en **année commerciale de 360 jours** (12 × 30).

    Utilisé pour le prorata de la gratification annuelle :
    `(années × 360) + (mois × 30) + (jours plafonnés à 30)`, bornes incluses.
    """
    d, f = _en_date(debut), _en_date(fin)
    if d is None or f is None or f < d:
        return 0
    jours = (
        (f.year - d.year) * 360
        + (f.month - d.month) * 30
        + (min(f.day, 30) - min(d.day, 30))
        + 1
    )
    return max(0, jours)


# ─────────────────────────────────────────────
#  INDEMNITÉ DE LICENCIEMENT / DÉPART À LA RETRAITE
# ─────────────────────────────────────────────

@dataclass
class TrancheIndemnite:
    """Détail d'une tranche du barème (pour affichage sur le bulletin de STC)."""
    libelle: str
    mois_retenus: float
    annees_equivalentes: float
    taux: float
    salaire_reference: float
    montant: float


@dataclass
class ResultatIndemniteRupture:
    """Résultat d'un calcul d'indemnité de licenciement ou de retraite."""
    anciennete_mois: int
    anciennete_annees: float
    salaire_global_moyen: float
    total_salaires_retenus: float
    nombre_salaires_retenus: int
    eligible: bool
    motif_ineligibilite: Optional[str]
    tranches: list[TrancheIndemnite] = field(default_factory=list)
    montant: float = 0.0


def _salaires_pb(salaires: Sequence[Optional[float]]):
    """Mois renseignés ; un mois `None` ou vide est écarté par le moteur."""
    return [
        pb.ValeurOptionnelle(valeur=float(s)) if s is not None and s != "" else pb.ValeurOptionnelle()
        for s in salaires
    ]


def _tranches(reponse) -> list[TrancheIndemnite]:
    return [
        TrancheIndemnite(
            libelle=t.libelle, mois_retenus=t.mois_retenus,
            annees_equivalentes=t.annees_equivalentes, taux=t.taux,
            salaire_reference=t.salaire_reference, montant=t.montant,
        )
        for t in reponse.tranches
    ]


def calculer_indemnite_rupture(
    salaires_12_mois: Sequence[Optional[float]],
    anciennete_mois: int,
    *,
    faute_lourde: bool = False,
    depart_retraite: bool = False,
    anciennete_minimum_requise: bool = True,
) -> ResultatIndemniteRupture:
    """Indemnité de licenciement (art. 4) ou de départ à la retraite (art. 5).

    Barème par tranches d'ancienneté sur le **salaire global mensuel moyen des
    12 derniers mois** : 30 % jusqu'à 5 ans, 35 % de 6 à 10 ans, 40 % au-delà,
    les fractions d'année étant converties en années équivalentes (`mois / 12`).
    """
    r = appeler("CalculerIndemniteRupture", pb.IndemniteRuptureRequest(
        salaires_12_mois=_salaires_pb(salaires_12_mois),
        anciennete_mois=int(anciennete_mois or 0),
        faute_lourde=bool(faute_lourde),
        depart_retraite=bool(depart_retraite),
        anciennete_minimum_requise=bool(anciennete_minimum_requise),
    ))
    return ResultatIndemniteRupture(
        anciennete_mois=r.anciennete_mois,
        anciennete_annees=r.anciennete_annees,
        salaire_global_moyen=r.salaire_global_moyen,
        total_salaires_retenus=r.total_salaires_retenus,
        nombre_salaires_retenus=r.nombre_salaires_retenus,
        eligible=r.eligible,
        motif_ineligibilite=r.motif_ineligibilite if r.HasField("motif_ineligibilite") else None,
        tranches=_tranches(r),
        montant=r.montant,
    )


# ─────────────────────────────────────────────
#  INDEMNITÉ DE DÉCÈS
# ─────────────────────────────────────────────

@dataclass
class ResultatIndemniteDeces:
    """Indemnité de décès et participation aux frais funéraires."""
    anciennete_mois: int
    salaire_global_moyen: float
    eligible: bool
    motif_eligibilite: str
    indemnite_rupture: float
    tranches: list[TrancheIndemnite] = field(default_factory=list)
    multiplicateur_frais_funeraires: int = 0
    smhc_mensuel: float = 0.0
    frais_funeraires: float = 0.0
    total: float = 0.0


def multiplicateur_frais_funeraire(anciennete_mois: int) -> int:
    """3 × le SMHC jusqu'à 5 ans, 4 × de 6 à 10 ans, 6 × au-delà."""
    return calculer_indemnite_deces([], anciennete_mois, 0.0).multiplicateur_frais_funeraires


def calculer_indemnite_deces(
    salaires_12_mois: Sequence[Optional[float]],
    anciennete_mois: int,
    smhc_mensuel: float,
    *,
    conditions_retraite_remplies: bool = False,
) -> ResultatIndemniteDeces:
    """Droits des ayants droit en cas de décès du salarié.

    L'indemnité due est **équivalente à l'indemnité de licenciement** dès lors
    que le salarié totalise au moins un an d'ancienneté **ou** remplissait les
    conditions d'un départ à la retraite. Les frais funéraires sont calculés
    séparément, même lorsque l'indemnité n'est pas due.
    """
    r = appeler("CalculerIndemniteDeces", pb.IndemniteDecesRequest(
        salaires_12_mois=_salaires_pb(salaires_12_mois),
        anciennete_mois=int(anciennete_mois or 0),
        smhc_mensuel=float(smhc_mensuel or 0.0),
        conditions_retraite_remplies=bool(conditions_retraite_remplies),
    ))
    return ResultatIndemniteDeces(
        anciennete_mois=r.anciennete_mois,
        salaire_global_moyen=r.salaire_global_moyen,
        eligible=r.eligible,
        motif_eligibilite=r.motif_eligibilite,
        indemnite_rupture=r.indemnite_rupture,
        tranches=_tranches(r),
        multiplicateur_frais_funeraires=r.multiplicateur_frais_funeraires,
        smhc_mensuel=r.smhc_mensuel,
        frais_funeraires=r.frais_funeraires,
        total=r.total,
    )


# ─────────────────────────────────────────────
#  INDEMNITÉ DE FIN DE CDD (art. 15.8)
# ─────────────────────────────────────────────

@dataclass
class ResultatFinCdd:
    """Indemnité de fin de contrat à durée déterminée."""
    total_brut_cdd: float
    taux: float
    indemnite_theorique: float
    eligible: bool
    motif: str
    indemnite_due: float


def calculer_indemnite_fin_cdd(
    total_brut_cdd: float,
    motif_fin: str,
    *,
    total_brut_saisi: Optional[float] = None,
) -> ResultatFinCdd:
    """Indemnité de fin de CDD : 3 % du total des rémunérations brutes du contrat.

    `motif_fin` doit valoir l'une des clés de `MOTIFS_FIN_CDD_DUE`,
    `MOTIFS_EXCLUSION_FIN_CDD` ou `MOTIFS_FIN_CDD_A_VERIFIER`. Un motif inconnu
    n'attribue rien automatiquement, mais le montant théorique est retourné.
    """
    r = appeler("CalculerIndemniteFinCdd", pb.IndemniteFinCddRequest(
        total_brut_cdd=float(total_brut_cdd or 0.0),
        motif_fin=motif_fin or "",
    ))
    return ResultatFinCdd(
        total_brut_cdd=r.total_brut_cdd, taux=r.taux,
        indemnite_theorique=r.indemnite_theorique, eligible=r.eligible,
        motif=r.motif, indemnite_due=r.indemnite_due,
    )
