from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy.orm import Session
from typing import List, Optional
import logging

from app.moteur import MoteurIndisponible
from app.database import get_db
from app.models.models import BulletinPaie, Contrat, Dossier, Utilisateur, Salarie, PretSalarie, Etablissement, PeriodePaie
from app.schemas.bulletin import (
    LotPdfRequest, CalculSelectionIn, EnvoiLotIn,
    BulletinPaieOut, BulletinPaieCreate, SimulationInput, SimulationOut,
)
from app.schemas.tache import TacheOut
from app.services.audit import journaliser
from app.services.security import get_current_user
from app.services.permissions import (
    ROLE_CABINET, get_dossier_or_403, peut_gerer_dossier, require_staff,
)
from app.routers.contrats import check_contrat_ownership
from app.services.bulletin_cumuls import compute_bulletin_cumuls
from app.services.bulletin_saari import generer_pdf_saari, nom_fichier_bulletin
from app.services.envoi_bulletins import EMPLOYE, GESTIONNAIRE, EnvoiImpossible, envoyer_bulletin
from app.services.payroll import calculate_payslip
from app.services.simulation_paie import simuler_bulletin
from app import taches

logger = logging.getLogger(__name__)

router = APIRouter(tags=["Bulletins de Paie"])


def check_bulletin_ownership(bulletin_id: int, user_id: int, db: Session) -> BulletinPaie:
    user = db.query(Utilisateur).filter(Utilisateur.id == user_id).first()
    if not user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Utilisateur introuvable."
        )

    bulletin = db.query(BulletinPaie).filter(BulletinPaie.id == bulletin_id).first()
    if not bulletin:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Bulletin de paie introuvable."
        )

    if user.salarie_id or user.role == "salarie":
        if bulletin.contrat.salarie_id == user.salarie_id:
            return bulletin
    elif peut_gerer_dossier(db, user, bulletin.dossier):
        return bulletin

    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail="Accès non autorisé à ce bulletin de paie."
    )


@router.get("/dossiers/{dossier_id}/bulletins", response_model=List[BulletinPaieOut])
def get_dossier_bulletins(
    dossier_id: int,
    mois: Optional[int] = None,
    annee: Optional[int] = None,
    contrat_id: Optional[int] = None,
    db: Session = Depends(get_db),
    current_user: Utilisateur = Depends(get_current_user)
):
    """Liste les bulletins de paie d'un dossier avec filtre de période ou de contrat."""
    if current_user.salarie_id:
        query = db.query(BulletinPaie).join(Contrat).filter(
            BulletinPaie.dossier_id == dossier_id,
            Contrat.salarie_id == current_user.salarie_id
        )
    elif current_user.role == "client":
        if current_user.dossier_id != dossier_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Accès refusé à ce dossier."
            )
        query = db.query(BulletinPaie).filter(BulletinPaie.dossier_id == dossier_id)
    else:
        dossier = db.query(Dossier).filter(Dossier.id == dossier_id).first()
        if not dossier or not peut_gerer_dossier(db, current_user, dossier):
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Dossier introuvable ou accès refusé."
            )
        query = db.query(BulletinPaie).filter(BulletinPaie.dossier_id == dossier_id)
        
    if mois:
        query = query.filter(BulletinPaie.mois == mois)
    if annee:
        query = query.filter(BulletinPaie.annee == annee)
    if contrat_id:
        if current_user.salarie_id:
            contract = db.query(Contrat).filter(Contrat.id == contrat_id, Contrat.salarie_id == current_user.salarie_id).first()
            if not contract:
                raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Accès refusé.")
        query = query.filter(BulletinPaie.contrat_id == contrat_id)
        
    bulletins = query.all()
    
    # Injecter les cumuls dynamiquement pour chaque bulletin
    result = []
    for b in bulletins:
        bout = BulletinPaieOut.model_validate(b)
        bout.cumuls = compute_bulletin_cumuls(db, b)
        result.append(bout)
        
    return result


