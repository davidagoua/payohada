"""Calcul du bulletin de paie : collecte des données et persistance.

Le calcul lui-même (brut, absences, heures supplémentaires, avantages en
nature, cotisations CNPS, ITS, net à payer, résolution net → brut) est
exécuté par le **moteur de paie**, un sidecar Go appelé en gRPC
(`moteur-paie/`). Ce module :

1. lit en base tout ce dont le moteur a besoin (contrat, salarié, variables du
   mois, absences RH, prêts, solde de tout compte, constantes du pays) ;
2. appelle le moteur, qui est pur et sans état ;
3. enregistre les lignes et les totaux du bulletin.

Les fonctions `calculer_its`, `resoudre_brut_et_sursalaire`… restent
exposées pour les autres modules ; elles délèguent elles aussi au moteur.
"""
import calendar
import logging
from datetime import date, datetime
from typing import Optional

from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from app.models.models import (
    Absence, AvantageEnNature, BulletinPaie, Constante, Contrat, DemandeAcompte,
    DepartSalarie, Etablissement, HeureSupplementaire, LigneBulletinPaie, Option,
    PretSalarie, Prime, Salarie, SalarieAbsence, SoldeToutCompte, VariableBulletin,
)
from app.config import settings
from app.moteur import appeler, pb
from app.services.avantages_nature import parametres_avantages, requete_vehicule

logger = logging.getLogger(__name__)


# ═══════════════════════════════════════════════════════════════════════
# Fonctions de calcul exposées (déléguées au moteur)
# ═══════════════════════════════════════════════════════════════════════

def calculer_its(
    base_imposable: float,
    situation_matrimoniale: Optional[str],
    enfants_charge: Optional[int],
    ricf_par_part: float = 11_000.0,
) -> tuple[float, float, float]:
    """ITS d'un mois (ordonnance n° 2023-719) : `(ibs, parts, ricf_applicable)`.

    `ibs` est l'impôt brut issu du barème progressif, `parts` le nombre de
    parts fiscales (plafonné à 5) et `ricf_applicable` la réduction pour
    charges de famille imputable, jamais supérieure à l'impôt brut.
    """
    r = appeler("CalculerIts", pb.CalculerItsRequest(
        base_imposable=float(base_imposable or 0.0),
        situation_matrimoniale=situation_matrimoniale or "",
        enfants_charge=int(enfants_charge or 0),
        ricf_par_part=float(ricf_par_part),
    ))
    return r.ibs, r.parts, r.ricf_applicable


def bareme_its(base_imposable: float) -> float:
    """Impôt brut sur salaire (IBS) avant réduction pour charges de famille."""
    return calculer_its(base_imposable, None, 0)[0]


def parts_familiales(situation_matrimoniale: Optional[str], enfants_charge: Optional[int]) -> float:
    """Nombre de parts fiscales (article 120 du CGI), plafonné à 5."""
    return calculer_its(0.0, situation_matrimoniale, enfants_charge)[1]


def _hs_majoration(code: Optional[str]) -> float:
    """Majoration d'un code d'heure supplémentaire (`HS15`, `HS_50`…).

    Un code inconnu est payé au taux de base, et journalisé par le moteur.
    """
    return appeler("MajorationHeureSup", pb.MajorationHeureSupRequest(code=code or "")).majoration


def resoudre_brut_et_sursalaire(
    *,
    unite: str,
    type_salaire: Optional[str],
    base_standard: float,
    montant_saisi: float,
    sursalaire_contrat: float,
) -> tuple[float, float, float]:
    """Décompose le brut porté au contrat : `(brut, salaire_de_base, sursalaire)`.

    Le montant saisi **est** le salaire brut ; le sursalaire en est une
    composante et n'y est jamais ajouté.
    """
    r = appeler("ResoudreBrutEtSursalaire", pb.ResoudreBrutRequest(
        unite=unite or "",
        type_salaire=type_salaire or "",
        base_standard=float(base_standard or 0.0),
        montant_saisi=float(montant_saisi or 0.0),
        sursalaire_contrat=float(sursalaire_contrat or 0.0),
    ))
    return r.brut_mensuel, r.salaire_de_base, r.sursalaire


