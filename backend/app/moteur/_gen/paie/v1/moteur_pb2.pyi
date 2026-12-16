from google.protobuf.internal import containers as _containers
from google.protobuf import descriptor as _descriptor
from google.protobuf import message as _message
from collections.abc import Iterable as _Iterable, Mapping as _Mapping
from typing import ClassVar as _ClassVar, Optional as _Optional, Union as _Union

DESCRIPTOR: _descriptor.FileDescriptor

class ValeurOptionnelle(_message.Message):
    __slots__ = ("valeur",)
    VALEUR_FIELD_NUMBER: _ClassVar[int]
    valeur: float
    def __init__(self, valeur: _Optional[float] = ...) -> None: ...

class Ligne(_message.Message):
    __slots__ = ("code", "libelle", "salaire_base", "base_s", "base_p", "taux_s", "taux_p", "montant_pr", "montant_cs", "montant_cp", "pret_id")
    CODE_FIELD_NUMBER: _ClassVar[int]
    LIBELLE_FIELD_NUMBER: _ClassVar[int]
    SALAIRE_BASE_FIELD_NUMBER: _ClassVar[int]
    BASE_S_FIELD_NUMBER: _ClassVar[int]
    BASE_P_FIELD_NUMBER: _ClassVar[int]
    TAUX_S_FIELD_NUMBER: _ClassVar[int]
    TAUX_P_FIELD_NUMBER: _ClassVar[int]
    MONTANT_PR_FIELD_NUMBER: _ClassVar[int]
    MONTANT_CS_FIELD_NUMBER: _ClassVar[int]
    MONTANT_CP_FIELD_NUMBER: _ClassVar[int]
    PRET_ID_FIELD_NUMBER: _ClassVar[int]
    code: str
    libelle: str
    salaire_base: float
    base_s: float
    base_p: float
    taux_s: float
    taux_p: float
    montant_pr: float
    montant_cs: float
    montant_cp: float
    pret_id: int
    def __init__(self, code: _Optional[str] = ..., libelle: _Optional[str] = ..., salaire_base: _Optional[float] = ..., base_s: _Optional[float] = ..., base_p: _Optional[float] = ..., taux_s: _Optional[float] = ..., taux_p: _Optional[float] = ..., montant_pr: _Optional[float] = ..., montant_cs: _Optional[float] = ..., montant_cp: _Optional[float] = ..., pret_id: _Optional[int] = ...) -> None: ...

class ContratPaie(_message.Message):
    __slots__ = ("unite_temps", "type_salaire", "mode_calcul", "salaire_mensuel", "salaire_horaire", "sursalaire", "indemnite_transport", "dotation_telephonique", "horaire_travail", "horaire_hebdo", "jours_hebdo")
    UNITE_TEMPS_FIELD_NUMBER: _ClassVar[int]
    TYPE_SALAIRE_FIELD_NUMBER: _ClassVar[int]
    MODE_CALCUL_FIELD_NUMBER: _ClassVar[int]
    SALAIRE_MENSUEL_FIELD_NUMBER: _ClassVar[int]
    SALAIRE_HORAIRE_FIELD_NUMBER: _ClassVar[int]
    SURSALAIRE_FIELD_NUMBER: _ClassVar[int]
    INDEMNITE_TRANSPORT_FIELD_NUMBER: _ClassVar[int]
    DOTATION_TELEPHONIQUE_FIELD_NUMBER: _ClassVar[int]
    HORAIRE_TRAVAIL_FIELD_NUMBER: _ClassVar[int]
    HORAIRE_HEBDO_FIELD_NUMBER: _ClassVar[int]
    JOURS_HEBDO_FIELD_NUMBER: _ClassVar[int]
    unite_temps: str
    type_salaire: str
    mode_calcul: str
    salaire_mensuel: float
    salaire_horaire: float
    sursalaire: float
    indemnite_transport: float
    dotation_telephonique: float
    horaire_travail: float
    horaire_hebdo: float
    jours_hebdo: float
    def __init__(self, unite_temps: _Optional[str] = ..., type_salaire: _Optional[str] = ..., mode_calcul: _Optional[str] = ..., salaire_mensuel: _Optional[float] = ..., salaire_horaire: _Optional[float] = ..., sursalaire: _Optional[float] = ..., indemnite_transport: _Optional[float] = ..., dotation_telephonique: _Optional[float] = ..., horaire_travail: _Optional[float] = ..., horaire_hebdo: _Optional[float] = ..., jours_hebdo: _Optional[float] = ...) -> None: ...

class SalariePaie(_message.Message):
    __slots__ = ("situation_matrimoniale", "enfants_charge", "expatrie")
    SITUATION_MATRIMONIALE_FIELD_NUMBER: _ClassVar[int]
    ENFANTS_CHARGE_FIELD_NUMBER: _ClassVar[int]
    EXPATRIE_FIELD_NUMBER: _ClassVar[int]
    situation_matrimoniale: str
    enfants_charge: int
    expatrie: bool
    def __init__(self, situation_matrimoniale: _Optional[str] = ..., enfants_charge: _Optional[int] = ..., expatrie: bool = ...) -> None: ...

class AbsenceSaisie(_message.Message):
    __slots__ = ("code", "date_debut", "date_fin", "nbr_heures", "nbr_jours")
    CODE_FIELD_NUMBER: _ClassVar[int]
    DATE_DEBUT_FIELD_NUMBER: _ClassVar[int]
    DATE_FIN_FIELD_NUMBER: _ClassVar[int]
    NBR_HEURES_FIELD_NUMBER: _ClassVar[int]
    NBR_JOURS_FIELD_NUMBER: _ClassVar[int]
    code: str
    date_debut: str
    date_fin: str
    nbr_heures: float
    nbr_jours: float
    def __init__(self, code: _Optional[str] = ..., date_debut: _Optional[str] = ..., date_fin: _Optional[str] = ..., nbr_heures: _Optional[float] = ..., nbr_jours: _Optional[float] = ...) -> None: ...

class AbsenceRh(_message.Message):
    __slots__ = ("type_absence", "date_debut", "date_fin")
    TYPE_ABSENCE_FIELD_NUMBER: _ClassVar[int]
    DATE_DEBUT_FIELD_NUMBER: _ClassVar[int]
    DATE_FIN_FIELD_NUMBER: _ClassVar[int]
    type_absence: str
    date_debut: str
    date_fin: str
    def __init__(self, type_absence: _Optional[str] = ..., date_debut: _Optional[str] = ..., date_fin: _Optional[str] = ...) -> None: ...

class HeureSup(_message.Message):
    __slots__ = ("code", "nombre")
    CODE_FIELD_NUMBER: _ClassVar[int]
    NOMBRE_FIELD_NUMBER: _ClassVar[int]
    code: str
    nombre: float
    def __init__(self, code: _Optional[str] = ..., nombre: _Optional[float] = ...) -> None: ...

class RegimePrime(_message.Message):
    __slots__ = ("its", "cnps", "franchise_heures", "par_unite")
    ITS_FIELD_NUMBER: _ClassVar[int]
    CNPS_FIELD_NUMBER: _ClassVar[int]
    FRANCHISE_HEURES_FIELD_NUMBER: _ClassVar[int]
    PAR_UNITE_FIELD_NUMBER: _ClassVar[int]
    its: str
    cnps: str
    franchise_heures: float
    par_unite: bool
    def __init__(self, its: _Optional[str] = ..., cnps: _Optional[str] = ..., franchise_heures: _Optional[float] = ..., par_unite: bool = ...) -> None: ...

