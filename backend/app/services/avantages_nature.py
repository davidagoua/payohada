"""Avantages en nature — barème fiscal ivoirien.

Source : **note de service DGI du 08/07/2024** (n° 0053/0001), qui fixe les
évaluations forfaitaires des avantages en nature.

Principes retenus :

* le **logement** et ses charges (mobilier, électricité, eau) sont évalués selon
  un barème fonction du **nombre de pièces** ;
* la **climatisation**, la **piscine** et la **domesticité** (gardien, employé de
  maison, cuisinier) relèvent de forfaits ou de montants unitaires ;
* les **repas** sont retenus pour leur coût réel diminué de l'exonération
  éventuelle ;
* un **véhicule de fonction ou de service** ne constitue pas un avantage
  imposable ; le **transport collectif** est exonéré dans la limite d'un
  plafond mensuel par salarié ; tout autre véhicule est évalué à sa valeur
  réelle ;
* la **participation du salarié** est déduite de l'avantage imposable ;
* l'assiette **CNPS** retient la valeur réelle : elle est saisie séparément,
  pour ne pas assimiler la règle fiscale à la règle sociale.

Le calcul est exécuté par le moteur de paie (sidecar Go, gRPC) : ce module
en expose l'interface Python historique et les référentiels (constantes,
libellés) utilisés par les schémas et l'interface.
"""
from dataclasses import dataclass, field
from typing import Optional

from app.moteur import appeler, pb

# ─────────────────────────────────────────────
#  BARÈME LOGEMENT (nombre de pièces → montants mensuels)
# ─────────────────────────────────────────────

#: Le barème logement (nombre de pièces → logement, mobilier, électricité,
#: eau) est porté par le moteur : voir `bareme_logement`.

#: Nombre de pièces maximal représenté par le barème (au-delà, on retient la
#: dernière ligne : « 7 pièces et + »).
PIECES_MAXIMUM_BAREME = 7

#: Montants unitaires des autres avantages.
MONTANT_CLIMATISEUR = 20_000        # par climatiseur / pièce climatisée
MONTANT_PISCINE = 30_000            # forfait mensuel
MONTANT_GARDIEN = 50_000            # par personne
MONTANT_EMPLOYE_MAISON = 60_000     # par personne
MONTANT_CUISINIER = 90_000          # par personne

#: Plafond mensuel d'exonération des repas.
PLAFOND_EXONERATION_REPAS = 30_000

#: Plafond mensuel d'exonération du transport collectif, par salarié.
PLAFOND_EXONERATION_TRANSPORT_COLLECTIF = 30_000

# ─────────────────────────────────────────────
#  MODES DE MISE À DISPOSITION D'UN VÉHICULE
# ─────────────────────────────────────────────

VEHICULE_FONCTION_SERVICE = "fonction_service"
VEHICULE_TRANSPORT_COLLECTIF_COUTS_REELS = "transport_collectif_couts_reels"
VEHICULE_TRANSPORT_COLLECTIF_FORFAIT = "transport_collectif_forfait"
VEHICULE_AUTRE_TAXABLE = "autre_taxable"

VEHICULES_TRANSPORT_COLLECTIF = (
    VEHICULE_TRANSPORT_COLLECTIF_COUTS_REELS,
    VEHICULE_TRANSPORT_COLLECTIF_FORFAIT,
)

LIBELLES_VEHICULE = {
    VEHICULE_FONCTION_SERVICE: "Véhicule de fonction / service",
    VEHICULE_TRANSPORT_COLLECTIF_COUTS_REELS: "Transport collectif — coûts réels",
    VEHICULE_TRANSPORT_COLLECTIF_FORFAIT: "Transport collectif — forfait par salarié",
    VEHICULE_AUTRE_TAXABLE: "Autre véhicule taxable",
}


# ─────────────────────────────────────────────
#  COMPOSANTES D'UN AVANTAGE
# ─────────────────────────────────────────────

@dataclass
class ComposanteAvantage:
    """Une ligne d'avantage en nature, telle qu'affichée sur le bulletin."""
    code: str
    libelle: str
    base_calcul: str
    montant: float


@dataclass
class ResultatVehicule:
    """Évaluation de l'avantage véhicule."""
    type_mise_a_disposition: str
    libelle_type: str
    cout_total_mensuel: float
    nombre_beneficiaires: int
    valeur_brute_par_salarie: float
    exoneration_transport_collectif: float
    participation_salarie: float
    avantage_imposable: float
    traitement_fiscal: str
    valeur_reelle_cnps: float = 0.0


