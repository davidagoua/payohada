"""Exonération de l'indemnité de transport domicile-travail (Côte d'Ivoire).

L'indemnité est exonérée jusqu'à un plafond mensuel qui dépend de la ville
(arrêté n° 2020-012/MEPS/CAB du 30 janvier 2020) ; l'excédent est imposable et
soumis à cotisations. Le plafond est unique : le transport porté au contrat et
celui saisi en prime dans le mois se partagent la même exonération.
"""
import re
import unicodedata
from typing import Callable, NamedTuple, Optional

#: Plafonds mensuels en FCFA, modifiables par les constantes de paie.
PLAFOND_ABIDJAN = ("TRANSPORT_EXO_ABIDJAN", 30_000.0)
PLAFOND_BOUAKE = ("TRANSPORT_EXO_BOUAKE", 24_000.0)
PLAFOND_AUTRES = ("TRANSPORT_EXO_AUTRES", 20_000.0)

#: Communes et sous-préfectures du district autonome d'Abidjan.
_DISTRICT_ABIDJAN = (
    "abidjan", "abobo", "adjame", "anyama", "attecoube", "bingerville",
    "brofodoume", "cocody", "koumassi", "marcory", "plateau", "port bouet",
    "songon", "treichville", "yopougon",
)


class Transport(NamedTuple):
    total: float
    exonere: float
    imposable: float
    #: Part déjà comprise dans le brut (saisie en prime).
    dans_le_brut: float

    @property
    def ajustement_base(self) -> float:
        """À ajouter au brut pour obtenir la base de l'ITS et des cotisations."""
        return self.imposable - self.dans_le_brut


def _normaliser(texte: Optional[str]) -> str:
    sans_accent = unicodedata.normalize("NFKD", texte or "").encode("ascii", "ignore").decode()
    return " ".join(re.sub(r"[^a-z]+", " ", sans_accent.lower()).split())


def plafond_transport(ville: Optional[str], constante: Callable[[str, float], float]) -> float:
    """Plafond applicable à la ville. Sans ville renseignée : celui d'Abidjan."""
    nom = f" {_normaliser(ville)} "
    if not nom.strip() or any(f" {lieu} " in nom for lieu in _DISTRICT_ABIDJAN):
        return constante(*PLAFOND_ABIDJAN)
    if " bouake " in nom:
        return constante(*PLAFOND_BOUAKE)
    return constante(*PLAFOND_AUTRES)


def evaluer_transport(montant_contrat: Optional[float], primes, plafond: float, codes=()) -> Transport:
    """Répartit le transport du mois entre part exonérée et part imposable.

    Une prime est du transport lorsque son code contient « TRANSPORT »
    (`PRIME_TRANSPORT` dans l'espace entreprise) ou figure dans `codes`, les
    rubriques au régime transport du plan de paie.
    """
    dans_le_brut = sum(
        prime.montant or 0.0 for prime in primes
        if "TRANSPORT" in (prime.code or "").upper() or (prime.code or "").strip().upper() in codes
    )
    total = (montant_contrat or 0.0) + dans_le_brut
    exonere = min(max(0.0, total), max(0.0, plafond))
    return Transport(total, exonere, total - exonere, dans_le_brut)


def libelle_transport(transport: Transport) -> str:
    if transport.imposable <= 0:
        return "Indemnité de transport"
    montant = f"{transport.imposable:,.0f}".replace(",", " ")
    return f"Indemnité de transport (dont {montant} F imposables)"