class Prime(_message.Message):
    __slots__ = ("code", "libelle", "montant", "base", "taux", "frais_justifies", "nombre", "regime")
    CODE_FIELD_NUMBER: _ClassVar[int]
    LIBELLE_FIELD_NUMBER: _ClassVar[int]
    MONTANT_FIELD_NUMBER: _ClassVar[int]
    BASE_FIELD_NUMBER: _ClassVar[int]
    TAUX_FIELD_NUMBER: _ClassVar[int]
    FRAIS_JUSTIFIES_FIELD_NUMBER: _ClassVar[int]
    NOMBRE_FIELD_NUMBER: _ClassVar[int]
    REGIME_FIELD_NUMBER: _ClassVar[int]
    code: str
    libelle: str
    montant: float
    base: float
    taux: float
    frais_justifies: bool
    nombre: float
    regime: RegimePrime
    def __init__(self, code: _Optional[str] = ..., libelle: _Optional[str] = ..., montant: _Optional[float] = ..., base: _Optional[float] = ..., taux: _Optional[float] = ..., frais_justifies: bool = ..., nombre: _Optional[float] = ..., regime: _Optional[_Union[RegimePrime, _Mapping]] = ...) -> None: ...

class OptionPaie(_message.Message):
    __slots__ = ("code", "libelle", "valeur_numerique")
    CODE_FIELD_NUMBER: _ClassVar[int]
    LIBELLE_FIELD_NUMBER: _ClassVar[int]
    VALEUR_NUMERIQUE_FIELD_NUMBER: _ClassVar[int]
    code: str
    libelle: str
    valeur_numerique: float
    def __init__(self, code: _Optional[str] = ..., libelle: _Optional[str] = ..., valeur_numerique: _Optional[float] = ...) -> None: ...

class Pret(_message.Message):
    __slots__ = ("id", "date_deblocage", "montant_mensualite", "reste_a_rembourser")
    ID_FIELD_NUMBER: _ClassVar[int]
    DATE_DEBLOCAGE_FIELD_NUMBER: _ClassVar[int]
    MONTANT_MENSUALITE_FIELD_NUMBER: _ClassVar[int]
    RESTE_A_REMBOURSER_FIELD_NUMBER: _ClassVar[int]
    id: int
    date_deblocage: str
    montant_mensualite: float
    reste_a_rembourser: float
    def __init__(self, id: _Optional[int] = ..., date_deblocage: _Optional[str] = ..., montant_mensualite: _Optional[float] = ..., reste_a_rembourser: _Optional[float] = ...) -> None: ...

class SoldeToutCompte(_message.Message):
    __slots__ = ("date_sortie", "indemnite_conges_payes", "indemnite_licenciement", "indemnite_preavis", "indemnite_autre")
    DATE_SORTIE_FIELD_NUMBER: _ClassVar[int]
    INDEMNITE_CONGES_PAYES_FIELD_NUMBER: _ClassVar[int]
    INDEMNITE_LICENCIEMENT_FIELD_NUMBER: _ClassVar[int]
    INDEMNITE_PREAVIS_FIELD_NUMBER: _ClassVar[int]
    INDEMNITE_AUTRE_FIELD_NUMBER: _ClassVar[int]
    date_sortie: str
    indemnite_conges_payes: float
    indemnite_licenciement: float
    indemnite_preavis: float
    indemnite_autre: float
    def __init__(self, date_sortie: _Optional[str] = ..., indemnite_conges_payes: _Optional[float] = ..., indemnite_licenciement: _Optional[float] = ..., indemnite_preavis: _Optional[float] = ..., indemnite_autre: _Optional[float] = ...) -> None: ...

class CalculerBulletinRequest(_message.Message):
    __slots__ = ("mois", "annee", "contrat", "salarie", "taux_at", "constantes", "absences", "absences_rh", "heures_sup", "primes", "options", "avantages_nature", "prets", "solde_tout_compte", "acompte_saisi", "acomptes_valides")
    class ConstantesEntry(_message.Message):
        __slots__ = ("key", "value")
        KEY_FIELD_NUMBER: _ClassVar[int]
        VALUE_FIELD_NUMBER: _ClassVar[int]
        key: str
        value: float
        def __init__(self, key: _Optional[str] = ..., value: _Optional[float] = ...) -> None: ...
    MOIS_FIELD_NUMBER: _ClassVar[int]
    ANNEE_FIELD_NUMBER: _ClassVar[int]
    CONTRAT_FIELD_NUMBER: _ClassVar[int]
    SALARIE_FIELD_NUMBER: _ClassVar[int]
    TAUX_AT_FIELD_NUMBER: _ClassVar[int]
    CONSTANTES_FIELD_NUMBER: _ClassVar[int]
    ABSENCES_FIELD_NUMBER: _ClassVar[int]
    ABSENCES_RH_FIELD_NUMBER: _ClassVar[int]
    HEURES_SUP_FIELD_NUMBER: _ClassVar[int]
    PRIMES_FIELD_NUMBER: _ClassVar[int]
    OPTIONS_FIELD_NUMBER: _ClassVar[int]
    AVANTAGES_NATURE_FIELD_NUMBER: _ClassVar[int]
    PRETS_FIELD_NUMBER: _ClassVar[int]
    SOLDE_TOUT_COMPTE_FIELD_NUMBER: _ClassVar[int]
    ACOMPTE_SAISI_FIELD_NUMBER: _ClassVar[int]
    ACOMPTES_VALIDES_FIELD_NUMBER: _ClassVar[int]
    mois: int
    annee: int
    contrat: ContratPaie
    salarie: SalariePaie
    taux_at: float
    constantes: _containers.ScalarMap[str, float]
    absences: _containers.RepeatedCompositeFieldContainer[AbsenceSaisie]
    absences_rh: _containers.RepeatedCompositeFieldContainer[AbsenceRh]
    heures_sup: _containers.RepeatedCompositeFieldContainer[HeureSup]
    primes: _containers.RepeatedCompositeFieldContainer[Prime]
    options: _containers.RepeatedCompositeFieldContainer[OptionPaie]
    avantages_nature: AvantagesNatureSaisis
    prets: _containers.RepeatedCompositeFieldContainer[Pret]
    solde_tout_compte: SoldeToutCompte
    acompte_saisi: float
    acomptes_valides: float
    def __init__(self, mois: _Optional[int] = ..., annee: _Optional[int] = ..., contrat: _Optional[_Union[ContratPaie, _Mapping]] = ..., salarie: _Optional[_Union[SalariePaie, _Mapping]] = ..., taux_at: _Optional[float] = ..., constantes: _Optional[_Mapping[str, float]] = ..., absences: _Optional[_Iterable[_Union[AbsenceSaisie, _Mapping]]] = ..., absences_rh: _Optional[_Iterable[_Union[AbsenceRh, _Mapping]]] = ..., heures_sup: _Optional[_Iterable[_Union[HeureSup, _Mapping]]] = ..., primes: _Optional[_Iterable[_Union[Prime, _Mapping]]] = ..., options: _Optional[_Iterable[_Union[OptionPaie, _Mapping]]] = ..., avantages_nature: _Optional[_Union[AvantagesNatureSaisis, _Mapping]] = ..., prets: _Optional[_Iterable[_Union[Pret, _Mapping]]] = ..., solde_tout_compte: _Optional[_Union[SoldeToutCompte, _Mapping]] = ..., acompte_saisi: _Optional[float] = ..., acomptes_valides: _Optional[float] = ...) -> None: ...