@router.post(
    "/dossiers/{dossier_id}/bulletins/calculer-lot",
    response_model=TacheOut, status_code=status.HTTP_202_ACCEPTED,
)
def calculate_dossier_bulletins_lot(
    dossier_id: int,
    mois: int = Query(..., ge=1, le=12),
    annee: int = Query(..., ge=2000, le=2100),
    db: Session = Depends(get_db),
    current_user: Utilisateur = Depends(get_current_user)
):
    """
    Lance le calcul de tous les bulletins d'un dossier pour la période
    (tâche de fond) ; la période passe à « calculée » si tout réussit.

    Réservé au cabinet propriétaire du dossier (ou à un administrateur) : le
    calcul de la paie n'est pas une opération client. Le résultat de la tâche
    détaille les échecs par salarié.
    """
    dossier = get_dossier_or_403(dossier_id, current_user, db)
    require_staff(current_user)
    # Co-administrateur du cabinet : même droit que le propriétaire.
    co_admin = (
        current_user.role == ROLE_CABINET
        and current_user.cabinet_owner_id is not None
        and dossier.utilisateur_id == current_user.cabinet_owner_id
    )
    if dossier.utilisateur_id != current_user.id and not co_admin:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Seul le cabinet propriétaire peut calculer la paie de ce dossier.",
        )

    contrat_ids = [cid for (cid,) in (
        db.query(Contrat.id)
        .join(Etablissement, Contrat.etablissement_id == Etablissement.id)
        .filter(Etablissement.dossier_id == dossier_id)
        .order_by(Contrat.id)
    )]
    return taches.soumettre(
        db, type_tache="calcul_paie", libelle=f"Calcul de la paie {mois:02d}/{annee} — {dossier.nom_dossier}",
        utilisateur_id=current_user.id, dossier_id=dossier.id, total=len(contrat_ids),
        parametres={"contrat_ids": contrat_ids, "mois": mois, "annee": annee, "periode_dossier_id": dossier.id},
    )


@router.post("/bulletins/calculer-selection", response_model=TacheOut, status_code=status.HTTP_202_ACCEPTED)
def calculer_selection(
    demande: CalculSelectionIn,
    db: Session = Depends(get_db),
    current_user: Utilisateur = Depends(get_current_user),
):
    """Lance le calcul des bulletins d'une sélection de contrats (tâche de fond).

    Mêmes droits que le calcul d'un bulletin, vérifiés pour chaque contrat :
    la demande entière est refusée si l'un d'eux est hors de portée.
    """
    require_staff(current_user)
    contrat_ids = list(dict.fromkeys(demande.contrat_ids))
    dossiers = {check_contrat_ownership(cid, current_user.id, db).dossier_id for cid in contrat_ids}
    return taches.soumettre(
        db, type_tache="calcul_paie",
        libelle=f"Calcul de {len(contrat_ids)} bulletin(s) {demande.mois:02d}/{demande.annee}",
        utilisateur_id=current_user.id, dossier_id=next(iter(dossiers)) if len(dossiers) == 1 else None,
        total=len(contrat_ids),
        parametres={
            "contrat_ids": contrat_ids, "mois": demande.mois, "annee": demande.annee,
            "commentaire": demande.commentaire,
        },
    )


@router.get("/salaries/me/bulletins", response_model=List[BulletinPaieOut])
def get_my_bulletins(
    db: Session = Depends(get_db),
    current_user: Utilisateur = Depends(get_current_user)
):
    """Liste les bulletins de paie du salarié actuellement connecté."""
    if not current_user.salarie_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="L'utilisateur connecté n'est pas un salarié."
        )
        
    bulletins = db.query(BulletinPaie).join(Contrat).filter(
        Contrat.salarie_id == current_user.salarie_id
    ).all()
    
    result = []
    for b in bulletins:
        bout = BulletinPaieOut.model_validate(b)
        bout.cumuls = compute_bulletin_cumuls(db, b)
        result.append(bout)
        
    return result


