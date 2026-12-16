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
from collections import defaultdict
from datetime import date, datetime
from typing import Optional

from sqlalchemy import func, insert, or_
from sqlalchemy.orm import Session, joinedload, selectinload

from app.models.models import (
    Absence, AvantageEnNature, BulletinPaie, Constante, Contrat, DemandeAcompte,
    DepartSalarie, Etablissement, HeureSupplementaire, LigneBulletinPaie, Option,
    PretSalarie, Prime, Salarie, SalarieAbsence, SoldeToutCompte, VariableBulletin,
)
from app.config import settings
from app.moteur import appeler, pb
from app.services.avantages_nature import parametres_avantages, requete_vehicule
from app.services.regimes_primes import ajouter_primes, regimes_des_primes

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


class _DonneesPeriode:
    """Tout ce que le moteur lit, chargé **par lot** pour une période.

    Une requête par nature de donnée (salariés, primes, absences…) pour
    l'ensemble des contrats, au lieu d'une vingtaine par bulletin : c'est ce
    qui rend le calcul en lot rapide, le moteur Go ne pesant presque rien.
    """

    def __init__(self, db: Session, contrats: list[Contrat], mois: int, annee: int):
        self.mois, self.annee = mois, annee
        ids = [c.id for c in contrats]
        salaries_ids = list({c.salarie_id for c in contrats})
        etabs_ids = list({c.etablissement_id for c in contrats})

        def par(cle, lignes):
            groupes = defaultdict(list)
            for ligne in lignes:
                groupes[getattr(ligne, cle)].append(ligne)
            return groupes

        def premier(cle, lignes):
            uniques = {}
            for ligne in lignes:
                uniques.setdefault(getattr(ligne, cle), ligne)
            return uniques

        self.etabs = {e.id: e for e in db.query(Etablissement).options(
            joinedload(Etablissement.dossier), joinedload(Etablissement.adresse),
        ).filter(Etablissement.id.in_(etabs_ids))}
        self.salaries = {s.id: s for s in db.query(Salarie).filter(Salarie.id.in_(salaries_ids))}
        self._constantes: dict[str, dict[str, float]] = {}
        self._regimes: dict[str, dict] = {}
        self._db = db

        # Acomptes validés par l'entreprise : une demande validée est la source
        # du prélèvement, même si personne n'a ressaisi le montant à la main.
        self.acomptes = {
            salarie_id: round(float(total or 0.0), 2)
            for salarie_id, total in db.query(DemandeAcompte.salarie_id, func.sum(DemandeAcompte.montant)).filter(
                DemandeAcompte.salarie_id.in_(salaries_ids),
                DemandeAcompte.mois == mois,
                DemandeAcompte.annee == str(annee),
                DemandeAcompte.statut == "validee",
            ).group_by(DemandeAcompte.salarie_id)
        }
        self.absences = par("contrat_id", db.query(Absence).filter(
            Absence.contrat_id.in_(ids), Absence.annee == str(annee), Absence.mois == mois,
        ).order_by(Absence.id))
        debut_mois = date(annee, mois, 1)
        fin_mois = date(annee, mois, calendar.monthrange(annee, mois)[1])
        self.absences_rh = par("salarie_id", db.query(SalarieAbsence).filter(
            SalarieAbsence.salarie_id.in_(salaries_ids),
            SalarieAbsence.date_debut_absence <= fin_mois,
            SalarieAbsence.date_fin_absence >= debut_mois,
        ).order_by(SalarieAbsence.id))
        self.heures_sup = par("contrat_id", db.query(HeureSupplementaire).filter(
            HeureSupplementaire.contrat_id.in_(ids),
            HeureSupplementaire.annee == str(annee),
            HeureSupplementaire.mois == mois,
        ).order_by(HeureSupplementaire.id))
        self.primes = par("contrat_id", db.query(Prime).filter(
            Prime.contrat_id.in_(ids), _du_mois_ou_persistant(Prime, mois, annee),
        ).order_by(Prime.id))
        self.options = par("contrat_id", db.query(Option).filter(
            Option.contrat_id.in_(ids), _du_mois_ou_persistant(Option, mois, annee),
        ).order_by(Option.id))
        # La saisie la plus récente applicable au mois.
        self.avantages = premier("contrat_id", db.query(AvantageEnNature).filter(
            AvantageEnNature.contrat_id.in_(ids), _du_mois_ou_persistant(AvantageEnNature, mois, annee),
        ).order_by(AvantageEnNature.annee.desc(), AvantageEnNature.mois.desc(), AvantageEnNature.id))
        self.prets = par("salarie_id", db.query(PretSalarie).filter(
            PretSalarie.salarie_id.in_(salaries_ids), PretSalarie.reste_a_rembourser > 0,
        ).order_by(PretSalarie.id))
        self.soldes = premier("contrat_id", db.query(SoldeToutCompte).filter(
            SoldeToutCompte.contrat_id.in_(ids),
        ).order_by(SoldeToutCompte.id))
        self.departs = premier("contrat_id", db.query(DepartSalarie).filter(
            DepartSalarie.contrat_id.in_(ids),
        ).order_by(DepartSalarie.id))

    def constantes(self, etab: Optional[Etablissement]) -> dict[str, float]:
        pays = _resolve_pays_code(self._db, etab)
        if pays not in self._constantes:
            self._constantes[pays] = constantes_actives(self._db, pays)
        return self._constantes[pays]


    def regimes(self, etab: Optional[Etablissement]) -> dict:
        """Régimes des primes du lot, d'après le plan de paie du pays."""
        pays = _resolve_pays_code(self._db, etab)
        if pays not in self._regimes:
            toutes = [prime for groupe in self.primes.values() for prime in groupe]
            self._regimes[pays] = regimes_des_primes(self._db, toutes, pays)
        return self._regimes[pays]