class CalculerBulletinResponse(_message.Message):
    __slots__ = ("lignes", "salaire_brut", "cotisations_salariales", "cotisations_patronales", "net_a_payer", "net_imposable")
    LIGNES_FIELD_NUMBER: _ClassVar[int]
    SALAIRE_BRUT_FIELD_NUMBER: _ClassVar[int]
    COTISATIONS_SALARIALES_FIELD_NUMBER: _ClassVar[int]
    COTISATIONS_PATRONALES_FIELD_NUMBER: _ClassVar[int]
    NET_A_PAYER_FIELD_NUMBER: _ClassVar[int]
    NET_IMPOSABLE_FIELD_NUMBER: _ClassVar[int]
    lignes: _containers.RepeatedCompositeFieldContainer[Ligne]
    salaire_brut: float
    cotisations_salariales: float
    cotisations_patronales: float
    net_a_payer: float
    net_imposable: float
    def __init__(self, lignes: _Optional[_Iterable[_Union[Ligne, _Mapping]]] = ..., salaire_brut: _Optional[float] = ..., cotisations_salariales: _Optional[float] = ..., cotisations_patronales: _Optional[float] = ..., net_a_payer: _Optional[float] = ..., net_imposable: _Optional[float] = ...) -> None: ...

class CalculerBulletinsRequest(_message.Message):
    __slots__ = ("bulletins",)
    BULLETINS_FIELD_NUMBER: _ClassVar[int]
    bulletins: _containers.RepeatedCompositeFieldContainer[CalculerBulletinRequest]
    def __init__(self, bulletins: _Optional[_Iterable[_Union[CalculerBulletinRequest, _Mapping]]] = ...) -> None: ...

class ResultatBulletinLot(_message.Message):
    __slots__ = ("bulletin", "erreur")
    BULLETIN_FIELD_NUMBER: _ClassVar[int]
    ERREUR_FIELD_NUMBER: _ClassVar[int]
    bulletin: CalculerBulletinResponse
    erreur: str
    def __init__(self, bulletin: _Optional[_Union[CalculerBulletinResponse, _Mapping]] = ..., erreur: _Optional[str] = ...) -> None: ...

class CalculerBulletinsResponse(_message.Message):
    __slots__ = ("resultats",)
    RESULTATS_FIELD_NUMBER: _ClassVar[int]
    resultats: _containers.RepeatedCompositeFieldContainer[ResultatBulletinLot]
    def __init__(self, resultats: _Optional[_Iterable[_Union[ResultatBulletinLot, _Mapping]]] = ...) -> None: ...

class SimulationAbsence(_message.Message):
    __slots__ = ("code", "nbr_heures", "nbr_jours")
    CODE_FIELD_NUMBER: _ClassVar[int]
    NBR_HEURES_FIELD_NUMBER: _ClassVar[int]
    NBR_JOURS_FIELD_NUMBER: _ClassVar[int]
    code: str
    nbr_heures: float
    nbr_jours: float
    def __init__(self, code: _Optional[str] = ..., nbr_heures: _Optional[float] = ..., nbr_jours: _Optional[float] = ...) -> None: ...

class SimulerBulletinRequest(_message.Message):
    __slots__ = ("salaire_mensuel", "salaire_horaire", "type_salaire", "horaire_mensuel_standard", "taux_at", "unite_temps", "sursalaire", "expatrie", "indemnite_transport", "dotation_telephonique", "acompte", "absences", "heures_sup", "primes", "mode_calcul", "situation_matrimoniale", "enfants_charge", "constantes")
    class ConstantesEntry(_message.Message):
        __slots__ = ("key", "value")
        KEY_FIELD_NUMBER: _ClassVar[int]
        VALUE_FIELD_NUMBER: _ClassVar[int]
        key: str
        value: float
        def __init__(self, key: _Optional[str] = ..., value: _Optional[float] = ...) -> None: ...
    SALAIRE_MENSUEL_FIELD_NUMBER: _ClassVar[int]
    SALAIRE_HORAIRE_FIELD_NUMBER: _ClassVar[int]
    TYPE_SALAIRE_FIELD_NUMBER: _ClassVar[int]
    HORAIRE_MENSUEL_STANDARD_FIELD_NUMBER: _ClassVar[int]
    TAUX_AT_FIELD_NUMBER: _ClassVar[int]
    UNITE_TEMPS_FIELD_NUMBER: _ClassVar[int]
    SURSALAIRE_FIELD_NUMBER: _ClassVar[int]
    EXPATRIE_FIELD_NUMBER: _ClassVar[int]
    INDEMNITE_TRANSPORT_FIELD_NUMBER: _ClassVar[int]
    DOTATION_TELEPHONIQUE_FIELD_NUMBER: _ClassVar[int]
    ACOMPTE_FIELD_NUMBER: _ClassVar[int]
    ABSENCES_FIELD_NUMBER: _ClassVar[int]
    HEURES_SUP_FIELD_NUMBER: _ClassVar[int]
    PRIMES_FIELD_NUMBER: _ClassVar[int]
    MODE_CALCUL_FIELD_NUMBER: _ClassVar[int]
    SITUATION_MATRIMONIALE_FIELD_NUMBER: _ClassVar[int]
    ENFANTS_CHARGE_FIELD_NUMBER: _ClassVar[int]
    CONSTANTES_FIELD_NUMBER: _ClassVar[int]
    salaire_mensuel: float
    salaire_horaire: float
    type_salaire: str
    horaire_mensuel_standard: float
    taux_at: float
    unite_temps: str
    sursalaire: float
    expatrie: bool
    indemnite_transport: float
    dotation_telephonique: float
    acompte: float
    absences: _containers.RepeatedCompositeFieldContainer[SimulationAbsence]
    heures_sup: _containers.RepeatedCompositeFieldContainer[HeureSup]
    primes: _containers.RepeatedCompositeFieldContainer[Prime]
    mode_calcul: str
    situation_matrimoniale: str
    enfants_charge: int
    constantes: _containers.ScalarMap[str, float]
    def __init__(self, salaire_mensuel: _Optional[float] = ..., salaire_horaire: _Optional[float] = ..., type_salaire: _Optional[str] = ..., horaire_mensuel_standard: _Optional[float] = ..., taux_at: _Optional[float] = ..., unite_temps: _Optional[str] = ..., sursalaire: _Optional[float] = ..., expatrie: bool = ..., indemnite_transport: _Optional[float] = ..., dotation_telephonique: _Optional[float] = ..., acompte: _Optional[float] = ..., absences: _Optional[_Iterable[_Union[SimulationAbsence, _Mapping]]] = ..., heures_sup: _Optional[_Iterable[_Union[HeureSup, _Mapping]]] = ..., primes: _Optional[_Iterable[_Union[Prime, _Mapping]]] = ..., mode_calcul: _Optional[str] = ..., situation_matrimoniale: _Optional[str] = ..., enfants_charge: _Optional[int] = ..., constantes: _Optional[_Mapping[str, float]] = ...) -> None: ...

