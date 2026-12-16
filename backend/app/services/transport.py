"""Indemnité de transport : hors du brut et de toutes les bases.

Elle n'entre ni dans la base de l'ITS, ni dans celles des taxes patronales et
de la CNPS : elle s'ajoute au net, au bas du bulletin. Le transport porté au
contrat et celui saisi en prime dans le mois forment une seule ligne.
"""
from typing import Iterable, Optional

LIBELLE_TRANSPORT = "Indemnité de transport"


def separer_transport(montant_contrat: Optional[float], primes: Iterable, codes=()) -> tuple[list, float]:
    """Sépare les primes soumises du transport ; retourne aussi son total.

    Une prime est du transport lorsque son code contient « TRANSPORT »
    (`PRIME_TRANSPORT` dans l'espace entreprise) ou figure dans `codes`, les
    rubriques au régime transport du plan de paie.
    """
    autres, total = [], montant_contrat or 0.0
    for prime in primes:
        code = (prime.code or "").strip().upper()
        if "TRANSPORT" in code or code in codes:
            total += prime.montant or 0.0
        else:
            autres.append(prime)
    return autres, total