# ═══════════════════════════════════════════════════════════════════════
# Collecte des données d'entrée
# ═══════════════════════════════════════════════════════════════════════

def _iso(valeur) -> str:
    """Date ISO `AAAA-MM-JJ` d'une date, d'un datetime ou d'une chaîne."""
    if valeur is None:
        return ""
    if isinstance(valeur, datetime):
        return valeur.date().isoformat()
    if isinstance(valeur, date):
        return valeur.isoformat()
    return str(valeur)[:10]


def _is_false_or_null(column):
    """`column` vaut False ou NULL (les lignes historiques peuvent être NULL)."""
    return or_(column.is_(None), column == False)  # noqa: E712


def _du_mois_ou_persistant(modele, mois: int, annee: int):
    """Éléments du mois, ou persistants depuis un mois antérieur ou égal."""
    return (
        _is_false_or_null(modele.est_persistant)
        & (modele.annee == str(annee))
        & (modele.mois == mois)
    ) | (
        (modele.est_persistant == True)  # noqa: E712
        & ((modele.annee < str(annee)) | ((modele.annee == str(annee)) & (modele.mois <= mois)))
    )


def _resolve_pays_code(db: Session, etab: Etablissement) -> str:
    """Code pays de paramétrage applicable au dossier.

    Seule la Côte d'Ivoire dispose aujourd'hui d'un barème complet : tout autre
    pays retombe sur « CI » mais est journalisé.
    """
    candidats = []
    if etab is not None:
        if getattr(etab, "dossier", None) is not None:
            candidats.append(etab.dossier.pays)
        if getattr(etab, "adresse", None) is not None:
            candidats.append(etab.adresse.pays)

    for candidat in candidats:
        if not candidat:
            continue
        nom = candidat.strip().upper()
        if "IVOIRE" in nom or nom in ("CI", "CIV", "COTE D IVOIRE"):
            return "CI"
        logger.warning("Pays « %s » non paramétré : application du barème Côte d'Ivoire.", candidat)
        return "CI"
    return "CI"


def constantes_actives(db: Session, pays_code: str) -> dict[str, float]:
    """Constantes actives du pays (code → montant), pour le moteur.

    En cas de doublon sur un code, la première ligne lue l'emporte, comme dans
    l'ancien calcul. Les constantes absentes retombent sur les valeurs par
    défaut du moteur.
    """
    valeurs: dict[str, float] = {}
    for const in db.query(Constante).filter(
        Constante.pays == pays_code,
        Constante.est_actif == True,  # noqa: E712
    ).all():
        if const.code and const.montant is not None:
            valeurs.setdefault(const.code, float(const.montant))
    return valeurs