class CumulSimulation(_message.Message):
    __slots__ = ("heures_jours", "heures_supp", "jours_absences", "salaire_brut", "brut_imposable", "brut_cnps", "brut_conges", "ibs", "ricf", "cmu", "cot_retraite")
    HEURES_JOURS_FIELD_NUMBER: _ClassVar[int]
    HEURES_SUPP_FIELD_NUMBER: _ClassVar[int]
    JOURS_ABSENCES_FIELD_NUMBER: _ClassVar[int]
    SALAIRE_BRUT_FIELD_NUMBER: _ClassVar[int]
    BRUT_IMPOSABLE_FIELD_NUMBER: _ClassVar[int]
    BRUT_CNPS_FIELD_NUMBER: _ClassVar[int]
    BRUT_CONGES_FIELD_NUMBER: _ClassVar[int]
    IBS_FIELD_NUMBER: _ClassVar[int]
    RICF_FIELD_NUMBER: _ClassVar[int]
    CMU_FIELD_NUMBER: _ClassVar[int]
    COT_RETRAITE_FIELD_NUMBER: _ClassVar[int]
    heures_jours: float
    heures_supp: float
    jours_absences: float
    salaire_brut: float
    brut_imposable: float
    brut_cnps: float
    brut_conges: float
    ibs: float
    ricf: float
    cmu: float
    cot_retraite: float
    def __init__(self, heures_jours: _Optional[float] = ..., heures_supp: _Optional[float] = ..., jours_absences: _Optional[float] = ..., salaire_brut: _Optional[float] = ..., brut_imposable: _Optional[float] = ..., brut_cnps: _Optional[float] = ..., brut_conges: _Optional[float] = ..., ibs: _Optional[float] = ..., ricf: _Optional[float] = ..., cmu: _Optional[float] = ..., cot_retraite: _Optional[float] = ...) -> None: ...

class SimulerBulletinResponse(_message.Message):
    __slots__ = ("salaire_brut", "cotisations_salariales", "cotisations_patronales", "net_a_payer", "net_imposable", "lignes", "cumuls")
    SALAIRE_BRUT_FIELD_NUMBER: _ClassVar[int]
    COTISATIONS_SALARIALES_FIELD_NUMBER: _ClassVar[int]
    COTISATIONS_PATRONALES_FIELD_NUMBER: _ClassVar[int]
    NET_A_PAYER_FIELD_NUMBER: _ClassVar[int]
    NET_IMPOSABLE_FIELD_NUMBER: _ClassVar[int]
    LIGNES_FIELD_NUMBER: _ClassVar[int]
    CUMULS_FIELD_NUMBER: _ClassVar[int]
    salaire_brut: float
    cotisations_salariales: float
    cotisations_patronales: float
    net_a_payer: float
    net_imposable: float
    lignes: _containers.RepeatedCompositeFieldContainer[Ligne]
    cumuls: CumulSimulation
    def __init__(self, salaire_brut: _Optional[float] = ..., cotisations_salariales: _Optional[float] = ..., cotisations_patronales: _Optional[float] = ..., net_a_payer: _Optional[float] = ..., net_imposable: _Optional[float] = ..., lignes: _Optional[_Iterable[_Union[Ligne, _Mapping]]] = ..., cumuls: _Optional[_Union[CumulSimulation, _Mapping]] = ...) -> None: ...

class CalculerItsRequest(_message.Message):
    __slots__ = ("base_imposable", "situation_matrimoniale", "enfants_charge", "ricf_par_part")
    BASE_IMPOSABLE_FIELD_NUMBER: _ClassVar[int]
    SITUATION_MATRIMONIALE_FIELD_NUMBER: _ClassVar[int]
    ENFANTS_CHARGE_FIELD_NUMBER: _ClassVar[int]
    RICF_PAR_PART_FIELD_NUMBER: _ClassVar[int]
    base_imposable: float
    situation_matrimoniale: str
    enfants_charge: int
    ricf_par_part: float
    def __init__(self, base_imposable: _Optional[float] = ..., situation_matrimoniale: _Optional[str] = ..., enfants_charge: _Optional[int] = ..., ricf_par_part: _Optional[float] = ...) -> None: ...

class CalculerItsResponse(_message.Message):
    __slots__ = ("ibs", "parts", "ricf_applicable")
    IBS_FIELD_NUMBER: _ClassVar[int]
    PARTS_FIELD_NUMBER: _ClassVar[int]
    RICF_APPLICABLE_FIELD_NUMBER: _ClassVar[int]
    ibs: float
    parts: float
    ricf_applicable: float
    def __init__(self, ibs: _Optional[float] = ..., parts: _Optional[float] = ..., ricf_applicable: _Optional[float] = ...) -> None: ...

class ResoudreBrutRequest(_message.Message):
    __slots__ = ("unite", "type_salaire", "base_standard", "montant_saisi", "sursalaire_contrat")
    UNITE_FIELD_NUMBER: _ClassVar[int]
    TYPE_SALAIRE_FIELD_NUMBER: _ClassVar[int]
    BASE_STANDARD_FIELD_NUMBER: _ClassVar[int]
    MONTANT_SAISI_FIELD_NUMBER: _ClassVar[int]
    SURSALAIRE_CONTRAT_FIELD_NUMBER: _ClassVar[int]
    unite: str
    type_salaire: str
    base_standard: float
    montant_saisi: float
    sursalaire_contrat: float
    def __init__(self, unite: _Optional[str] = ..., type_salaire: _Optional[str] = ..., base_standard: _Optional[float] = ..., montant_saisi: _Optional[float] = ..., sursalaire_contrat: _Optional[float] = ...) -> None: ...

class ResoudreBrutResponse(_message.Message):
    __slots__ = ("brut_mensuel", "salaire_de_base", "sursalaire")
    BRUT_MENSUEL_FIELD_NUMBER: _ClassVar[int]
    SALAIRE_DE_BASE_FIELD_NUMBER: _ClassVar[int]
    SURSALAIRE_FIELD_NUMBER: _ClassVar[int]
    brut_mensuel: float
    salaire_de_base: float
    sursalaire: float
    def __init__(self, brut_mensuel: _Optional[float] = ..., salaire_de_base: _Optional[float] = ..., sursalaire: _Optional[float] = ...) -> None: ...

class MajorationHeureSupRequest(_message.Message):
    __slots__ = ("code",)
    CODE_FIELD_NUMBER: _ClassVar[int]
    code: str
    def __init__(self, code: _Optional[str] = ...) -> None: ...

class MajorationHeureSupResponse(_message.Message):
    __slots__ = ("majoration",)
    MAJORATION_FIELD_NUMBER: _ClassVar[int]
    majoration: float
    def __init__(self, majoration: _Optional[float] = ...) -> None: ...