def _contrats_avec_horaires(db: Session, ids: list[int]) -> dict[int, Contrat]:
    return {c.id: c for c in db.query(Contrat).options(
        selectinload(Contrat.horaires), selectinload(Contrat.jours_hebdomadaires),
    ).filter(Contrat.id.in_(ids))}


def construire_requete_bulletin(
    db: Session, contrat: Contrat, mois: int, annee: int, acompte: float = 0.0,
    donnees: Optional[_DonneesPeriode] = None,
):
    """Rassemble en un message gRPC tout ce dont le moteur a besoin."""
    d = donnees or _DonneesPeriode(db, [contrat], mois, annee)
    etab = d.etabs.get(contrat.etablissement_id)
    salarie = d.salaries.get(contrat.salarie_id)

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
        constantes=d.constantes(etab),
        acompte_saisi=float(acompte or 0.0),
        acomptes_valides=d.acomptes.get(contrat.salarie_id, 0.0),
    )
    if etab is not None and etab.taux_at is not None:
        requete.taux_at = float(etab.taux_at)

    # Absences saisies dans les variables du mois.
    for a in d.absences.get(contrat.id, ()):
        requete.absences.add(
            code=a.code or "", date_debut=_iso(a.date_debut), date_fin=_iso(a.date_fin),
            nbr_heures=float(a.nbr_heure_by_user or 0.0), nbr_jours=float(a.nbr_jour_by_user or 0.0),
        )

    # Absences de la fiche salarié qui chevauchent le mois : le moteur calcule
    # le chevauchement et écarte les doublons d'une saisie manuelle.
    for a in d.absences_rh.get(contrat.salarie_id, ()):
        requete.absences_rh.add(
            type_absence=a.type_absence or "",
            date_debut=_iso(a.date_debut_absence),
            date_fin=_iso(a.date_fin_absence),
        )

    for hs in d.heures_sup.get(contrat.id, ()):
        requete.heures_sup.add(code=hs.code or "", nombre=float(hs.nombre or 0.0))

    ajouter_primes(requete, d.primes.get(contrat.id, ()), d.regimes(etab))

    for option in d.options.get(contrat.id, ()):
        o = requete.options.add(code=option.code or "", valeur_numerique=float(option.valeur_numerique or 0.0))
        if option.libelle is not None:
            o.libelle = option.libelle

    avantage = d.avantages.get(contrat.id)
    if avantage is not None:
        requete.avantages_nature.CopyFrom(_avantages_pb(avantage))

    for pret in d.prets.get(contrat.salarie_id, ()):
        requete.prets.add(
            id=pret.id, date_deblocage=_iso(pret.date_deblocage),
            montant_mensualite=float(pret.montant_mensualite or 0.0),
            reste_a_rembourser=float(pret.reste_a_rembourser or 0.0),
        )

    stc = d.soldes.get(contrat.id)
    depart = d.departs.get(contrat.id)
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