def _avantages_pb(avantage: AvantageEnNature):
    saisis = pb.AvantagesNatureSaisis(parametres=parametres_avantages(
        logement_fourni=avantage.logement_fourni,
        mobilier_fourni=avantage.mobilier_fourni,
        electricite_prise_en_charge=avantage.electricite_prise_en_charge,
        eau_prise_en_charge=avantage.eau_prise_en_charge,
        nombre_pieces=avantage.nombre_pieces or 1,
        nombre_climatiseurs=avantage.nombre_climatiseurs,
        piscine=avantage.piscine,
        nombre_gardiens=avantage.nombre_gardiens,
        nombre_employes_maison=avantage.nombre_employes_maison,
        nombre_cuisiniers=avantage.nombre_cuisiniers,
        cout_mensuel_repas=avantage.cout_mensuel_repas,
        exoneration_repas_applicable=avantage.exoneration_repas_applicable,
        autres_avantages_cout_reel=avantage.autres_avantages_cout_reel,
        participation_salarie_hors_vehicule=avantage.participation_salarie_hors_vehicule,
        valeur_reelle_avantages_hors_vehicule_cnps=avantage.valeur_reelle_hors_vehicule_cnps,
    ))
    if avantage.vehicule_type:
        saisis.vehicule.CopyFrom(requete_vehicule(
            avantage.vehicule_type,
            couts_mensuels={
                "carburant": avantage.vehicule_carburant,
                "entretien": avantage.vehicule_entretien,
                "assurance": avantage.vehicule_assurance,
                "vignette": avantage.vehicule_vignette,
                "autres": avantage.vehicule_autres,
            },
            nombre_beneficiaires=avantage.vehicule_nombre_beneficiaires or 1,
            forfait_mensuel_par_salarie=avantage.vehicule_forfait_mensuel,
            valeur_reelle_mensuelle=avantage.vehicule_valeur_reelle,
            participation_salarie=avantage.vehicule_participation,
            valeur_reelle_cnps=avantage.vehicule_valeur_reelle_cnps,
        ))
    return saisis


def _acomptes_valides(db: Session, salarie_id: int, mois: int, annee: int) -> float:
    """Total des acomptes validés par l'entreprise pour la période.

    Une demande validée est la source du prélèvement : le bulletin la retient
    même si personne n'a ressaisi le montant à la main.
    """
    total = (
        db.query(func.coalesce(func.sum(DemandeAcompte.montant), 0.0))
        .filter(
            DemandeAcompte.salarie_id == salarie_id,
            DemandeAcompte.mois == mois,
            DemandeAcompte.annee == str(annee),
            DemandeAcompte.statut == "validee",
        )
        .scalar()
    )
    return round(float(total or 0.0), 2)