class AvantageVehiculeRequest(_message.Message):
    __slots__ = ("type_mise_a_disposition", "cout_carburant", "cout_entretien", "cout_assurance", "cout_vignette", "cout_autres", "nombre_beneficiaires", "forfait_mensuel_par_salarie", "valeur_reelle_mensuelle", "participation_salarie", "valeur_reelle_cnps")
    TYPE_MISE_A_DISPOSITION_FIELD_NUMBER: _ClassVar[int]
    COUT_CARBURANT_FIELD_NUMBER: _ClassVar[int]
    COUT_ENTRETIEN_FIELD_NUMBER: _ClassVar[int]
    COUT_ASSURANCE_FIELD_NUMBER: _ClassVar[int]
    COUT_VIGNETTE_FIELD_NUMBER: _ClassVar[int]
    COUT_AUTRES_FIELD_NUMBER: _ClassVar[int]
    NOMBRE_BENEFICIAIRES_FIELD_NUMBER: _ClassVar[int]
    FORFAIT_MENSUEL_PAR_SALARIE_FIELD_NUMBER: _ClassVar[int]
    VALEUR_REELLE_MENSUELLE_FIELD_NUMBER: _ClassVar[int]
    PARTICIPATION_SALARIE_FIELD_NUMBER: _ClassVar[int]
    VALEUR_REELLE_CNPS_FIELD_NUMBER: _ClassVar[int]
    type_mise_a_disposition: str
    cout_carburant: float
    cout_entretien: float
    cout_assurance: float
    cout_vignette: float
    cout_autres: float
    nombre_beneficiaires: int
    forfait_mensuel_par_salarie: float
    valeur_reelle_mensuelle: float
    participation_salarie: float
    valeur_reelle_cnps: float
    def __init__(self, type_mise_a_disposition: _Optional[str] = ..., cout_carburant: _Optional[float] = ..., cout_entretien: _Optional[float] = ..., cout_assurance: _Optional[float] = ..., cout_vignette: _Optional[float] = ..., cout_autres: _Optional[float] = ..., nombre_beneficiaires: _Optional[int] = ..., forfait_mensuel_par_salarie: _Optional[float] = ..., valeur_reelle_mensuelle: _Optional[float] = ..., participation_salarie: _Optional[float] = ..., valeur_reelle_cnps: _Optional[float] = ...) -> None: ...

class ResultatVehicule(_message.Message):
    __slots__ = ("type_mise_a_disposition", "libelle_type", "cout_total_mensuel", "nombre_beneficiaires", "valeur_brute_par_salarie", "exoneration_transport_collectif", "participation_salarie", "avantage_imposable", "traitement_fiscal", "valeur_reelle_cnps")
    TYPE_MISE_A_DISPOSITION_FIELD_NUMBER: _ClassVar[int]
    LIBELLE_TYPE_FIELD_NUMBER: _ClassVar[int]
    COUT_TOTAL_MENSUEL_FIELD_NUMBER: _ClassVar[int]
    NOMBRE_BENEFICIAIRES_FIELD_NUMBER: _ClassVar[int]
    VALEUR_BRUTE_PAR_SALARIE_FIELD_NUMBER: _ClassVar[int]
    EXONERATION_TRANSPORT_COLLECTIF_FIELD_NUMBER: _ClassVar[int]
    PARTICIPATION_SALARIE_FIELD_NUMBER: _ClassVar[int]
    AVANTAGE_IMPOSABLE_FIELD_NUMBER: _ClassVar[int]
    TRAITEMENT_FISCAL_FIELD_NUMBER: _ClassVar[int]
    VALEUR_REELLE_CNPS_FIELD_NUMBER: _ClassVar[int]
    type_mise_a_disposition: str
    libelle_type: str
    cout_total_mensuel: float
    nombre_beneficiaires: int
    valeur_brute_par_salarie: float
    exoneration_transport_collectif: float
    participation_salarie: float
    avantage_imposable: float
    traitement_fiscal: str
    valeur_reelle_cnps: float
    def __init__(self, type_mise_a_disposition: _Optional[str] = ..., libelle_type: _Optional[str] = ..., cout_total_mensuel: _Optional[float] = ..., nombre_beneficiaires: _Optional[int] = ..., valeur_brute_par_salarie: _Optional[float] = ..., exoneration_transport_collectif: _Optional[float] = ..., participation_salarie: _Optional[float] = ..., avantage_imposable: _Optional[float] = ..., traitement_fiscal: _Optional[str] = ..., valeur_reelle_cnps: _Optional[float] = ...) -> None: ...

class ParametresAvantages(_message.Message):
    __slots__ = ("logement_fourni", "mobilier_fourni", "electricite_prise_en_charge", "eau_prise_en_charge", "nombre_pieces", "nombre_climatiseurs", "piscine", "nombre_gardiens", "nombre_employes_maison", "nombre_cuisiniers", "cout_mensuel_repas", "exoneration_repas_applicable", "autres_avantages_cout_reel", "participation_salarie_hors_vehicule", "valeur_reelle_avantages_hors_vehicule_cnps")
    LOGEMENT_FOURNI_FIELD_NUMBER: _ClassVar[int]
    MOBILIER_FOURNI_FIELD_NUMBER: _ClassVar[int]
    ELECTRICITE_PRISE_EN_CHARGE_FIELD_NUMBER: _ClassVar[int]
    EAU_PRISE_EN_CHARGE_FIELD_NUMBER: _ClassVar[int]
    NOMBRE_PIECES_FIELD_NUMBER: _ClassVar[int]
    NOMBRE_CLIMATISEURS_FIELD_NUMBER: _ClassVar[int]
    PISCINE_FIELD_NUMBER: _ClassVar[int]
    NOMBRE_GARDIENS_FIELD_NUMBER: _ClassVar[int]
    NOMBRE_EMPLOYES_MAISON_FIELD_NUMBER: _ClassVar[int]
    NOMBRE_CUISINIERS_FIELD_NUMBER: _ClassVar[int]
    COUT_MENSUEL_REPAS_FIELD_NUMBER: _ClassVar[int]
    EXONERATION_REPAS_APPLICABLE_FIELD_NUMBER: _ClassVar[int]
    AUTRES_AVANTAGES_COUT_REEL_FIELD_NUMBER: _ClassVar[int]
    PARTICIPATION_SALARIE_HORS_VEHICULE_FIELD_NUMBER: _ClassVar[int]
    VALEUR_REELLE_AVANTAGES_HORS_VEHICULE_CNPS_FIELD_NUMBER: _ClassVar[int]
    logement_fourni: bool
    mobilier_fourni: bool
    electricite_prise_en_charge: bool
    eau_prise_en_charge: bool
    nombre_pieces: int
    nombre_climatiseurs: float
    piscine: bool
    nombre_gardiens: float
    nombre_employes_maison: float
    nombre_cuisiniers: float
    cout_mensuel_repas: float
    exoneration_repas_applicable: bool
    autres_avantages_cout_reel: float
    participation_salarie_hors_vehicule: float
    valeur_reelle_avantages_hors_vehicule_cnps: float
    def __init__(self, logement_fourni: bool = ..., mobilier_fourni: bool = ..., electricite_prise_en_charge: bool = ..., eau_prise_en_charge: bool = ..., nombre_pieces: _Optional[int] = ..., nombre_climatiseurs: _Optional[float] = ..., piscine: bool = ..., nombre_gardiens: _Optional[float] = ..., nombre_employes_maison: _Optional[float] = ..., nombre_cuisiniers: _Optional[float] = ..., cout_mensuel_repas: _Optional[float] = ..., exoneration_repas_applicable: bool = ..., autres_avantages_cout_reel: _Optional[float] = ..., participation_salarie_hors_vehicule: _Optional[float] = ..., valeur_reelle_avantages_hors_vehicule_cnps: _Optional[float] = ...) -> None: ...

