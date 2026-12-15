from pydantic import BaseModel, Field
from typing import Optional, List
from datetime import date, datetime


# ─────────────────────────────────────────
#  SCHÉMAS LIGNE BULLETIN PAIE
# ─────────────────────────────────────────

class LigneBulletinPaieBase(BaseModel):
    code: str
    libelle: Optional[str] = None
    salaire_base: Optional[float] = 0.0
    base_s: Optional[float] = 0.0
    base_p: Optional[float] = 0.0
    taux_s: Optional[float] = 0.0
    taux_p: Optional[float] = 0.0
    montant_pr: Optional[float] = 0.0
    montant_cs: Optional[float] = 0.0
    montant_cp: Optional[float] = 0.0


class LigneBulletinPaieOut(LigneBulletinPaieBase):
    id: int
    bulletin_id: int

    class Config:
        from_attributes = True


# ─────────────────────────────────────────
#  SCHÉMAS VARIABLE BULLETIN
# ─────────────────────────────────────────

class VariableBulletinBase(BaseModel):
    code: str
    libelle: Optional[str] = None
    valeur: Optional[float] = 0.0


class VariableBulletinOut(VariableBulletinBase):
    id: int
    bulletin_id: int

    class Config:
        from_attributes = True


# ─────────────────────────────────────────
#  SCHÉMAS BULLETIN PAIE
# ─────────────────────────────────────────

class BulletinPaieBase(BaseModel):
    mois: int
    annee: int
    statut: Optional[str] = "brouillon"
    date_paiement: Optional[datetime] = None
    salaire_brut: Optional[float] = 0.0
    cotisations_salariales: Optional[float] = 0.0
    cotisations_patronales: Optional[float] = 0.0
    net_a_payer: Optional[float] = 0.0
    net_imposable: Optional[float] = 0.0
    commentaire: Optional[str] = None
    inclure_document_de_sortie: Optional[bool] = False


class BulletinPaieCreate(BaseModel):
    contrat_id: int
    mois: int
    annee: int
    commentaire: Optional[str] = None
    #: Acompte saisi à la main. Absent : celui du bulletin existant est gardé ; 0 l'efface.
    acompte: Optional[float] = None


class BulletinCumulRow(BaseModel):
    heures_jours: Optional[float] = 0.0
    heures_supp: Optional[float] = 0.0
    jours_absences: Optional[float] = 0.0
    salaire_brut: Optional[float] = 0.0
    brut_imposable: Optional[float] = 0.0
    brut_cnps: Optional[float] = 0.0
    brut_conges: Optional[float] = 0.0
    ibs: Optional[float] = 0.0
    ricf: Optional[float] = 0.0
    cmu: Optional[float] = 0.0
    cot_retraite: Optional[float] = 0.0
    conges_acquis: Optional[float] = 0.0
    conges_pris: Optional[float] = 0.0
    conges_solde: Optional[float] = 0.0

class BulletinCongesAnnee(BaseModel):
    """Congés d'une période : report des années passées ou année en cours."""
    libelle: str
    droits: float
    pris: float
    solde: float

class BulletinCumuls(BaseModel):
    mensuel: BulletinCumulRow
    annuel: BulletinCumulRow
    #: Base retenue pour l'acquisition des congés. Exposée pour que l'écran
    #: puisse expliquer un montant, notamment lorsque la période du bulletin
    #: précède le début du contrat et que le droit acquis est donc nul.
    mois_anciennete: Optional[int] = None
    debut_anciennete: Optional[str] = None
    periode_avant_contrat: bool = False
    #: Report de l'année passée (s'il existe), puis année en cours.
    conges_par_annee: List[BulletinCongesAnnee] = []

class BulletinPaieOut(BulletinPaieBase):
    id: int
    contrat_id: int
    dossier_id: int
    created_at: datetime
    updated_at: datetime
    lignes: List[LigneBulletinPaieOut] = []
    variables_bulletin: List[VariableBulletinOut] = []
    #: Acompte saisi à la main, à renvoyer tel quel pour un recalcul. La ligne
    #: ACOMPTE, elle, comprend aussi les demandes d'acompte validées.
    acompte_saisi: float = 0.0
    cumuls: Optional[BulletinCumuls] = None
    #: « Payé le » : jour de virement du dossier appliqué au mois du bulletin.
    date_versement: Optional[date] = None

    class Config:
        from_attributes = True


class LotPdfRequest(BaseModel):
    """Demande d'édition PDF groupée."""
    bulletin_ids: List[int] = Field(..., min_length=1, max_length=200)
    #: Choix d'affichage de l'écran d'impression ; absent = affichage par défaut.
    affichage: Optional["AffichageBulletinIn"] = None


class AffichageBulletinIn(BaseModel):
    """Informations de l'employeur et zone de signatures à imprimer."""
    #: Clés parmi `bulletin_saari.CLES_INFOS_EMPLOYEUR` ; les autres sont ignorées.
    infos_employeur: Optional[List[str]] = Field(default=None, max_length=20)
    signatures: bool = True


