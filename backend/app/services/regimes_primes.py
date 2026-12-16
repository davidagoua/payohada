"""Régime fiscal et social des primes, lu dans le plan de paie.

Par défaut une prime est soumise en totalité à l'ITS et à la CNPS ; les
exceptions (frais d'emploi, franchises CNPS, frais réels, transport) sont
réglées par rubrique. Les règles elles-mêmes sont appliquées par le moteur :
voir `moteur-paie/internal/calcul/primes.go`.
"""
from typing import Iterable

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.models.models import PlanPaie
from app.moteur import pb


def _code(prime) -> str:
    return (prime.code or "").strip().upper()


def regimes_des_primes(db: Session, primes: Iterable, pays: str = "CI") -> dict:
    """Régimes (code → message du moteur) des rubriques utilisées par ces primes."""
    codes = {_code(prime) for prime in primes} - {""}
    if not codes:
        return {}
    postes = db.query(PlanPaie).filter(
        PlanPaie.pays == pays, func.upper(PlanPaie.code).in_(codes),
    ).order_by(PlanPaie.id)
    return {
        poste.code.strip().upper(): pb.RegimePrime(
            its=poste.regime_its or "",
            cnps=poste.regime_cnps or "",
            franchise_heures=float(poste.franchise_cnps_heures or 0.0),
            par_unite=bool(poste.franchise_cnps_par_unite),
        )
        for poste in postes
    }


def ajouter_primes(requete, primes: Iterable, regimes: dict) -> None:
    """Ajoute les primes et leur régime à une requête de bulletin ou de simulation."""
    for prime in primes:
        p = requete.primes.add(
            code=prime.code or "",
            montant=float(prime.montant or 0.0),
            frais_justifies=bool(prime.frais_justifies),
            nombre=float(prime.nombre or 0.0),
        )
        if prime.libelle is not None:
            p.libelle = prime.libelle
        if prime.base is not None:
            p.base = float(prime.base)
        if prime.taux is not None:
            p.taux = float(prime.taux)
        regime = regimes.get(_code(prime))
        if regime is not None:
            p.regime.CopyFrom(regime)