_CHAMPS_LIGNE = ("salaire_base", "base_s", "base_p", "taux_s", "taux_p", "montant_pr", "montant_cs", "montant_cp")


def ligne_depuis_pb(ligne, **extra) -> dict:
    """Champs d'une ligne du moteur ; un champ absent vaut `None`."""
    valeurs = {"code": ligne.code, "libelle": ligne.libelle, **extra}
    for champ in _CHAMPS_LIGNE:
        valeurs[champ] = getattr(ligne, champ) if ligne.HasField(champ) else None
    return valeurs


_BULLETIN_VALIDE = (
    "Le bulletin {mois}/{annee} est validé et ne peut pas être recalculé. "
    "Invalidez-le d'abord si une correction est nécessaire."
)


def _ecrire(db: Session, mois: int, annee: int, calcules: list[tuple[Contrat, object, float]]) -> list[BulletinPaie | Exception]:
    """Enregistre les bulletins calculés d'une période en **une transaction**.

    Les lignes et variables d'un bulletin recalculé sont remplacées. Un bulletin
    **validé** (période clôturée) n'est jamais recalculé silencieusement : il
    doit d'abord être invalidé, ce qui restaure les remboursements de prêts.

    Chaque élément est `(contrat, résultat du moteur, acompte saisi)`. La part
    saisie est mémorisée à part de la ligne ACOMPTE, qui comprend aussi les
    acomptes relus à chaque calcul : la reprendre les retiendrait deux fois.
    """
    ids = [contrat.id for contrat, _, _ in calcules]
    existants = {b.contrat_id: b for b in db.query(BulletinPaie).filter(
        BulletinPaie.contrat_id.in_(ids), BulletinPaie.mois == mois, BulletinPaie.annee == annee,
    )}
    issues: list[BulletinPaie | Exception] = []
    a_ecrire: list[tuple[BulletinPaie, object, float]] = []
    for contrat, resultat, acompte_saisi in calcules:
        bulletin = existants.get(contrat.id)
        if bulletin is not None and bulletin.statut == "valide":
            issues.append(ValueError(_BULLETIN_VALIDE.format(mois=mois, annee=annee)))
            continue
        if bulletin is None:
            bulletin = BulletinPaie(contrat_id=contrat.id, dossier_id=contrat.dossier_id, mois=mois, annee=annee)
            db.add(bulletin)
            existants[contrat.id] = bulletin
        issues.append(bulletin)
        # Un contrat demandé deux fois : le dernier calcul l'emporte.
        a_ecrire = [e for e in a_ecrire if e[0] is not bulletin] + [(bulletin, resultat, acompte_saisi)]
    if not a_ecrire:
        return issues

    anciens = [b.id for b, _, _ in a_ecrire if b.id is not None]
    if anciens:
        db.query(LigneBulletinPaie).filter(LigneBulletinPaie.bulletin_id.in_(anciens)).delete(synchronize_session=False)
        db.query(VariableBulletin).filter(VariableBulletin.bulletin_id.in_(anciens)).delete(synchronize_session=False)

    maintenant = datetime.now()
    for bulletin, resultat, _ in a_ecrire:
        bulletin.salaire_brut = resultat.salaire_brut
        bulletin.cotisations_salariales = resultat.cotisations_salariales
        bulletin.cotisations_patronales = resultat.cotisations_patronales
        bulletin.net_a_payer = resultat.net_a_payer
        bulletin.net_imposable = resultat.net_imposable
        bulletin.statut = "calcule"
        # La date de paiement marque la mise en paiement : un recalcul ne la déplace pas.
        if bulletin.date_paiement is None:
            bulletin.date_paiement = maintenant
    db.flush()  # identifiants des nouveaux bulletins

    lignes, variables = [], []
    for bulletin, resultat, acompte_saisi in a_ecrire:
        for ligne in resultat.lignes:
            lignes.append({
                "bulletin_id": bulletin.id,
                "pret_id": ligne.pret_id if ligne.HasField("pret_id") else None,
                **ligne_depuis_pb(ligne),
            })
        for code, libelle, valeur in (
            ("BRUT", "Salaire Brut", resultat.salaire_brut),
            ("NET_PAYER", "Net à payer", resultat.net_a_payer),
            ("NET_IMP", "Brut imposable (ITS)", resultat.net_imposable),
            ("ACOMPTE_SAISI", "Acompte saisi à la main", acompte_saisi),
        ):
            variables.append({"bulletin_id": bulletin.id, "code": code, "libelle": libelle, "valeur": valeur})
    if lignes:
        db.execute(insert(LigneBulletinPaie), lignes)
    db.execute(insert(VariableBulletin), variables)
    ecrits = [b.id for b, _, _ in a_ecrire]
    db.commit()
    # Recharge en une requête les bulletins expirés par le commit.
    db.query(BulletinPaie).filter(BulletinPaie.id.in_(ecrits)).all()
    return issues