def construire_requete_bulletin(
    db: Session, contrat: Contrat, mois: int, annee: int, acompte: float = 0.0,
):
    """Rassemble en un message gRPC tout ce dont le moteur a besoin."""
    etab = db.query(Etablissement).filter(Etablissement.id == contrat.etablissement_id).first()
    salarie = db.query(Salarie).filter(Salarie.id == contrat.salarie_id).first()

    horaires = contrat.horaires
    contrat_pb = pb.ContratPaie(
        unite_temps=contrat.unite_temps or "",
        type_salaire=contrat.type_salaire or "",
        mode_calcul=getattr(contrat, "mode_calcul", None) or "",
        salaire_mensuel=float(contrat.salaire_mensuel or 0.0),
        salaire_horaire=float(contrat.salaire_horaire or 0.0),
        sursalaire=float(contrat.sursalaire or 0.0),
        indemnite_transport=float(contrat.indemnite_transport or 0.0),
        dotation_telephonique=float(contrat.dotation_telephonique or 0.0),
    )
    if horaires:
        if horaires.horaire_travail is not None:
            contrat_pb.horaire_travail = float(horaires.horaire_travail)
        if horaires.horaire_hebdo is not None:
            contrat_pb.horaire_hebdo = float(horaires.horaire_hebdo)
        if contrat.jours_hebdomadaires and contrat.jours_hebdomadaires.jours_hebdo is not None:
            contrat_pb.jours_hebdo = float(contrat.jours_hebdomadaires.jours_hebdo)

    requete = pb.CalculerBulletinRequest(
        mois=mois,
        annee=annee,
        contrat=contrat_pb,
        salarie=pb.SalariePaie(
            situation_matrimoniale=(salarie.situation_matrimoniale if salarie else None) or "",
            enfants_charge=int((salarie.enfants_charge if salarie else 0) or 0),
            expatrie=bool(salarie.expatrie) if salarie else False,
        ),
        constantes=constantes_actives(db, _resolve_pays_code(db, etab)),
        acompte_saisi=float(acompte or 0.0),
        acomptes_valides=_acomptes_valides(db, contrat.salarie_id, mois, annee),
    )
    if etab is not None and etab.taux_at is not None:
        requete.taux_at = float(etab.taux_at)

    # Absences saisies dans les variables du mois.
    for a in db.query(Absence).filter(
        Absence.contrat_id == contrat.id, Absence.annee == str(annee), Absence.mois == mois,
    ).all():
        requete.absences.add(
            code=a.code or "", date_debut=_iso(a.date_debut), date_fin=_iso(a.date_fin),
            nbr_heures=float(a.nbr_heure_by_user or 0.0), nbr_jours=float(a.nbr_jour_by_user or 0.0),
        )

    # Absences de la fiche salarié qui chevauchent le mois : le moteur calcule
    # le chevauchement et écarte les doublons d'une saisie manuelle.
    debut_mois = date(annee, mois, 1)
    fin_mois = date(annee, mois, calendar.monthrange(annee, mois)[1])
    for a in db.query(SalarieAbsence).filter(
        SalarieAbsence.salarie_id == contrat.salarie_id,
        SalarieAbsence.date_debut_absence <= fin_mois,
        SalarieAbsence.date_fin_absence >= debut_mois,
    ).all():
        requete.absences_rh.add(
            type_absence=a.type_absence or "",
            date_debut=_iso(a.date_debut_absence),
            date_fin=_iso(a.date_fin_absence),
        )

    for hs in db.query(HeureSupplementaire).filter(
        HeureSupplementaire.contrat_id == contrat.id,
        HeureSupplementaire.annee == str(annee),
        HeureSupplementaire.mois == mois,
    ).all():
        requete.heures_sup.add(code=hs.code or "", nombre=float(hs.nombre or 0.0))

    for prime in db.query(Prime).filter(
        Prime.contrat_id == contrat.id, _du_mois_ou_persistant(Prime, mois, annee),
    ).all():
        p = requete.primes.add(code=prime.code or "", montant=float(prime.montant or 0.0))
        if prime.libelle is not None:
            p.libelle = prime.libelle
        if prime.base is not None:
            p.base = float(prime.base)
        if prime.taux is not None:
            p.taux = float(prime.taux)

    for option in db.query(Option).filter(
        Option.contrat_id == contrat.id, _du_mois_ou_persistant(Option, mois, annee),
    ).all():
        o = requete.options.add(code=option.code or "", valeur_numerique=float(option.valeur_numerique or 0.0))
        if option.libelle is not None:
            o.libelle = option.libelle

    # Avantages en nature : la saisie la plus récente applicable au mois.
    avantage = db.query(AvantageEnNature).filter(
        AvantageEnNature.contrat_id == contrat.id,
        _du_mois_ou_persistant(AvantageEnNature, mois, annee),
    ).order_by(AvantageEnNature.annee.desc(), AvantageEnNature.mois.desc()).first()
    if avantage is not None:
        requete.avantages_nature.CopyFrom(_avantages_pb(avantage))

    for pret in db.query(PretSalarie).filter(
        PretSalarie.salarie_id == contrat.salarie_id, PretSalarie.reste_a_rembourser > 0,
    ).all():
        requete.prets.add(
            id=pret.id, date_deblocage=_iso(pret.date_deblocage),
            montant_mensualite=float(pret.montant_mensualite or 0.0),
            reste_a_rembourser=float(pret.reste_a_rembourser or 0.0),
        )

    stc = db.query(SoldeToutCompte).filter(SoldeToutCompte.contrat_id == contrat.id).first()
    depart = db.query(DepartSalarie).filter(DepartSalarie.contrat_id == contrat.id).first()
    if stc and depart and depart.date_sortie:
        requete.solde_tout_compte.CopyFrom(pb.SoldeToutCompte(
            date_sortie=depart.date_sortie,
            indemnite_conges_payes=float(stc.indemnite_conges_payes or 0.0),
            indemnite_licenciement=float(stc.indemnite_licenciement or 0.0),
            indemnite_preavis=float(stc.indemnite_preavis or 0.0),
            indemnite_autre=float(stc.indemnite_autre or 0.0),
        ))

    return requete