class AvantagesNatureSaisis(_message.Message):
    __slots__ = ("parametres", "vehicule")
    PARAMETRES_FIELD_NUMBER: _ClassVar[int]
    VEHICULE_FIELD_NUMBER: _ClassVar[int]
    parametres: ParametresAvantages
    vehicule: AvantageVehiculeRequest
    def __init__(self, parametres: _Optional[_Union[ParametresAvantages, _Mapping]] = ..., vehicule: _Optional[_Union[AvantageVehiculeRequest, _Mapping]] = ...) -> None: ...

class AvantagesNatureRequest(_message.Message):
    __slots__ = ("salaire_et_primes_imposables", "parametres", "vehicule")
    SALAIRE_ET_PRIMES_IMPOSABLES_FIELD_NUMBER: _ClassVar[int]
    PARAMETRES_FIELD_NUMBER: _ClassVar[int]
    VEHICULE_FIELD_NUMBER: _ClassVar[int]
    salaire_et_primes_imposables: float
    parametres: ParametresAvantages
    vehicule: ResultatVehicule
    def __init__(self, salaire_et_primes_imposables: _Optional[float] = ..., parametres: _Optional[_Union[ParametresAvantages, _Mapping]] = ..., vehicule: _Optional[_Union[ResultatVehicule, _Mapping]] = ...) -> None: ...

class ComposanteAvantage(_message.Message):
    __slots__ = ("code", "libelle", "base_calcul", "montant")
    CODE_FIELD_NUMBER: _ClassVar[int]
    LIBELLE_FIELD_NUMBER: _ClassVar[int]
    BASE_CALCUL_FIELD_NUMBER: _ClassVar[int]
    MONTANT_FIELD_NUMBER: _ClassVar[int]
    code: str
    libelle: str
    base_calcul: str
    montant: float
    def __init__(self, code: _Optional[str] = ..., libelle: _Optional[str] = ..., base_calcul: _Optional[str] = ..., montant: _Optional[float] = ...) -> None: ...

class ResultatAvantagesNature(_message.Message):
    __slots__ = ("composantes", "total_avant_participation", "participation_salarie", "avantage_imposable", "salaire_imposable", "salaire_brut_imposable", "base_cnps_indicative", "ecart_fiscal_cnps", "valeur_reelle_avantages", "alertes")
    COMPOSANTES_FIELD_NUMBER: _ClassVar[int]
    TOTAL_AVANT_PARTICIPATION_FIELD_NUMBER: _ClassVar[int]
    PARTICIPATION_SALARIE_FIELD_NUMBER: _ClassVar[int]
    AVANTAGE_IMPOSABLE_FIELD_NUMBER: _ClassVar[int]
    SALAIRE_IMPOSABLE_FIELD_NUMBER: _ClassVar[int]
    SALAIRE_BRUT_IMPOSABLE_FIELD_NUMBER: _ClassVar[int]
    BASE_CNPS_INDICATIVE_FIELD_NUMBER: _ClassVar[int]
    ECART_FISCAL_CNPS_FIELD_NUMBER: _ClassVar[int]
    VALEUR_REELLE_AVANTAGES_FIELD_NUMBER: _ClassVar[int]
    ALERTES_FIELD_NUMBER: _ClassVar[int]
    composantes: _containers.RepeatedCompositeFieldContainer[ComposanteAvantage]
    total_avant_participation: float
    participation_salarie: float
    avantage_imposable: float
    salaire_imposable: float
    salaire_brut_imposable: float
    base_cnps_indicative: float
    ecart_fiscal_cnps: float
    valeur_reelle_avantages: float
    alertes: _containers.RepeatedScalarFieldContainer[str]
    def __init__(self, composantes: _Optional[_Iterable[_Union[ComposanteAvantage, _Mapping]]] = ..., total_avant_participation: _Optional[float] = ..., participation_salarie: _Optional[float] = ..., avantage_imposable: _Optional[float] = ..., salaire_imposable: _Optional[float] = ..., salaire_brut_imposable: _Optional[float] = ..., base_cnps_indicative: _Optional[float] = ..., ecart_fiscal_cnps: _Optional[float] = ..., valeur_reelle_avantages: _Optional[float] = ..., alertes: _Optional[_Iterable[str]] = ...) -> None: ...

class TrancheIndemnite(_message.Message):
    __slots__ = ("libelle", "mois_retenus", "annees_equivalentes", "taux", "salaire_reference", "montant")
    LIBELLE_FIELD_NUMBER: _ClassVar[int]
    MOIS_RETENUS_FIELD_NUMBER: _ClassVar[int]
    ANNEES_EQUIVALENTES_FIELD_NUMBER: _ClassVar[int]
    TAUX_FIELD_NUMBER: _ClassVar[int]
    SALAIRE_REFERENCE_FIELD_NUMBER: _ClassVar[int]
    MONTANT_FIELD_NUMBER: _ClassVar[int]
    libelle: str
    mois_retenus: float
    annees_equivalentes: float
    taux: float
    salaire_reference: float
    montant: float
    def __init__(self, libelle: _Optional[str] = ..., mois_retenus: _Optional[float] = ..., annees_equivalentes: _Optional[float] = ..., taux: _Optional[float] = ..., salaire_reference: _Optional[float] = ..., montant: _Optional[float] = ...) -> None: ...

class IndemniteRuptureRequest(_message.Message):
    __slots__ = ("salaires_12_mois", "anciennete_mois", "faute_lourde", "depart_retraite", "anciennete_minimum_requise")
    SALAIRES_12_MOIS_FIELD_NUMBER: _ClassVar[int]
    ANCIENNETE_MOIS_FIELD_NUMBER: _ClassVar[int]
    FAUTE_LOURDE_FIELD_NUMBER: _ClassVar[int]
    DEPART_RETRAITE_FIELD_NUMBER: _ClassVar[int]
    ANCIENNETE_MINIMUM_REQUISE_FIELD_NUMBER: _ClassVar[int]
    salaires_12_mois: _containers.RepeatedCompositeFieldContainer[ValeurOptionnelle]
    anciennete_mois: int
    faute_lourde: bool
    depart_retraite: bool
    anciennete_minimum_requise: bool
    def __init__(self, salaires_12_mois: _Optional[_Iterable[_Union[ValeurOptionnelle, _Mapping]]] = ..., anciennete_mois: _Optional[int] = ..., faute_lourde: bool = ..., depart_retraite: bool = ..., anciennete_minimum_requise: bool = ...) -> None: ...

