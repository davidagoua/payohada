"""Régime fiscal et social des primes (Côte d'Ivoire).

Par défaut une prime est soumise en totalité à l'ITS et à la CNPS. Les
exceptions sont réglées par rubrique dans le plan de paie :

* **frais d'emploi** — article 116-1° du CGI : exonérés d'ITS dans la limite de
  10 % de la rémunération totale, tous forfaits confondus, et seulement s'ils
  sont utilisés conformément à leur objet (`Prime.frais_justifies`) ;
* **franchises CNPS** — panier, salissure, tenue, outillage : seule la part
  au-dessus de n fois le SMIG horaire est cotisée ;
* **frais réels** — remboursements sur pièces, hors des deux bases ;
* **transport** — hors du brut et des bases, voir `app.services.transport`.
"""
from typing import Iterable, Mapping, NamedTuple, Optional

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.models.models import PlanPaie

ITS_IMPOSABLE = "IMPOSABLE"
ITS_FORFAIT = "FORFAIT_10"
CNPS_SOUMIS = "SOUMIS"
CNPS_FRANCHISE = "FRANCHISE"
#: Valeurs communes aux deux régimes.
FRAIS_REELS = "FRAIS_REELS"
TRANSPORT = "TRANSPORT"

REGIMES_ITS = (ITS_IMPOSABLE, ITS_FORFAIT, FRAIS_REELS, TRANSPORT)
REGIMES_CNPS = (CNPS_SOUMIS, CNPS_FRANCHISE, FRAIS_REELS, TRANSPORT)

#: Part de la rémunération totale exonérée au titre des frais d'emploi.
TAUX_FORFAIT = ("FRAIS_EMPLOI_TAUX", 10.0)
SMIG_MENSUEL = ("SMIG", 75_000.0)
HEURES_MENSUELLES = 173.33


class RegimePrime(NamedTuple):
    its: str = ITS_IMPOSABLE
    cnps: str = CNPS_SOUMIS
    #: Franchise CNPS, en nombre de SMIG horaires.
    franchise_heures: float = 0.0
    #: Franchise due par unité (un panier) et non une fois par mois.
    par_unite: bool = False


class AjustementBases(NamedTuple):
    """À ajouter au brut pour obtenir chaque base."""
    its: float
    cnps: float
    #: Frais d'emploi exonérés, après application du plafond commun.
    forfait_exonere: float


def _code(prime) -> str:
    return (prime.code or "").strip().upper()


def regimes_des_primes(db: Session, primes: Iterable, pays: str = "CI") -> dict[str, RegimePrime]:
    """Régimes des rubriques du plan de paie utilisées par ces primes."""
    codes = {_code(prime) for prime in primes} - {""}
    if not codes:
        return {}
    postes = db.query(PlanPaie).filter(
        PlanPaie.pays == pays, func.upper(PlanPaie.code).in_(codes)
    ).all()
    return {
        poste.code.strip().upper(): RegimePrime(
            its=poste.regime_its or ITS_IMPOSABLE,
            cnps=poste.regime_cnps or CNPS_SOUMIS,
            franchise_heures=poste.franchise_cnps_heures or 0.0,
            par_unite=bool(poste.franchise_cnps_par_unite),
        )
        for poste in postes
    }


def codes_transport(regimes: Mapping[str, RegimePrime]) -> set[str]:
    """Rubriques que le plan de paie classe en transport."""
    return {code for code, regime in regimes.items() if regime.its == TRANSPORT}


def evaluer_bases(
    *,
    brut: float,
    avantages_en_nature: float,
    primes: Iterable,
    regimes: Mapping[str, RegimePrime],
    taux_forfait: float,
    smig_mensuel: float,
) -> AjustementBases:
    """Écart entre le brut du bulletin et les bases de l'ITS et de la CNPS.

    `brut` comprend les primes et les avantages en nature, mais ni le transport
    ni la dotation téléphonique, qui restent hors de toutes les bases.
    """
    forfaits = frais_reels_its = frais_reels_cnps = 0.0
    # Franchise mensuelle : une seule par rubrique, même saisie en plusieurs fois.
    par_rubrique: dict[str, list[float]] = {}

    for prime in primes:
        code = _code(prime)
        regime = regimes.get(code)
        if regime is None:
            continue
        montant = max(0.0, prime.montant or 0.0)
        justifie = bool(getattr(prime, "frais_justifies", False))

        if justifie and regime.its == ITS_FORFAIT:
            forfaits += montant
        elif justifie and regime.its == FRAIS_REELS:
            frais_reels_its += montant

        if justifie and regime.cnps == FRAIS_REELS:
            frais_reels_cnps += montant
        elif regime.cnps == CNPS_FRANCHISE:
            cumul = par_rubrique.setdefault(code, [0.0, 0.0])
            cumul[0] += montant
            cumul[1] += max(0.0, getattr(prime, "nombre", None) or 0.0)

    smig_horaire = smig_mensuel / HEURES_MENSUELLES
    franchises = 0.0
    for code, (montant, nombre) in par_rubrique.items():
        regime = regimes[code]
        unites = nombre if regime.par_unite else 1.0
        franchises += min(montant, regime.franchise_heures * smig_horaire * unites)

    # Rémunération totale en espèces, hors transport, téléphone et remboursements.
    remuneration = max(0.0, brut - avantages_en_nature - frais_reels_its)
    forfait_exonere = min(forfaits, remuneration * taux_forfait / 100.0)

    return AjustementBases(
        its=-forfait_exonere - frais_reels_its,
        cnps=-franchises - frais_reels_cnps,
        forfait_exonere=forfait_exonere,
    )
