from pydantic import BaseModel, Field
from typing import Literal, Optional
from datetime import datetime

RegimeIts = Literal["IMPOSABLE", "FORFAIT_10", "FRAIS_REELS", "TRANSPORT"]
RegimeCnps = Literal["SOUMIS", "FRANCHISE", "FRAIS_REELS", "TRANSPORT"]


class PlanPaieBase(BaseModel):
    type: str  # B, I, NS, C, A
    code: str
    libelle: str
    mode_calcul: str = "Sémi-auto"
    sens: str = "Gain"
    masque_si_nul: bool = False
    imprimable: bool = True
    compte_debit: Optional[str] = None
    compte_credit: Optional[str] = None
    regime_its: Optional[RegimeIts] = None
    regime_cnps: Optional[RegimeCnps] = None
    franchise_cnps_heures: Optional[float] = Field(default=None, ge=0)
    franchise_cnps_par_unite: Optional[bool] = False
    pays: str = "CI"
    est_actif: bool = True

class PlanPaieCreate(PlanPaieBase):
    pass

class PlanPaieUpdate(BaseModel):
    type: Optional[str] = None
    code: Optional[str] = None
    libelle: Optional[str] = None
    mode_calcul: Optional[str] = None
    sens: Optional[str] = None
    masque_si_nul: Optional[bool] = None
    imprimable: Optional[bool] = None
    compte_debit: Optional[str] = None
    compte_credit: Optional[str] = None
    regime_its: Optional[RegimeIts] = None
    regime_cnps: Optional[RegimeCnps] = None
    franchise_cnps_heures: Optional[float] = Field(default=None, ge=0)
    franchise_cnps_par_unite: Optional[bool] = None
    pays: Optional[str] = None
    est_actif: Optional[bool] = None

class PlanPaieOut(PlanPaieBase):
    id: int
    date_creation: datetime
    date_modification: datetime

    class Config:
        from_attributes = True
