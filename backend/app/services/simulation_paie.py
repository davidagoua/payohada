"""Simulation d'un bulletin de paie en mémoire (aucune donnée persistée).

Le calcul est exécuté par le moteur de paie (sidecar Go, gRPC) ; ce module
traduit la saisie en requête, y joint les constantes actives, et met en forme
la réponse.
"""
from sqlalchemy.orm import Session

from app.moteur import appeler, pb
from app.schemas.bulletin import BulletinCumulRow, BulletinCumuls, LigneSimulationOut, SimulationInput, SimulationOut
from app.services.payroll import constantes_actives, ligne_depuis_pb


def simuler_bulletin(sim_in: SimulationInput, db: Session) -> SimulationOut:
    """Simule en mémoire un bulletin (zone UEMOA) sans rien persister.

    En mode `net` ou `brut`, le montant de base est recherché par dichotomie
    jusqu'à atteindre la cible. Lève `ValueError` si la saisie est invalide.
    """
    requete = pb.SimulerBulletinRequest(
        salaire_mensuel=float(sim_in.salaire_mensuel or 0.0),
        salaire_horaire=float(sim_in.salaire_horaire or 0.0),
        type_salaire=sim_in.type_salaire or "",
        unite_temps=sim_in.unite_temps or "",
        sursalaire=float(sim_in.sursalaire or 0.0),
        expatrie=bool(sim_in.expatrie),
        indemnite_transport=float(sim_in.indemnite_transport or 0.0),
        dotation_telephonique=float(sim_in.dotation_telephonique or 0.0),
        acompte=float(sim_in.acompte or 0.0),
        mode_calcul=sim_in.mode_calcul or "",
        situation_matrimoniale=sim_in.situation_matrimoniale or "",
        enfants_charge=int(sim_in.enfants_charge or 0),
        constantes=constantes_actives(db, "CI"),
    )
    if sim_in.horaire_mensuel_standard is not None:
        requete.horaire_mensuel_standard = float(sim_in.horaire_mensuel_standard)
    if sim_in.taux_at is not None:
        requete.taux_at = float(sim_in.taux_at)
    for a in sim_in.absences:
        requete.absences.add(code=a.code or "", nbr_heures=float(a.nbr_heures or 0.0), nbr_jours=float(a.nbr_jours or 0.0))
    for hs in sim_in.heures_sup:
        requete.heures_sup.add(code=hs.code or "", nombre=float(hs.nombre or 0.0))
    for prime in sim_in.primes:
        p = requete.primes.add(code=prime.code or "", montant=float(prime.montant or 0.0))
        if prime.libelle is not None:
            p.libelle = prime.libelle
        if prime.base is not None:
            p.base = float(prime.base)
        if prime.taux is not None:
            p.taux = float(prime.taux)

    r = appeler("SimulerBulletin", requete)

    c = r.cumuls
    ligne_cumul = dict(
        heures_jours=c.heures_jours, heures_supp=c.heures_supp, jours_absences=c.jours_absences,
        salaire_brut=c.salaire_brut, brut_imposable=c.brut_imposable, brut_cnps=c.brut_cnps,
        brut_conges=c.brut_conges, ibs=c.ibs, ricf=c.ricf, cmu=c.cmu, cot_retraite=c.cot_retraite,
    )
    return SimulationOut(
        salaire_brut=r.salaire_brut,
        cotisations_salariales=r.cotisations_salariales,
        cotisations_patronales=r.cotisations_patronales,
        net_a_payer=r.net_a_payer,
        net_imposable=r.net_imposable,
        lignes=[LigneSimulationOut(**ligne_depuis_pb(ligne)) for ligne in r.lignes],
        cumuls=BulletinCumuls(mensuel=BulletinCumulRow(**ligne_cumul), annuel=BulletinCumulRow(**ligne_cumul)),
    )
