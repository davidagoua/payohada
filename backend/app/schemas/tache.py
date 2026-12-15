from datetime import datetime
from typing import Any, Literal, Optional

from pydantic import BaseModel, ConfigDict


class TacheOut(BaseModel):
    """État d'une tâche de fond, suivi par le navigateur."""
    model_config = ConfigDict(from_attributes=True)

    id: str
    type: str
    libelle: str
    statut: Literal["en_attente", "en_cours", "terminee", "echouee"]
    dossier_id: Optional[int] = None
    progression: int = 0
    total: int = 0
    message: Optional[str] = None
    resultat: Optional[dict[str, Any]] = None
    erreur: Optional[str] = None
    fichier_nom: Optional[str] = None
    created_at: Optional[datetime] = None
    debut_le: Optional[datetime] = None
    fin_le: Optional[datetime] = None