def _enregistrer(db: Session, mois: int, annee: int, calcules: list[tuple[Contrat, object, float]]) -> list[BulletinPaie | Exception]:
    """`_ecrire`, puis bulletin par bulletin si l'écriture groupée échoue.

    Une erreur de base sur un bulletin (contrainte, accès concurrent) ne doit
    pas faire perdre les autres : on isole alors le fautif.
    """
    try:
        return _ecrire(db, mois, annee, calcules)
    except Exception:  # noqa: BLE001
        db.rollback()
        if len(calcules) == 1:
            raise
        logger.exception("Écriture groupée des bulletins %s/%s impossible : enregistrement un par un", mois, annee)
    issues: list[BulletinPaie | Exception] = []
    for un in calcules:
        try:
            issues.extend(_ecrire(db, mois, annee, [un]))
        except Exception as exc:  # noqa: BLE001 - renvoyé à l'appelant
            db.rollback()
            logger.exception("Échec de l'enregistrement du bulletin du contrat %s (%s/%s)", un[0].id, mois, annee)
            issues.append(exc)
    return issues


def _preparer(db: Session, demandes: list[tuple[int, int, int, Optional[float]]]):
    """Contrôles et requêtes moteur d'un lot (aucune écriture).

    Renvoie, dans l'ordre des demandes, `(contrat, requête)` ou l'exception
    qui empêche le calcul (contrat introuvable, bulletin validé). Un acompte
    `None` reprend la part saisie du bulletin existant.
    """
    contrats = _contrats_avec_horaires(db, list({d[0] for d in demandes}))
    periodes = defaultdict(list)
    for contrat_id, mois, annee, _ in demandes:
        if contrat_id in contrats:
            periodes[(mois, annee)].append(contrats[contrat_id])
    donnees, valides, acomptes_saisis = {}, set(), {}
    sans_acompte = {d[:3] for d in demandes if d[3] is None}
    for (mois, annee), liste in periodes.items():
        donnees[(mois, annee)] = _DonneesPeriode(db, liste, mois, annee)
        valides.update(
            (contrat_id, mois, annee) for (contrat_id,) in db.query(BulletinPaie.contrat_id).filter(
                BulletinPaie.contrat_id.in_([c.id for c in liste]),
                BulletinPaie.mois == mois, BulletinPaie.annee == annee, BulletinPaie.statut == "valide",
            )
        )
        a_reprendre = [c.id for c in liste if (c.id, mois, annee) in sans_acompte]
        if a_reprendre:
            for bulletin in db.query(BulletinPaie).options(
                selectinload(BulletinPaie.variables_bulletin), selectinload(BulletinPaie.lignes),
            ).filter(
                BulletinPaie.contrat_id.in_(a_reprendre),
                BulletinPaie.mois == mois, BulletinPaie.annee == annee,
            ):
                acomptes_saisis[(bulletin.contrat_id, mois, annee)] = bulletin.acompte_saisi
    preparees = []
    for contrat_id, mois, annee, acompte in demandes:
        if acompte is None:
            acompte = acomptes_saisis.get((contrat_id, mois, annee), 0.0)
        acompte = round(float(acompte), 2)
        contrat = contrats.get(contrat_id)
        if contrat is None:
            preparees.append(ValueError("Contrat introuvable."))
        elif (contrat_id, mois, annee) in valides:
            preparees.append(ValueError(_BULLETIN_VALIDE.format(mois=mois, annee=annee)))
        else:
            preparees.append((contrat, construire_requete_bulletin(
                db, contrat, mois, annee, acompte, donnees[(mois, annee)],
            )))
    return preparees