class ResultatIndemniteRupture(_message.Message):
    __slots__ = ("anciennete_mois", "anciennete_annees", "salaire_global_moyen", "total_salaires_retenus", "nombre_salaires_retenus", "eligible", "motif_ineligibilite", "tranches", "montant")
    ANCIENNETE_MOIS_FIELD_NUMBER: _ClassVar[int]
    ANCIENNETE_ANNEES_FIELD_NUMBER: _ClassVar[int]
    SALAIRE_GLOBAL_MOYEN_FIELD_NUMBER: _ClassVar[int]
    TOTAL_SALAIRES_RETENUS_FIELD_NUMBER: _ClassVar[int]
    NOMBRE_SALAIRES_RETENUS_FIELD_NUMBER: _ClassVar[int]
    ELIGIBLE_FIELD_NUMBER: _ClassVar[int]
    MOTIF_INELIGIBILITE_FIELD_NUMBER: _ClassVar[int]
    TRANCHES_FIELD_NUMBER: _ClassVar[int]
    MONTANT_FIELD_NUMBER: _ClassVar[int]
    anciennete_mois: int
    anciennete_annees: float
    salaire_global_moyen: float
    total_salaires_retenus: float
    nombre_salaires_retenus: int
    eligible: bool
    motif_ineligibilite: str
    tranches: _containers.RepeatedCompositeFieldContainer[TrancheIndemnite]
    montant: float
    def __init__(self, anciennete_mois: _Optional[int] = ..., anciennete_annees: _Optional[float] = ..., salaire_global_moyen: _Optional[float] = ..., total_salaires_retenus: _Optional[float] = ..., nombre_salaires_retenus: _Optional[int] = ..., eligible: bool = ..., motif_ineligibilite: _Optional[str] = ..., tranches: _Optional[_Iterable[_Union[TrancheIndemnite, _Mapping]]] = ..., montant: _Optional[float] = ...) -> None: ...

class IndemniteDecesRequest(_message.Message):
    __slots__ = ("salaires_12_mois", "anciennete_mois", "smhc_mensuel", "conditions_retraite_remplies")
    SALAIRES_12_MOIS_FIELD_NUMBER: _ClassVar[int]
    ANCIENNETE_MOIS_FIELD_NUMBER: _ClassVar[int]
    SMHC_MENSUEL_FIELD_NUMBER: _ClassVar[int]
    CONDITIONS_RETRAITE_REMPLIES_FIELD_NUMBER: _ClassVar[int]
    salaires_12_mois: _containers.RepeatedCompositeFieldContainer[ValeurOptionnelle]
    anciennete_mois: int
    smhc_mensuel: float
    conditions_retraite_remplies: bool
    def __init__(self, salaires_12_mois: _Optional[_Iterable[_Union[ValeurOptionnelle, _Mapping]]] = ..., anciennete_mois: _Optional[int] = ..., smhc_mensuel: _Optional[float] = ..., conditions_retraite_remplies: bool = ...) -> None: ...

class ResultatIndemniteDeces(_message.Message):
    __slots__ = ("anciennete_mois", "salaire_global_moyen", "eligible", "motif_eligibilite", "indemnite_rupture", "tranches", "multiplicateur_frais_funeraires", "smhc_mensuel", "frais_funeraires", "total")
    ANCIENNETE_MOIS_FIELD_NUMBER: _ClassVar[int]
    SALAIRE_GLOBAL_MOYEN_FIELD_NUMBER: _ClassVar[int]
    ELIGIBLE_FIELD_NUMBER: _ClassVar[int]
    MOTIF_ELIGIBILITE_FIELD_NUMBER: _ClassVar[int]
    INDEMNITE_RUPTURE_FIELD_NUMBER: _ClassVar[int]
    TRANCHES_FIELD_NUMBER: _ClassVar[int]
    MULTIPLICATEUR_FRAIS_FUNERAIRES_FIELD_NUMBER: _ClassVar[int]
    SMHC_MENSUEL_FIELD_NUMBER: _ClassVar[int]
    FRAIS_FUNERAIRES_FIELD_NUMBER: _ClassVar[int]
    TOTAL_FIELD_NUMBER: _ClassVar[int]
    anciennete_mois: int
    salaire_global_moyen: float
    eligible: bool
    motif_eligibilite: str
    indemnite_rupture: float
    tranches: _containers.RepeatedCompositeFieldContainer[TrancheIndemnite]
    multiplicateur_frais_funeraires: int
    smhc_mensuel: float
    frais_funeraires: float
    total: float
    def __init__(self, anciennete_mois: _Optional[int] = ..., salaire_global_moyen: _Optional[float] = ..., eligible: bool = ..., motif_eligibilite: _Optional[str] = ..., indemnite_rupture: _Optional[float] = ..., tranches: _Optional[_Iterable[_Union[TrancheIndemnite, _Mapping]]] = ..., multiplicateur_frais_funeraires: _Optional[int] = ..., smhc_mensuel: _Optional[float] = ..., frais_funeraires: _Optional[float] = ..., total: _Optional[float] = ...) -> None: ...

class IndemniteFinCddRequest(_message.Message):
    __slots__ = ("total_brut_cdd", "motif_fin")
    TOTAL_BRUT_CDD_FIELD_NUMBER: _ClassVar[int]
    MOTIF_FIN_FIELD_NUMBER: _ClassVar[int]
    total_brut_cdd: float
    motif_fin: str
    def __init__(self, total_brut_cdd: _Optional[float] = ..., motif_fin: _Optional[str] = ...) -> None: ...

class ResultatFinCdd(_message.Message):
    __slots__ = ("total_brut_cdd", "taux", "indemnite_theorique", "eligible", "motif", "indemnite_due")
    TOTAL_BRUT_CDD_FIELD_NUMBER: _ClassVar[int]
    TAUX_FIELD_NUMBER: _ClassVar[int]
    INDEMNITE_THEORIQUE_FIELD_NUMBER: _ClassVar[int]
    ELIGIBLE_FIELD_NUMBER: _ClassVar[int]
    MOTIF_FIELD_NUMBER: _ClassVar[int]
    INDEMNITE_DUE_FIELD_NUMBER: _ClassVar[int]
    total_brut_cdd: float
    taux: float
    indemnite_theorique: float
    eligible: bool
    motif: str
    indemnite_due: float
    def __init__(self, total_brut_cdd: _Optional[float] = ..., taux: _Optional[float] = ..., indemnite_theorique: _Optional[float] = ..., eligible: bool = ..., motif: _Optional[str] = ..., indemnite_due: _Optional[float] = ...) -> None: ...

class CongesPayesRequest(_message.Message):
    __slots__ = ("remunerations", "mois_service", "jours_supplementaires", "jours_pris", "anciennete_annees", "methode", "montant_manuel")
    REMUNERATIONS_FIELD_NUMBER: _ClassVar[int]
    MOIS_SERVICE_FIELD_NUMBER: _ClassVar[int]
    JOURS_SUPPLEMENTAIRES_FIELD_NUMBER: _ClassVar[int]
    JOURS_PRIS_FIELD_NUMBER: _ClassVar[int]
    ANCIENNETE_ANNEES_FIELD_NUMBER: _ClassVar[int]
    METHODE_FIELD_NUMBER: _ClassVar[int]
    MONTANT_MANUEL_FIELD_NUMBER: _ClassVar[int]
    remunerations: _containers.RepeatedCompositeFieldContainer[ValeurOptionnelle]
    mois_service: float
    jours_supplementaires: float
    jours_pris: float
    anciennete_annees: float
    methode: str
    montant_manuel: float
    def __init__(self, remunerations: _Optional[_Iterable[_Union[ValeurOptionnelle, _Mapping]]] = ..., mois_service: _Optional[float] = ..., jours_supplementaires: _Optional[float] = ..., jours_pris: _Optional[float] = ..., anciennete_annees: _Optional[float] = ..., methode: _Optional[str] = ..., montant_manuel: _Optional[float] = ...) -> None: ...

