"""Indemnité de transport : hors du brut et de toutes les bases.

Elle n'entre ni dans la base de l'ITS, ni dans celles des taxes patronales et
de la CNPS : elle s'ajoute au net, au bas du bulletin.

Le montant du contrat vaut pour un mois complet de 26 jours ouvrables ; il est
versé au prorata des jours travaillés. Le transport saisi en prime est dû tel
quel : il porte déjà le montant du mois.
"""
import calendar
from datetime import date, datetime, timedelta
from typing import Iterable, NamedTuple, Optional

JOURS_OUVRABLES_MOIS = 26.0
DIMANCHE = 6


class LigneTransport(NamedTuple):
    code: str
    libelle: str
    jours: Optional[float]
    taux: Optional[float]
    montant: float


def _en_date(valeur) -> Optional[date]:
    return valeur.date() if isinstance(valeur, datetime) else valeur


def jours_travailles(absences: Iterable, annee: int, mois: int, heures_par_jour: float = 8.0) -> float:
    """Jours ouvrables travaillés dans le mois, sur une base de 26.

    Toute absence retire ses jours, rémunérée (congés payés) ou non. Les
    dimanches d'une absence datée ne comptent pas, et un même jour couvert par
    deux saisies n'est retiré qu'une fois.
    """
    debut_mois = date(annee, mois, 1)
    fin_mois = date(annee, mois, calendar.monthrange(annee, mois)[1])
    ouvrables = sum(
        (debut_mois + timedelta(n)).weekday() != DIMANCHE for n in range(fin_mois.day)
    )
    par_jour: dict[date, float] = {}
    sans_date = 0.0

    for absence in absences:
        saisis = absence.nbr_jour_by_user or 0.0
        if saisis <= 0 and heures_par_jour > 0:
            saisis = (absence.nbr_heure_by_user or 0.0) / heures_par_jour
        debut, fin = _en_date(absence.date_debut), _en_date(absence.date_fin)
        if not (debut and fin):
            sans_date += max(0.0, saisis)
            continue
        debut, fin = max(debut, debut_mois), min(fin, fin_mois)
        jours = [debut + timedelta(n) for n in range((fin - debut).days + 1)]
        jours = [jour for jour in jours if jour.weekday() != DIMANCHE]
        # Moins de jours saisis que la période n'en couvre : demi-journées.
        part = min(1.0, saisis / len(jours)) if jours and saisis > 0 else 1.0
        for jour in jours:
            par_jour[jour] = max(par_jour.get(jour, 0.0), part)

    absents = sum(par_jour.values()) + sans_date
    if absents >= ouvrables:  # mois entier, même s'il compte moins de 26 jours
        return 0.0
    return round(max(0.0, JOURS_OUVRABLES_MOIS - absents), 2)


def separer_transport(primes: Iterable, codes=()) -> tuple[list, list]:
    """Sépare les primes soumises de celles de transport.

    Une prime est du transport lorsque son code contient « TRANSPORT »
    (`PRIME_TRANSPORT` dans l'espace entreprise) ou figure dans `codes`, les
    rubriques au régime transport du plan de paie.
    """
    autres, transport = [], []
    for prime in primes:
        code = (prime.code or "").strip().upper()
        (transport if "TRANSPORT" in code or code in codes else autres).append(prime)
    return autres, transport


def lignes_transport(montant_mensuel: Optional[float], primes_transport: list, jours: float) -> list[LigneTransport]:
    """Lignes à porter au bas du bulletin."""
    lignes = []
    if montant_mensuel and montant_mensuel > 0:
        taux = montant_mensuel / JOURS_OUVRABLES_MOIS
        lignes.append(LigneTransport(
            "TRANSPORT", "Indemnité de transport", jours, round(taux, 2), round(taux * jours, 2),
        ))
    total = sum(prime.montant or 0.0 for prime in primes_transport)
    if total:
        libelle = primes_transport[0].libelle if len(primes_transport) == 1 else None
        lignes.append(LigneTransport(
            "TRANSPORT_PRIME", libelle or "Indemnité de transport exceptionnelle", None, None, round(total, 2),
        ))
    return lignes