@dataclass
class ResultatAvantagesNature:
    """Synthèse des avantages en nature d'un salarié pour un mois."""
    composantes: list[ComposanteAvantage] = field(default_factory=list)
    total_avant_participation: float = 0.0
    participation_salarie: float = 0.0
    avantage_imposable: float = 0.0
    salaire_imposable: float = 0.0
    salaire_brut_imposable: float = 0.0
    base_cnps_indicative: Optional[float] = None
    ecart_fiscal_cnps: Optional[float] = None
    #: Valeur réelle des avantages retenue pour l'assiette CNPS (0 si non saisie).
    valeur_reelle_avantages: float = 0.0
    alertes: list[str] = field(default_factory=list)


# ─────────────────────────────────────────────
#  CONVERSIONS
# ─────────────────────────────────────────────

def _vehicule_depuis_pb(r) -> ResultatVehicule:
    return ResultatVehicule(
        type_mise_a_disposition=r.type_mise_a_disposition,
        libelle_type=r.libelle_type,
        cout_total_mensuel=r.cout_total_mensuel,
        nombre_beneficiaires=r.nombre_beneficiaires,
        valeur_brute_par_salarie=r.valeur_brute_par_salarie,
        exoneration_transport_collectif=r.exoneration_transport_collectif,
        participation_salarie=r.participation_salarie,
        avantage_imposable=r.avantage_imposable,
        traitement_fiscal=r.traitement_fiscal,
        valeur_reelle_cnps=r.valeur_reelle_cnps,
    )


def _vehicule_vers_pb(v: ResultatVehicule):
    return pb.ResultatVehicule(
        type_mise_a_disposition=v.type_mise_a_disposition,
        libelle_type=v.libelle_type,
        cout_total_mensuel=v.cout_total_mensuel,
        nombre_beneficiaires=int(v.nombre_beneficiaires),
        valeur_brute_par_salarie=v.valeur_brute_par_salarie,
        exoneration_transport_collectif=v.exoneration_transport_collectif,
        participation_salarie=v.participation_salarie,
        avantage_imposable=v.avantage_imposable,
        traitement_fiscal=v.traitement_fiscal,
        valeur_reelle_cnps=v.valeur_reelle_cnps,
    )


def resultat_depuis_pb(r) -> ResultatAvantagesNature:
    """Traduit une réponse du moteur en `ResultatAvantagesNature`."""
    return ResultatAvantagesNature(
        composantes=[
            ComposanteAvantage(code=c.code, libelle=c.libelle, base_calcul=c.base_calcul, montant=c.montant)
            for c in r.composantes
        ],
        total_avant_participation=r.total_avant_participation,
        participation_salarie=r.participation_salarie,
        avantage_imposable=r.avantage_imposable,
        salaire_imposable=r.salaire_imposable,
        salaire_brut_imposable=r.salaire_brut_imposable,
        base_cnps_indicative=r.base_cnps_indicative if r.HasField("base_cnps_indicative") else None,
        ecart_fiscal_cnps=r.ecart_fiscal_cnps if r.HasField("ecart_fiscal_cnps") else None,
        valeur_reelle_avantages=r.valeur_reelle_avantages,
        alertes=list(r.alertes),
    )


def _f(valeur) -> float:
    return float(valeur or 0.0)


def requete_vehicule(
    type_mise_a_disposition: str,
    *,
    couts_mensuels: Optional[dict[str, float]] = None,
    nombre_beneficiaires: int = 1,
    forfait_mensuel_par_salarie: float = 0.0,
    valeur_reelle_mensuelle: float = 0.0,
    participation_salarie: float = 0.0,
    valeur_reelle_cnps: float = 0.0,
):
    """Message protobuf décrivant un véhicule mis à disposition."""
    couts = couts_mensuels or {}
    connus = ("carburant", "entretien", "assurance", "vignette")
    return pb.AvantageVehiculeRequest(
        type_mise_a_disposition=type_mise_a_disposition or "",
        cout_carburant=_f(couts.get("carburant")),
        cout_entretien=_f(couts.get("entretien")),
        cout_assurance=_f(couts.get("assurance")),
        cout_vignette=_f(couts.get("vignette")),
        # Tout autre poste de coût est cumulé dans « autres ».
        cout_autres=sum(_f(v) for k, v in couts.items() if k not in connus),
        nombre_beneficiaires=int(nombre_beneficiaires or 0),
        forfait_mensuel_par_salarie=_f(forfait_mensuel_par_salarie),
        valeur_reelle_mensuelle=_f(valeur_reelle_mensuelle),
        participation_salarie=_f(participation_salarie),
        valeur_reelle_cnps=_f(valeur_reelle_cnps),
    )


