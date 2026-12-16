"""Peuplement initial (idempotent) des référentiels de paie.

Ce module insère les constantes et le plan de paie **uniquement s'ils sont
absents** : une valeur modifiée par un administrateur n'est jamais écrasée au
redémarrage de l'application.
"""
import json
import logging
import pathlib

from sqlalchemy.orm import Session

from app.models.models import Constante, ModePaiement, PlanPaie, PosteSalaire, Secteur

logger = logging.getLogger(__name__)


#: Valeurs de référence Côte d'Ivoire (FCFA / %), modifiables via /constantes.
CONSTANTES_REFERENCE = [
    {"code": "SMIG", "description": "Salaire Minimum Interprofessionnel Garanti", "montant": 75000.0, "unite": "FCFA", "pays": "CI"},
    {"code": "CNPS_PF_PLAFOND", "description": "Plafond mensuel pour les Prestations Familiales", "montant": 75000.0, "unite": "FCFA", "pays": "CI"},
    {"code": "CNPS_PF_TAUX_P", "description": "Taux patronal Prestations Familiales", "montant": 5.0, "unite": "%", "pays": "CI"},
    {"code": "CNPS_RETRAITE_PLAFOND", "description": "Plafond mensuel pour la Retraite", "montant": 3375000.0, "unite": "FCFA", "pays": "CI"},
    {"code": "CNPS_RETRAITE_TAUX_S", "description": "Taux salarial Retraite", "montant": 6.3, "unite": "%", "pays": "CI"},
    {"code": "CNPS_RETRAITE_TAUX_P", "description": "Taux patronal Retraite", "montant": 7.7, "unite": "%", "pays": "CI"},
    {"code": "CNPS_AT_PLAFOND", "description": "Plafond mensuel Accident du Travail", "montant": 75000.0, "unite": "FCFA", "pays": "CI"},
    {"code": "CNPS_MATERNITE_PLAFOND", "description": "Plafond mensuel Assurance Maternité", "montant": 75000.0, "unite": "FCFA", "pays": "CI"},
    {"code": "CNPS_MATERNITE_TAUX_P", "description": "Taux patronal Assurance Maternité", "montant": 0.75, "unite": "%", "pays": "CI"},
    {"code": "CN_TAUX_P_LOC", "description": "Taux Contribution Nationale patronale locaux", "montant": 1.5, "unite": "%", "pays": "CI"},
    {"code": "CN_TAUX_P_EXP", "description": "Taux Contribution Nationale patronale expatriés", "montant": 8.0, "unite": "%", "pays": "CI"},
    {"code": "TA_TAUX_P", "description": "Taux Taxe Apprentissage patronale", "montant": 0.4, "unite": "%", "pays": "CI"},
    {"code": "TFC_TAUX_P", "description": "Taux Taxe Formation Continue patronale", "montant": 0.6, "unite": "%", "pays": "CI"},
    {"code": "CMU_MONTANT_S", "description": "Montant CMU part salariale", "montant": 500.0, "unite": "FCFA", "pays": "CI"},
    {"code": "CMU_MONTANT_P", "description": "Montant CMU part patronale", "montant": 500.0, "unite": "FCFA", "pays": "CI"},
    {"code": "RICF_MONTANT", "description": "Réduction d'impôt pour charge familiale, par part", "montant": -11000.0, "unite": "FCFA", "pays": "CI"},
    {"code": "FRAIS_EMPLOI_TAUX", "description": "Frais d'emploi justifiés exonérés d'ITS, part de la rémunération totale", "montant": 10.0, "unite": "%", "pays": "CI"},
]