# ═══════════════════════════════════════════════════════════════════════
# Persistance
# ═══════════════════════════════════════════════════════════════════════

def _get_or_create_bulletin(db: Session, contrat_id: int, dossier_id: int, mois: int, annee: int) -> BulletinPaie:
    """Récupère le bulletin de paie existant ou en crée un nouveau, en réinitialisant ses lignes.

    Un bulletin **validé** (période clôturée) n'est jamais recalculé
    silencieusement : il doit d'abord être invalidé explicitement, ce qui
    restaure les remboursements de prêts déjà appliqués.
    """
    bulletin = db.query(BulletinPaie).filter(
        BulletinPaie.contrat_id == contrat_id,
        BulletinPaie.mois == mois,
        BulletinPaie.annee == annee,
    ).first()

    if bulletin:
        if bulletin.statut == "valide":
            raise ValueError(
                f"Le bulletin {mois}/{annee} est validé et ne peut pas être recalculé. "
                "Invalidez-le d'abord si une correction est nécessaire."
            )
        db.query(LigneBulletinPaie).filter(LigneBulletinPaie.bulletin_id == bulletin.id).delete(synchronize_session=False)
        db.query(VariableBulletin).filter(VariableBulletin.bulletin_id == bulletin.id).delete(synchronize_session=False)
        db.flush()
    else:
        bulletin = BulletinPaie(contrat_id=contrat_id, dossier_id=dossier_id, mois=mois, annee=annee, statut="brouillon")
        db.add(bulletin)
        db.commit()
        db.refresh(bulletin)
    return bulletin


_CHAMPS_LIGNE = ("salaire_base", "base_s", "base_p", "taux_s", "taux_p", "montant_pr", "montant_cs", "montant_cp")


def ligne_depuis_pb(ligne, **extra) -> dict:
    """Champs d'une ligne du moteur ; un champ absent vaut `None`."""
    valeurs = {"code": ligne.code, "libelle": ligne.libelle, **extra}
    for champ in _CHAMPS_LIGNE:
        valeurs[champ] = getattr(ligne, champ) if ligne.HasField(champ) else None
    return valeurs


def _save_bulletin(db: Session, bulletin: BulletinPaie, resultat) -> None:
    """Persiste les lignes, les totaux et les variables du bulletin."""
    for ligne in resultat.lignes:
        db.add(LigneBulletinPaie(
            bulletin_id=bulletin.id,
            pret_id=ligne.pret_id if ligne.HasField("pret_id") else None,
            **ligne_depuis_pb(ligne),
        ))

    bulletin.salaire_brut = resultat.salaire_brut
    bulletin.cotisations_salariales = resultat.cotisations_salariales
    bulletin.cotisations_patronales = resultat.cotisations_patronales
    bulletin.net_a_payer = resultat.net_a_payer
    bulletin.net_imposable = resultat.net_imposable
    bulletin.statut = "calcule"
    # La date de paiement marque la mise en paiement : un recalcul ne la déplace pas.
    if bulletin.date_paiement is None:
        bulletin.date_paiement = datetime.now()

    db.add(VariableBulletin(bulletin_id=bulletin.id, code="BRUT", libelle="Salaire Brut", valeur=resultat.salaire_brut))
    db.add(VariableBulletin(bulletin_id=bulletin.id, code="NET_PAYER", libelle="Net à payer", valeur=resultat.net_a_payer))
    db.add(VariableBulletin(bulletin_id=bulletin.id, code="NET_IMP", libelle="Brut imposable (ITS)", valeur=resultat.net_imposable))

    db.commit()
    db.refresh(bulletin)