def parametres_avantages(
    *,
    logement_fourni: bool = False,
    mobilier_fourni: bool = False,
    electricite_prise_en_charge: bool = False,
    eau_prise_en_charge: bool = False,
    nombre_pieces: int = 1,
    nombre_climatiseurs: float = 0.0,
    piscine: bool = False,
    nombre_gardiens: float = 0.0,
    nombre_employes_maison: float = 0.0,
    nombre_cuisiniers: float = 0.0,
    cout_mensuel_repas: float = 0.0,
    exoneration_repas_applicable: bool = False,
    autres_avantages_cout_reel: float = 0.0,
    participation_salarie_hors_vehicule: float = 0.0,
    valeur_reelle_avantages_hors_vehicule_cnps: Optional[float] = None,
):
    """Message protobuf des avantages hors véhicule."""
    parametres = pb.ParametresAvantages(
        logement_fourni=bool(logement_fourni),
        mobilier_fourni=bool(mobilier_fourni),
        electricite_prise_en_charge=bool(electricite_prise_en_charge),
        eau_prise_en_charge=bool(eau_prise_en_charge),
        nombre_pieces=int(nombre_pieces or 0),
        nombre_climatiseurs=_f(nombre_climatiseurs),
        piscine=bool(piscine),
        nombre_gardiens=_f(nombre_gardiens),
        nombre_employes_maison=_f(nombre_employes_maison),
        nombre_cuisiniers=_f(nombre_cuisiniers),
        cout_mensuel_repas=_f(cout_mensuel_repas),
        exoneration_repas_applicable=bool(exoneration_repas_applicable),
        autres_avantages_cout_reel=_f(autres_avantages_cout_reel),
        participation_salarie_hors_vehicule=_f(participation_salarie_hors_vehicule),
    )
    if valeur_reelle_avantages_hors_vehicule_cnps is not None:
        parametres.valeur_reelle_avantages_hors_vehicule_cnps = float(valeur_reelle_avantages_hors_vehicule_cnps)
    return parametres


# ─────────────────────────────────────────────
#  LOGEMENT
# ─────────────────────────────────────────────

def bareme_logement(nb_pieces: int) -> tuple[float, float, float, float]:
    """Montants forfaitaires `(logement, mobilier, électricité, eau)`.

    Un nombre de pièces inférieur à 1 retombe sur la première ligne ; un nombre
    supérieur à 7 retombe sur la dernière (« 7 pièces et + »).
    """
    resultat = calculer_avantages_nature(
        logement_fourni=True, mobilier_fourni=True,
        electricite_prise_en_charge=True, eau_prise_en_charge=True,
        nombre_pieces=nb_pieces,
    )
    montants = {c.code: c.montant for c in resultat.composantes}
    return (
        montants["AN_LOGEMENT"], montants["AN_MOBILIER"],
        montants["AN_ELECTRICITE"], montants["AN_EAU"],
    )


# ─────────────────────────────────────────────
#  VÉHICULE
# ─────────────────────────────────────────────

def calculer_avantage_vehicule(type_mise_a_disposition: str, **parametres) -> ResultatVehicule:
    """Évalue l'avantage véhicule et son traitement fiscal.

    * véhicule de fonction ou de service → **non imposable** ;
    * transport collectif (coûts réels répartis entre bénéficiaires, ou forfait
      par salarié) → imposable après application du plafond d'exonération ;
    * autre véhicule → valeur réelle.
    """
    reponse = appeler("CalculerAvantageVehicule", requete_vehicule(type_mise_a_disposition, **parametres))
    return _vehicule_depuis_pb(reponse)


# ─────────────────────────────────────────────
#  SYNTHÈSE DES AVANTAGES
# ─────────────────────────────────────────────

def calculer_avantages_nature(
    *,
    salaire_et_primes_imposables: float = 0.0,
    vehicule: Optional[ResultatVehicule] = None,
    **parametres,
) -> ResultatAvantagesNature:
    """Assemble toutes les composantes d'avantages en nature d'un mois.

    Retourne le détail ligne à ligne, le total, l'avantage imposable et le
    **salaire brut imposable** (`salaire et primes + avantage imposable`).
    """
    requete = pb.AvantagesNatureRequest(
        salaire_et_primes_imposables=_f(salaire_et_primes_imposables),
        parametres=parametres_avantages(**parametres),
    )
    if vehicule is not None:
        requete.vehicule.CopyFrom(_vehicule_vers_pb(vehicule))
    return resultat_depuis_pb(appeler("CalculerAvantagesNature", requete))