class ResultatConges(_message.Message):
    __slots__ = ("remuneration_totale", "nombre_mois_remuneres", "salaire_mensuel_moyen", "salaire_journalier", "mois_service", "jours_principaux_acquis", "jours_supplementaires", "total_jours_acquis", "jours_pris", "solde_jours_ouvrables", "solde_jours_calendaires", "jours_anciennete_indicatifs", "montant_conventionnel", "montant_decret", "methode_retenue", "montant_retenu", "allocation_principale", "comparaison", "alertes")
    REMUNERATION_TOTALE_FIELD_NUMBER: _ClassVar[int]
    NOMBRE_MOIS_REMUNERES_FIELD_NUMBER: _ClassVar[int]
    SALAIRE_MENSUEL_MOYEN_FIELD_NUMBER: _ClassVar[int]
    SALAIRE_JOURNALIER_FIELD_NUMBER: _ClassVar[int]
    MOIS_SERVICE_FIELD_NUMBER: _ClassVar[int]
    JOURS_PRINCIPAUX_ACQUIS_FIELD_NUMBER: _ClassVar[int]
    JOURS_SUPPLEMENTAIRES_FIELD_NUMBER: _ClassVar[int]
    TOTAL_JOURS_ACQUIS_FIELD_NUMBER: _ClassVar[int]
    JOURS_PRIS_FIELD_NUMBER: _ClassVar[int]
    SOLDE_JOURS_OUVRABLES_FIELD_NUMBER: _ClassVar[int]
    SOLDE_JOURS_CALENDAIRES_FIELD_NUMBER: _ClassVar[int]
    JOURS_ANCIENNETE_INDICATIFS_FIELD_NUMBER: _ClassVar[int]
    MONTANT_CONVENTIONNEL_FIELD_NUMBER: _ClassVar[int]
    MONTANT_DECRET_FIELD_NUMBER: _ClassVar[int]
    METHODE_RETENUE_FIELD_NUMBER: _ClassVar[int]
    MONTANT_RETENU_FIELD_NUMBER: _ClassVar[int]
    ALLOCATION_PRINCIPALE_FIELD_NUMBER: _ClassVar[int]
    COMPARAISON_FIELD_NUMBER: _ClassVar[int]
    ALERTES_FIELD_NUMBER: _ClassVar[int]
    remuneration_totale: float
    nombre_mois_remuneres: int
    salaire_mensuel_moyen: float
    salaire_journalier: float
    mois_service: float
    jours_principaux_acquis: float
    jours_supplementaires: float
    total_jours_acquis: float
    jours_pris: float
    solde_jours_ouvrables: float
    solde_jours_calendaires: float
    jours_anciennete_indicatifs: int
    montant_conventionnel: float
    montant_decret: float
    methode_retenue: str
    montant_retenu: float
    allocation_principale: float
    comparaison: str
    alertes: _containers.RepeatedScalarFieldContainer[str]
    def __init__(self, remuneration_totale: _Optional[float] = ..., nombre_mois_remuneres: _Optional[int] = ..., salaire_mensuel_moyen: _Optional[float] = ..., salaire_journalier: _Optional[float] = ..., mois_service: _Optional[float] = ..., jours_principaux_acquis: _Optional[float] = ..., jours_supplementaires: _Optional[float] = ..., total_jours_acquis: _Optional[float] = ..., jours_pris: _Optional[float] = ..., solde_jours_ouvrables: _Optional[float] = ..., solde_jours_calendaires: _Optional[float] = ..., jours_anciennete_indicatifs: _Optional[int] = ..., montant_conventionnel: _Optional[float] = ..., montant_decret: _Optional[float] = ..., methode_retenue: _Optional[str] = ..., montant_retenu: _Optional[float] = ..., allocation_principale: _Optional[float] = ..., comparaison: _Optional[str] = ..., alertes: _Optional[_Iterable[str]] = ...) -> None: ...

class GratificationRequest(_message.Message):
    __slots__ = ("smhc_mensuel", "jours_service", "taux_entreprise", "montant_fixe_annuel_entreprise", "jours_a_deduire")
    SMHC_MENSUEL_FIELD_NUMBER: _ClassVar[int]
    JOURS_SERVICE_FIELD_NUMBER: _ClassVar[int]
    TAUX_ENTREPRISE_FIELD_NUMBER: _ClassVar[int]
    MONTANT_FIXE_ANNUEL_ENTREPRISE_FIELD_NUMBER: _ClassVar[int]
    JOURS_A_DEDUIRE_FIELD_NUMBER: _ClassVar[int]
    smhc_mensuel: float
    jours_service: float
    taux_entreprise: float
    montant_fixe_annuel_entreprise: float
    jours_a_deduire: float
    def __init__(self, smhc_mensuel: _Optional[float] = ..., jours_service: _Optional[float] = ..., taux_entreprise: _Optional[float] = ..., montant_fixe_annuel_entreprise: _Optional[float] = ..., jours_a_deduire: _Optional[float] = ...) -> None: ...

class ResultatGratification(_message.Message):
    __slots__ = ("smhc_mensuel", "jours_service", "prorata", "minimum_annuel_temps_plein", "minimum_conventionnel_proratise", "montant_par_taux_entreprise", "montant_fixe_entreprise_proratise", "meilleur_montant_entreprise", "gratification_retenue", "alertes")
    SMHC_MENSUEL_FIELD_NUMBER: _ClassVar[int]
    JOURS_SERVICE_FIELD_NUMBER: _ClassVar[int]
    PRORATA_FIELD_NUMBER: _ClassVar[int]
    MINIMUM_ANNUEL_TEMPS_PLEIN_FIELD_NUMBER: _ClassVar[int]
    MINIMUM_CONVENTIONNEL_PRORATISE_FIELD_NUMBER: _ClassVar[int]
    MONTANT_PAR_TAUX_ENTREPRISE_FIELD_NUMBER: _ClassVar[int]
    MONTANT_FIXE_ENTREPRISE_PRORATISE_FIELD_NUMBER: _ClassVar[int]
    MEILLEUR_MONTANT_ENTREPRISE_FIELD_NUMBER: _ClassVar[int]
    GRATIFICATION_RETENUE_FIELD_NUMBER: _ClassVar[int]
    ALERTES_FIELD_NUMBER: _ClassVar[int]
    smhc_mensuel: float
    jours_service: float
    prorata: float
    minimum_annuel_temps_plein: float
    minimum_conventionnel_proratise: float
    montant_par_taux_entreprise: float
    montant_fixe_entreprise_proratise: float
    meilleur_montant_entreprise: float
    gratification_retenue: float
    alertes: _containers.RepeatedScalarFieldContainer[str]
    def __init__(self, smhc_mensuel: _Optional[float] = ..., jours_service: _Optional[float] = ..., prorata: _Optional[float] = ..., minimum_annuel_temps_plein: _Optional[float] = ..., minimum_conventionnel_proratise: _Optional[float] = ..., montant_par_taux_entreprise: _Optional[float] = ..., montant_fixe_entreprise_proratise: _Optional[float] = ..., meilleur_montant_entreprise: _Optional[float] = ..., gratification_retenue: _Optional[float] = ..., alertes: _Optional[_Iterable[str]] = ...) -> None: ...