def calculate_payslip(db: Session, contrat_id: int, mois: int, annee: int, acompte: Optional[float] = None) -> BulletinPaie:
    """Calcule (ou recalcule) le bulletin d'un contrat pour un mois donné.

    `acompte` est la part saisie à la main. `None` garde celle du bulletin
    existant ; 0 l'efface.
    """
    (preparee,) = _preparer(db, [(contrat_id, mois, annee, acompte)])
    if isinstance(preparee, Exception):
        raise preparee
    contrat, requete = preparee
    # Le moteur est appelé avant toute écriture : s'il est indisponible, la
    # base reste intacte.
    resultat = appeler("CalculerBulletin", requete)
    (issue,) = _enregistrer(db, mois, annee, [(contrat, resultat, requete.acompte_saisi)])
    if isinstance(issue, Exception):
        raise issue
    from app.observabilite import bulletins_calcules

    bulletins_calcules.inc()
    return issue


#: Délai accordé au moteur par bulletin d'un lot, en plus du délai de base.
DELAI_PAR_BULLETIN_LOT = 0.05


def calculer_bulletins(
    db: Session, demandes: list[tuple[int, int, int, Optional[float]]],
) -> list[BulletinPaie | Exception]:
    """Calcule un lot de bulletins `(contrat_id, mois, annee, acompte)`.

    L'acompte suit la même règle que `calculate_payslip` : `None` garde la part
    déjà saisie sur le bulletin.

    1. Lecture groupée des données (quelques requêtes pour tout le lot) ;
    2. **un seul appel** au moteur, qui calcule chaque bulletin dans une
       goroutine ;
    3. écriture groupée, une transaction par période.

    Le retour suit l'ordre des demandes : le bulletin enregistré, ou
    l'exception qui l'a empêché (saisie refusée, bulletin validé…), sans
    interrompre les autres. Lève `MoteurIndisponible` si le moteur ne répond
    pas : rien n'est alors écrit en base.
    """
    issues: list[BulletinPaie | Exception | None] = [None] * len(demandes)
    a_calculer: list[tuple[int, Contrat, float]] = []
    requetes = []
    for i, preparee in enumerate(_preparer(db, demandes)):
        if isinstance(preparee, Exception):
            issues[i] = preparee
        else:
            a_calculer.append((i, preparee[0], preparee[1].acompte_saisi))
            requetes.append(preparee[1])
    if not requetes:
        return issues

    reponse = appeler(
        "CalculerBulletins",
        pb.CalculerBulletinsRequest(bulletins=requetes),
        timeout=settings.MOTEUR_PAIE_TIMEOUT + DELAI_PAR_BULLETIN_LOT * len(requetes),
    )
    periodes: dict[tuple[int, int], list[tuple[int, Contrat, object, float]]] = defaultdict(list)
    for (i, contrat, acompte_saisi), res in zip(a_calculer, reponse.resultats):
        if res.WhichOneof("resultat") == "erreur":
            issues[i] = ValueError(res.erreur)
            continue
        _, mois, annee, _ = demandes[i]
        periodes[(mois, annee)].append((i, contrat, res.bulletin, acompte_saisi))
    for (mois, annee), elements in periodes.items():
        try:
            ecrits = _enregistrer(db, mois, annee, [(c, r, a) for _, c, r, a in elements])
        except Exception as exc:  # noqa: BLE001 - un seul bulletin dans la période
            ecrits = [exc]
        for (i, _, _, _), issue in zip(elements, ecrits):
            issues[i] = issue
    from app.observabilite import bulletins_calcules

    bulletins_calcules.inc(sum(1 for x in issues if x is not None and not isinstance(x, Exception)))
    return issues