PLAN_PAIE_REFERENCE = [
    {"code": "BASE", "type": "B", "libelle": "Salaire de base", "mode_calcul": "Manuel", "sens": "Gain", "pays": "CI"},
    {"code": "SURSALAIRE", "type": "B", "libelle": "Sursalaire", "mode_calcul": "Manuel", "sens": "Gain", "pays": "CI"},
    {"code": "ABS", "type": "B", "libelle": "Absence", "mode_calcul": "Sémi-auto", "sens": "Retenue", "pays": "CI"},
    {"code": "HS_15", "type": "B", "libelle": "Heures supplémentaires majorées à 15%", "mode_calcul": "Sémi-auto", "sens": "Gain", "pays": "CI"},
    {"code": "HS_25", "type": "B", "libelle": "Heures supplémentaires majorées à 25%", "mode_calcul": "Sémi-auto", "sens": "Gain", "pays": "CI"},
    {"code": "HS_50", "type": "B", "libelle": "Heures supplémentaires majorées à 50%", "mode_calcul": "Sémi-auto", "sens": "Gain", "pays": "CI"},
    {"code": "HS_75", "type": "B", "libelle": "Heures supplémentaires majorées à 75%", "mode_calcul": "Sémi-auto", "sens": "Gain", "pays": "CI"},
    {"code": "HS_100", "type": "B", "libelle": "Heures supplémentaires majorées à 100%", "mode_calcul": "Sémi-auto", "sens": "Gain", "pays": "CI"},
    {"code": "IBS", "type": "I", "libelle": "Impôt brut sur salaire", "mode_calcul": "Auto", "sens": "Retenue", "pays": "CI"},
    {"code": "RICF", "type": "I", "libelle": "Réduction d'impôt pour charge familiale", "mode_calcul": "Auto", "sens": "Gain", "pays": "CI"},
    {"code": "CNPS_PF", "type": "I", "libelle": "CNPS - Prestations Familiales", "mode_calcul": "Auto", "sens": "Retenue", "pays": "CI"},
    {"code": "CNPS_RETRAITE", "type": "I", "libelle": "CNPS - Retraite", "mode_calcul": "Auto", "sens": "Retenue", "pays": "CI"},
    {"code": "CNPS_AT", "type": "I", "libelle": "CNPS - Accidents du Travail et Maladies Pro.", "mode_calcul": "Auto", "sens": "Retenue", "pays": "CI"},
    {"code": "CNPS_MATERNITE", "type": "I", "libelle": "CNPS - Assurance Maternité", "mode_calcul": "Auto", "sens": "Retenue", "pays": "CI"},
    {"code": "CMU_S", "type": "I", "libelle": "Cotisation CMU part salariale", "mode_calcul": "Auto", "sens": "Retenue", "pays": "CI"},
    {"code": "CMU_P", "type": "C", "libelle": "Cotisation CMU part patronale", "mode_calcul": "Auto", "sens": "Charge", "pays": "CI"},
    {"code": "CN", "type": "C", "libelle": "Contribution nationale", "mode_calcul": "Auto", "sens": "Charge", "pays": "CI"},
    {"code": "TA", "type": "C", "libelle": "Taxe d'apprentissage", "mode_calcul": "Auto", "sens": "Charge", "pays": "CI"},
    {"code": "TFC", "type": "C", "libelle": "Taxe Formation continue", "mode_calcul": "Auto", "sens": "Charge", "pays": "CI"},
    {"code": "TRANSPORT", "type": "A", "libelle": "Indemnité de transport", "mode_calcul": "Sémi-auto", "sens": "Gain", "pays": "CI"},
    {"code": "TELEPHONE", "type": "A", "libelle": "Dotation téléphonique", "mode_calcul": "Sémi-auto", "sens": "Gain", "pays": "CI"},
]


def _prime(code: str, libelle: str, its: str = "IMPOSABLE", cnps: str = "SOUMIS",
           franchise: float | None = None, par_unite: bool = False) -> dict:
    return {
        "code": code, "type": "B", "libelle": libelle, "mode_calcul": "Manuel",
        "sens": "Gain", "pays": "CI", "regime_its": its, "regime_cnps": cnps,
        "franchise_cnps_heures": franchise, "franchise_cnps_par_unite": par_unite,
    }


#: Primes usuelles et rubriques à régime particulier (classeur « Primes ITS
#: CNPS CI 2026 »). Toute prime absente de cette liste est soumise en totalité.
PRIMES_REFERENCE = [
    _prime("PRIME_ANCIENNETE", "Prime d'ancienneté"),
    _prime("PRIME_RENDEMENT", "Prime de rendement"),
    _prime("PRIME_EXC", "Prime exceptionnelle"),
    _prime("GRATIFICATION", "Gratification / 13e mois"),
    _prime("PRIME_TRANSPORT", "Indemnité de transport exceptionnelle", "TRANSPORT", "TRANSPORT"),
    _prime("PRIME_PANIER", "Prime de panier", cnps="FRANCHISE", franchise=3.0, par_unite=True),
    _prime("PRIME_SALISSURE", "Prime de salissure", cnps="FRANCHISE", franchise=13.0),
    _prime("PRIME_TENUE", "Indemnité de tenue de travail", "FORFAIT_10", "FRANCHISE", 7.0),
    _prime("PRIME_OUTILLAGE", "Prime d'outillage", "FORFAIT_10", "FRANCHISE", 10.0),
    _prime("REPRESENTATION", "Indemnité de représentation", "FORFAIT_10"),
    _prime("DEPLACEMENT", "Indemnité de déplacement professionnel", "FORFAIT_10"),
    _prime("KILOMETRAGE", "Indemnité kilométrique", "FORFAIT_10"),
    _prime("MISSION", "Indemnité de mission (forfait)", "FORFAIT_10"),
    _prime("TELEPHONE_PRO", "Téléphone professionnel (forfait)", "FORFAIT_10"),
    _prime("CARBURANT_PRO", "Carburant professionnel (forfait)", "FORFAIT_10"),
    _prime("FRAIS_REELS", "Frais professionnels remboursés au réel", "FRAIS_REELS", "FRAIS_REELS"),
]