@router.post("/bulletins/calculer", response_model=BulletinPaieOut)
def calculate_bulletin_paie(
    bulletin_in: BulletinPaieCreate,
    db: Session = Depends(get_db),
    current_user: Utilisateur = Depends(get_current_user)
):
    """Calcule ou recalcul le bulletin de paie pour un contrat et une période donnée."""
    require_staff(current_user)
    check_contrat_ownership(bulletin_in.contrat_id, current_user.id, db)

    try:
        bulletin = calculate_payslip(
            db=db,
            contrat_id=bulletin_in.contrat_id,
            mois=bulletin_in.mois,
            annee=bulletin_in.annee,
            acompte=bulletin_in.acompte or 0.0
        )
        if bulletin_in.commentaire:
            bulletin.commentaire = bulletin_in.commentaire
            db.commit()
            db.refresh(bulletin)
            
        bout = BulletinPaieOut.model_validate(bulletin)
        bout.cumuls = compute_bulletin_cumuls(db, bulletin)
        return bout
    except MoteurIndisponible:
        raise  # 503 (gestionnaire global), pas une erreur de saisie
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Erreur de calcul de paie: {str(e)}"
        )


@router.get("/bulletins/{bulletin_id}", response_model=BulletinPaieOut)
def get_bulletin(
    bulletin_id: int,
    db: Session = Depends(get_db),
    current_user: Utilisateur = Depends(get_current_user)
):
    """Récupère les détails d'un bulletin de paie (avec ses lignes de calcul)."""
    bulletin = check_bulletin_ownership(bulletin_id, current_user.id, db)
    bout = BulletinPaieOut.model_validate(bulletin)
    bout.cumuls = compute_bulletin_cumuls(db, bulletin)
    return bout


def _journaliser_statut(db: Session, action: str, bulletin: BulletinPaie, acteur: Utilisateur, statut_avant: str) -> None:
    identite = {
        "salarie_id": bulletin.contrat.salarie_id if bulletin.contrat else None,
        "contrat_id": bulletin.contrat_id,
        "mois": bulletin.mois, "annee": bulletin.annee,
    }
    journaliser(
        db, action, objet_type="bulletin", objet_id=bulletin.id, acteur=acteur,
        dossier_id=bulletin.dossier_id,
        avant={"statut": statut_avant}, apres={**identite, "statut": bulletin.statut},
        seulement_les_changements=False,
    )


@router.put("/bulletins/{bulletin_id}/valider", response_model=BulletinPaieOut)
def validate_bulletin(
    bulletin_id: int,
    db: Session = Depends(get_db),
    current_user: Utilisateur = Depends(get_current_user)
):
    """Valide définitivement un bulletin de paie (cabinet / administrateur)."""
    require_staff(current_user)
    bulletin = check_bulletin_ownership(bulletin_id, current_user.id, db)
    if bulletin.statut != "valide":
        for line in bulletin.lignes:
            if line.pret_id:
                loan = db.query(PretSalarie).filter(PretSalarie.id == line.pret_id).first()
                if loan:
                    loan.reste_a_rembourser = round(max(0.0, loan.reste_a_rembourser - line.montant_cs), 2)
        statut_avant = bulletin.statut
        bulletin.statut = "valide"
        _journaliser_statut(db, "bulletin.valider", bulletin, current_user, statut_avant)
        db.commit()
        db.refresh(bulletin)
    
    bout = BulletinPaieOut.model_validate(bulletin)
    bout.cumuls = compute_bulletin_cumuls(db, bulletin)
    return bout