class ErreurCalculLot(BaseModel):
    """Échec de calcul d'un salarié lors d'un traitement en lot."""
    contrat_id: Optional[int] = None
    salarie_id: Optional[int] = None
    matricule: Optional[str] = None
    nom_complet: Optional[str] = None
    message: str


class LotCalculOut(BaseModel):
    """Résultat d'un calcul de paie en lot.

    Les erreurs sont remontées explicitement : auparavant elles étaient
    journalisées côté serveur et le client recevait une liste incomplète sans
    aucun signe d'échec.
    """
    periode: str
    bulletins: List[BulletinPaieOut] = []
    erreurs: List[ErreurCalculLot] = []
    total_contrats: int = 0
    total_calcules: int = 0
    total_erreurs: int = 0


# ─────────────────────────────────────────
#  SCHÉMAS SOLDE TOUT COMPTE
# ─────────────────────────────────────────

class SoldeToutCompteBase(BaseModel):
    indemnite_licenciement: Optional[float] = 0.0
    indemnite_conges_payes: Optional[float] = 0.0
    indemnite_preavis: Optional[float] = 0.0
    indemnite_autre: Optional[float] = 0.0
    # Composantes issues des calculateurs réglementaires ivoiriens
    indemnite_fin_cdd: Optional[float] = 0.0
    indemnite_deces: Optional[float] = 0.0
    frais_funeraires: Optional[float] = 0.0
    gratification: Optional[float] = 0.0
    total: Optional[float] = 0.0
    statut: Optional[str] = "genere"
    commentaire: Optional[str] = None


class SoldeToutCompteCreate(SoldeToutCompteBase):
    contrat_id: int


class SoldeToutCompteOut(SoldeToutCompteBase):
    id: int
    contrat_id: int
    date_generation: datetime
    created_at: datetime
    updated_at: datetime
    #: Détail JSON brut, conservé pour audit et réimpression.
    detail_calcul: Optional[str] = None
    #: Détail désérialisé, directement exploitable par le frontend.
    details: Optional[dict] = None

    class Config:
        from_attributes = True


# ─────────────────────────────────────────
#  SCHÉMAS DSN
# ─────────────────────────────────────────

class DSNBase(BaseModel):
    mois: int
    annee: int
    statut: Optional[str] = "en_attente"
    contenu_txt: Optional[str] = None
    date_envoi: Optional[datetime] = None
    reference_envoi: Optional[str] = None


class DSNCreate(BaseModel):
    etablissement_id: int
    mois: int
    annee: int


class DSNOut(DSNBase):
    id: int
    dossier_id: int
    etablissement_id: int
    created_at: datetime
    updated_at: datetime

    class Config:
        from_attributes = True


# ─────────────────────────────────────────
#  SCHÉMAS SIMULATION
# ─────────────────────────────────────────

class SimulationAbsenceInput(BaseModel):
    code: str
    nbr_heures: Optional[float] = 0.0
    nbr_jours: Optional[float] = 0.0

class SimulationHeureSupInput(BaseModel):
    code: str
    nombre: float

class SimulationPrimeInput(BaseModel):
    code: str
    libelle: Optional[str] = None
    montant: float
    base: Optional[float] = None
    taux: Optional[float] = None
    frais_justifies: bool = False
    nombre: Optional[float] = None

class SimulationInput(BaseModel):
    salaire_mensuel: Optional[float] = 0.0
    salaire_horaire: Optional[float] = 0.0
    type_salaire: str = "Mensuel"  # "Mensuel" ou "Horaire"
    horaire_mensuel_standard: Optional[float] = 173.33
    taux_at: Optional[float] = 3.0
    unite_temps: Optional[str] = "Heures"
    sursalaire: Optional[float] = 0.0
    expatrie: Optional[bool] = False
    indemnite_transport: Optional[float] = 0.0
    #: Ville de travail : fixe le plafond d'exonération du transport (vide = Abidjan).
    ville: Optional[str] = None
    dotation_telephonique: Optional[float] = 0.0
    acompte: Optional[float] = 0.0
    absences: List[SimulationAbsenceInput] = []
    heures_sup: List[SimulationHeureSupInput] = []
    primes: List[SimulationPrimeInput] = []
    mode_calcul: Optional[str] = "base"  # "base", "brut" ou "net"
    # Situation fiscale utilisée pour la réduction d'impôt pour charges de
    # famille (RICF). Absente → 1 part, donc aucune réduction.
    situation_matrimoniale: Optional[str] = None
    enfants_charge: Optional[int] = 0

class LigneSimulationOut(BaseModel):
    code: str
    libelle: Optional[str] = None
    salaire_base: Optional[float] = 0.0
    base_s: Optional[float] = 0.0
    base_p: Optional[float] = 0.0
    taux_s: Optional[float] = 0.0
    taux_p: Optional[float] = 0.0
    montant_pr: Optional[float] = 0.0
    montant_cs: Optional[float] = 0.0
    montant_cp: Optional[float] = 0.0

class SimulationOut(BaseModel):
    salaire_brut: float
    cotisations_salariales: float
    cotisations_patronales: float
    net_a_payer: float
    net_imposable: float
    lignes: List[LigneSimulationOut]
    cumuls: Optional[BulletinCumuls] = None