def _preparer(db: Session, contrat_id: int, mois: int, annee: int, acompte: float):
    """Contrôles et requête moteur d'un bulletin (aucune écriture)."""
    contrat = db.query(Contrat).filter(Contrat.id == contrat_id).first()
    if not contrat:
        raise ValueError("Contrat introuvable.")

    existant = db.query(BulletinPaie.statut).filter(
        BulletinPaie.contrat_id == contrat_id, BulletinPaie.mois == mois, BulletinPaie.annee == annee,
    ).scalar()
    if existant == "valide":
        raise ValueError(
            f"Le bulletin {mois}/{annee} est validé et ne peut pas être recalculé. "
            "Invalidez-le d'abord si une correction est nécessaire."
        )
    return contrat, construire_requete_bulletin(db, contrat, mois, annee, acompte)


def _enregistrer(db: Session, contrat: Contrat, mois: int, annee: int, resultat) -> BulletinPaie:
    bulletin = _get_or_create_bulletin(db, contrat.id, contrat.dossier_id, mois, annee)
    _save_bulletin(db, bulletin, resultat)
    return bulletin


def calculate_payslip(db: Session, contrat_id: int, mois: int, annee: int, acompte: float = 0.0) -> BulletinPaie:
    """Calcule (ou recalcule) le bulletin d'un contrat pour un mois donné."""
    contrat, requete = _preparer(db, contrat_id, mois, annee, acompte)
    # Le moteur est appelé avant toute écriture : s'il est indisponible, la
    # base reste intacte.
    resultat = appeler("CalculerBulletin", requete)
    return _enregistrer(db, contrat, mois, annee, resultat)


#: Délai accordé au moteur par bulletin d'un lot, en plus du délai de base.
DELAI_PAR_BULLETIN_LOT = 0.05


def calculer_bulletins(
    db: Session, demandes: list[tuple[int, int, int, float]],
) -> list[BulletinPaie | Exception]:
    """Calcule un lot de bulletins `(contrat_id, mois, annee, acompte)`.

    Les requêtes sont préparées ici, puis envoyées en **un seul appel** au
    moteur, qui calcule chaque bulletin dans une goroutine. Les résultats sont
    ensuite enregistrés un par un. Le retour suit l'ordre des demandes : le
    bulletin enregistré, ou l'exception qui l'a empêché (saisie refusée,
    bulletin validé…), sans interrompre les autres.

    Lève `MoteurIndisponible` si le moteur ne répond pas : rien n'est alors
    écrit en base.
    """
    issues: list[BulletinPaie | Exception | None] = [None] * len(demandes)
    a_calculer: list[tuple[int, Contrat, int, int]] = []
    requetes = []
    for i, (contrat_id, mois, annee, acompte) in enumerate(demandes):
        try:
            contrat, requete = _preparer(db, contrat_id, mois, annee, acompte)
        except ValueError as exc:
            issues[i] = exc
            continue
        a_calculer.append((i, contrat, mois, annee))
        requetes.append(requete)

    if requetes:
        reponse = appeler(
            "CalculerBulletins",
            pb.CalculerBulletinsRequest(bulletins=requetes),
            timeout=settings.MOTEUR_PAIE_TIMEOUT + DELAI_PAR_BULLETIN_LOT * len(requetes),
        )
        for (i, contrat, mois, annee), res in zip(a_calculer, reponse.resultats):
            if res.WhichOneof("resultat") == "erreur":
                issues[i] = ValueError(res.erreur)
                continue
            try:
                issues[i] = _enregistrer(db, contrat, mois, annee, res.bulletin)
            except Exception as exc:  # noqa: BLE001 - renvoyé à l'appelant
                db.rollback()
                logger.exception("Échec de l'enregistrement du bulletin du contrat %s (%s/%s)", contrat.id, mois, annee)
                issues[i] = exc
    return issues