@router.put("/bulletins/{bulletin_id}/invalider", response_model=BulletinPaieOut)
def invalidate_bulletin(
    bulletin_id: int,
    db: Session = Depends(get_db),
    current_user: Utilisateur = Depends(get_current_user)
):
    """Invalide (dé-valide) un bulletin de paie s'il s'agit du plus récent validé.

    Opération réservée au cabinet : elle rouvre la période et restaure les
    remboursements de prêts appliqués lors de la validation.
    """
    require_staff(current_user)
    bulletin = check_bulletin_ownership(bulletin_id, current_user.id, db)
    if bulletin.statut != "valide":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Le bulletin n'est pas validé."
        )

    # Vérifier s'il y a un bulletin validé plus récent pour le même contrat
    later_validated = db.query(BulletinPaie).filter(
        BulletinPaie.contrat_id == bulletin.contrat_id,
        BulletinPaie.statut == "valide",
        (
            (BulletinPaie.annee > bulletin.annee) |
            ((BulletinPaie.annee == bulletin.annee) & (BulletinPaie.mois > bulletin.mois))
        )
    ).first()

    if later_validated:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Impossible d'invalider ce bulletin : un bulletin plus récent a déjà été validé pour ce salarié."
        )

    for line in bulletin.lignes:
        if line.pret_id:
            loan = db.query(PretSalarie).filter(PretSalarie.id == line.pret_id).first()
            if loan:
                loan.reste_a_rembourser = round(loan.reste_a_rembourser + line.montant_cs, 2)

    bulletin.statut = "brouillon"
    _journaliser_statut(db, "bulletin.invalider", bulletin, current_user, "valide")
    db.commit()
    db.refresh(bulletin)

    bout = BulletinPaieOut.model_validate(bulletin)
    bout.cumuls = compute_bulletin_cumuls(db, bulletin)
    return bout


@router.delete("/bulletins/{bulletin_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_bulletin(
    bulletin_id: int,
    db: Session = Depends(get_db),
    current_user: Utilisateur = Depends(get_current_user)
):
    """Supprime un bulletin de paie (si encore à l'état brouillon ou calculé)."""
    require_staff(current_user)
    bulletin = check_bulletin_ownership(bulletin_id, current_user.id, db)
    if bulletin.statut == "valide":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Impossible de supprimer un bulletin de paie validé."
        )

    db.delete(bulletin)
    db.commit()
    return None


@router.get("/bulletins/{bulletin_id}/pdf")
def telecharger_bulletin_pdf(
    bulletin_id: int,
    db: Session = Depends(get_db),
    current_user: Utilisateur = Depends(get_current_user),
):
    """Télécharge le bulletin de paie au format Sage Saari (PDF)."""
    bulletin = check_bulletin_ownership(bulletin_id, current_user.id, db)
    contrat = bulletin.contrat
    if not contrat:
        raise HTTPException(status_code=404, detail="Contrat associé introuvable.")
    salarie = contrat.salarie
    if not salarie:
        raise HTTPException(status_code=404, detail="Salarié associé introuvable.")

    cumuls = compute_bulletin_cumuls(db, bulletin)
    try:
        pdf = generer_pdf_saari(
            bulletin,
            contrat=contrat,
            salarie=salarie,
            etablissement=getattr(contrat, "etablissement", None),
            dossier=getattr(bulletin, "dossier", None),
            cumuls=cumuls,
        )
    except Exception:
        logger.exception("Génération du PDF impossible pour le bulletin %s", bulletin_id)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="La génération du bulletin au format PDF a échoué.",
        )

    nom = nom_fichier_bulletin(salarie, bulletin)
    return Response(
        content=pdf,
        media_type="application/pdf",
        headers={"Content-Disposition": f'inline; filename="{nom}"'},
    )


def _bulletins_autorises(bulletin_ids: list[int], current_user: Utilisateur, db: Session) -> list[BulletinPaie]:
    """Chaque bulletin est vérifié : le lot entier est refusé (403/404) si
    l'un d'eux est hors de portée, plutôt que de produire un résultat partiel."""
    return [check_bulletin_ownership(bid, current_user.id, db) for bid in dict.fromkeys(bulletin_ids)]