#: Régimes complétés sur une rubrique existante qui n'en a pas encore.
CHAMPS_REGIME = ("regime_its", "regime_cnps", "franchise_cnps_heures", "franchise_cnps_par_unite")


#: Modes de paiement proposés au départ (mêmes valeurs que la migration 0001_reference).
MODES_PAIEMENT_REFERENCE = [
    {"code": "VIREMENT", "libelle": "Virement bancaire", "description": "Versement sur le compte bancaire du salarié", "ordre": 1},
    {"code": "MOBILE_MONEY", "libelle": "Mobile money", "description": "Orange Money, MTN MoMo, Moov Money, Wave…", "ordre": 2},
    {"code": "ESPECES", "libelle": "Espèces", "description": "Paiement en liquide contre émargement", "ordre": 3},
    {"code": "CHEQUE", "libelle": "Chèque", "description": "Chèque remis au salarié", "ordre": 4},
]


#: Secteurs d'activité et grilles de salaires conventionnelles (mêmes données
#: que la migration 0001_reference), pour les bases qui n'ont pas été créées par elle.
CHEMIN_GRILLES = pathlib.Path(__file__).resolve().parent / "data" / "grilles_conventionnelles.json"


def seed_grilles_conventionnelles(db: Session) -> bool:
    """Ajoute les secteurs absents (par nom) et la grille d'un secteur qui n'en a aucune.

    Rien n'est modifié ni dupliqué : un secteur qui a déjà au moins un poste
    garde sa grille telle quelle.
    """
    created = False
    referentiel = json.loads(CHEMIN_GRILLES.read_text(encoding="utf-8"))
    for item in referentiel:
        secteur = db.query(Secteur).filter(Secteur.nom == item["nom"]).first()
        if secteur is None:
            secteur = Secteur(nom=item["nom"])
            db.add(secteur)
            db.flush()
            created = True
        if item["postes"] and db.query(PosteSalaire.id).filter(PosteSalaire.secteur_id == secteur.id).first() is None:
            for poste in item["postes"]:
                db.add(PosteSalaire(secteur_id=secteur.id, **poste))
            created = True
    return created


def seed_database(db: Session) -> bool:
    """Insère les constantes et le plan de paie manquants.

    Retourne `True` si au moins une ligne a été créée.
    """
    created = False

    for item in CONSTANTES_REFERENCE:
        existing = db.query(Constante).filter(
            Constante.code == item["code"],
            Constante.pays == item["pays"],
        ).first()
        if not existing:
            db.add(Constante(**item))
            created = True

    for item in PLAN_PAIE_REFERENCE + PRIMES_REFERENCE:
        existing = db.query(PlanPaie).filter(
            PlanPaie.code == item["code"],
            PlanPaie.pays == item["pays"],
        ).first()
        if not existing:
            db.add(PlanPaie(**item))
            created = True
        elif existing.regime_its is None and existing.regime_cnps is None and item.get("regime_its"):
            # Rubrique antérieure aux régimes : jamais réglée, donc complétée.
            for champ in CHAMPS_REGIME:
                setattr(existing, champ, item[champ])
            created = True

    # Uniquement sur un référentiel vide : un mode supprimé par
    # l'administrateur plateforme ne doit pas réapparaître au redémarrage.
    if db.query(ModePaiement.id).first() is None:
        for item in MODES_PAIEMENT_REFERENCE:
            db.add(ModePaiement(**item))
        created = True

    if seed_grilles_conventionnelles(db):
        created = True

    if created:
        db.commit()
        logger.info("Référentiels de paie initialisés (constantes, plan de paie, secteurs et grilles).")

    return created