@router.post("/bulletins/pdf-lot", response_model=TacheOut, status_code=status.HTTP_202_ACCEPTED)
def telecharger_bulletins_pdf_lot(
    demande: LotPdfRequest,
    db: Session = Depends(get_db),
    current_user: Utilisateur = Depends(get_current_user),
):
    """Lance l'édition de plusieurs bulletins dans un seul PDF (tâche de fond).

    Un bulletin par page, au format Sage Saari. Le PDF se télécharge ensuite
    sur `GET /taches/{id}/fichier`.
    """
    bulletins = _bulletins_autorises(demande.bulletin_ids, current_user, db)
    for bulletin in bulletins:
        if not bulletin.contrat or not bulletin.contrat.salarie:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Le bulletin {bulletin.id} n'a pas de contrat ou de salarié associé.",
            )
    dossiers = {b.dossier_id for b in bulletins}
    return taches.soumettre(
        db, type_tache="pdf_bulletins", libelle=f"PDF de {len(bulletins)} bulletin(s)",
        utilisateur_id=current_user.id, dossier_id=next(iter(dossiers)) if len(dossiers) == 1 else None,
        total=len(bulletins),
        parametres={
            "bulletin_ids": [b.id for b in bulletins],
            "affichage": demande.affichage.model_dump() if demande.affichage else None,
        },
    )


@router.post("/bulletins/envoyer-lot", response_model=TacheOut, status_code=status.HTTP_202_ACCEPTED)
def envoyer_bulletins_lot(
    demande: EnvoiLotIn,
    db: Session = Depends(get_db),
    current_user: Utilisateur = Depends(get_current_user),
):
    """Lance l'envoi de bulletins par e-mail, aux salariés ou au gestionnaire
    du dossier (tâche de fond, cabinet uniquement)."""
    require_staff(current_user)
    bulletins = _bulletins_autorises(demande.bulletin_ids, current_user, db)
    dossiers = {b.dossier_id for b in bulletins}
    cible = "aux salariés" if demande.destinataire == EMPLOYE else "au gestionnaire"
    return taches.soumettre(
        db, type_tache="envoi_bulletins", libelle=f"Envoi de {len(bulletins)} bulletin(s) {cible}",
        utilisateur_id=current_user.id, dossier_id=next(iter(dossiers)) if len(dossiers) == 1 else None,
        total=len(bulletins),
        parametres={"bulletin_ids": [b.id for b in bulletins], "destinataire": demande.destinataire},
    )


@router.post("/bulletins/simuler", response_model=SimulationOut)
def simulate_bulletin_paie(
    sim_in: SimulationInput,
    db: Session = Depends(get_db)
):
    """Simule en mémoire un bulletin de paie pour la zone UEMOA sans persister de données."""
    try:
        return simuler_bulletin(sim_in, db)
    except MoteurIndisponible:
        raise  # 503 (gestionnaire global), pas une erreur de saisie
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Erreur de simulation de paie: {str(e)}"
        )


def _envoyer(bulletin_id: int, destinataire: str, db: Session, current_user: Utilisateur) -> dict:
    require_staff(current_user)
    bulletin = check_bulletin_ownership(bulletin_id, current_user.id, db)
    try:
        envoi = envoyer_bulletin(db, bulletin, destinataire, current_user)
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    except EnvoiImpossible as exc:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(exc))
    return {"status": "success", **envoi}


@router.post("/bulletins/{bulletin_id}/envoyer-employe")
def send_bulletin_to_employee(
    bulletin_id: int,
    db: Session = Depends(get_db),
    current_user: Utilisateur = Depends(get_current_user),
):
    """Envoie le bulletin de paie par email à l'employé (cabinet uniquement)."""
    return _envoyer(bulletin_id, EMPLOYE, db, current_user)


@router.post("/bulletins/{bulletin_id}/envoyer-gestionnaire")
def send_bulletin_to_manager(
    bulletin_id: int,
    db: Session = Depends(get_db),
    current_user: Utilisateur = Depends(get_current_user)
):
    """Envoie le bulletin de paie par email au gestionnaire du dossier (cabinet uniquement)."""
    return _envoyer(bulletin_id, GESTIONNAIRE, db, current_user)
