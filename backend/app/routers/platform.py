"""Administration de la plateforme : gestion du SaaS.

Espace réservé aux comptes `is_admin`. Un cabinet est représenté par son
propriétaire (`role = cabinet`, `cabinet_owner_id IS NULL`) ; les autres
administrateurs pointent vers lui. Suspendre un cabinet bloque la connexion et
les appels API de tous ses membres, sans supprimer leurs données.

L'administrateur ne voit des cabinets que des indicateurs agrégés (nombre de
sociétés, de salariés, de bulletins) : jamais leurs dossiers ni leurs données
de paie.
"""
from __future__ import annotations

import uuid
from datetime import date, datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import case, func
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.models import BulletinPaie, Dossier, Etablissement, Salarie, Utilisateur
from app.schemas.platform import (
    AdminPlateformeCreationOut,
    AdminPlateformeOut,
    AdminPlateformeStatutUpdate,
    CabinetAdminCreate,
    CabinetAdminCreationOut,
    CabinetAdminOut,
    CabinetCreate,
    CabinetCreationOut,
    CabinetOut,
    CabinetSousDomaineUpdate,
    CabinetStatutUpdate,
    ActiviteMensuelle,
    IndicateursCabinets,
    TableauDeBordPlateforme,
    UsageCabinet,
)
from app.services.audit import journaliser
from app.services.email import send_email
from app.services.espaces import (
    erreur_sous_domaine, generer_sous_domaine, normaliser_sous_domaine, sous_domaine_libre, url_espace,
)
from app.services.email_templates import email_acces_cree, lien_connexion
from app.services.security import (
    generate_password,
    get_current_user,
    get_password_hash,
    validate_password_strength,
)
from app.services.permissions import (
    TYPE_CABINET,
    TYPE_CABINET_ENTREPRISE,
    creer_societe_entreprise,
    require_admin,
)

router = APIRouter(prefix="/platform", tags=["Administration plateforme"])

ROLE_CABINET = "cabinet"


# ─────────────────────────────────────────
#  Helpers
# ─────────────────────────────────────────

def _proprietaire_ou_404(db: Session, cabinet_id: int) -> Utilisateur:
    proprietaire = (
        db.query(Utilisateur)
        .filter(
            Utilisateur.id == cabinet_id,
            Utilisateur.role == ROLE_CABINET,
            Utilisateur.cabinet_owner_id.is_(None),
            Utilisateur.is_admin.is_(False),
        )
        .first()
    )
    if not proprietaire:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Cabinet introuvable.",
        )
    return proprietaire


def _email_deja_pris(db: Session, email: str) -> bool:
    return (
        db.query(Utilisateur)
        .filter(func.lower(Utilisateur.email) == email.lower())
        .first()
        is not None
    )


def _administrateurs(db: Session, proprietaire: Utilisateur) -> list[Utilisateur]:
    membres = (
        db.query(Utilisateur)
        .filter(
            Utilisateur.cabinet_owner_id == proprietaire.id,
            Utilisateur.role == ROLE_CABINET,
        )
        .order_by(Utilisateur.created_at, Utilisateur.id)
        .all()
    )
    return [proprietaire, *membres]


def _presenter_admin(utilisateur: Utilisateur, proprietaire_id: int) -> CabinetAdminOut:
    return CabinetAdminOut(
        id=utilisateur.id,
        email=utilisateur.email,
        prenom=utilisateur.prenom or "",
        nom=utilisateur.nom or "",
        role=utilisateur.role,
        is_active=utilisateur.is_active,
        must_change_password=bool(utilisateur.must_change_password),
        est_proprietaire=utilisateur.id == proprietaire_id,
    )


def _presenter_cabinet(db: Session, proprietaire: Utilisateur) -> CabinetOut:
    membres = (
        db.query(func.count(Utilisateur.id))
        .filter(
            Utilisateur.cabinet_owner_id == proprietaire.id,
        )
        .scalar()
        or 0
    )
    dossiers = (
        db.query(func.count(Dossier.id))
        .filter(Dossier.utilisateur_id == proprietaire.id)
        .scalar()
        or 0
    )
    return CabinetOut(
        id=proprietaire.id,
        cabinet_nom=proprietaire.cabinet_nom,
        email=proprietaire.email,
        prenom=proprietaire.prenom or "",
        nom=proprietaire.nom or "",
        telephone=proprietaire.cabinet_telephone,
        ville=proprietaire.cabinet_ville,
        type_cabinet=proprietaire.type_cabinet or TYPE_CABINET,
        sous_domaine=proprietaire.sous_domaine,
        url_espace=url_espace(proprietaire.sous_domaine) if proprietaire.sous_domaine else None,
        suspendu=bool(proprietaire.cabinet_suspendu),
        is_active=bool(proprietaire.is_active),
        membres=membres + 1,
        dossiers=dossiers,
        administrateurs=[
            _presenter_admin(admin, proprietaire.id)
            for admin in _administrateurs(db, proprietaire)
        ],
        created_at=proprietaire.created_at,
    )


def _creer_admin(
    db: Session,
    donnees: CabinetAdminCreate,
    *,
    cabinet_owner_id: int | None,
    cabinet_nom: str | None,
    cabinet_telephone: str | None,
    cabinet_ville: str | None,
    type_cabinet: str = TYPE_CABINET,
    sous_domaine: str | None = None,
    mot_de_passe_provisoire: bool = False,
    envoyer_email: bool = True,
) -> tuple[Utilisateur, str | None, bool, str | None]:
    """Crée un compte administrateur de cabinet (propriétaire ou membre).

    `mot_de_passe_provisoire` : le mot de passe fourni a été choisi par un
    tiers (la Console) et doit être changé à la première connexion.
    `envoyer_email=False` : pas d'e-mail d'accès (la Console remet elle-même
    le mot de passe initial).
    """
    email = donnees.email.strip().lower()
    if _email_deja_pris(db, email):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"L'adresse {email} est déjà utilisée par un compte.",
        )

    mot_de_passe_initial = None
    must_change = True
    if donnees.password:
        validate_password_strength(donnees.password, minimum=8)
        pwd = donnees.password
        must_change = mot_de_passe_provisoire
    else:
        pwd = generate_password()
        mot_de_passe_initial = pwd

    compte = Utilisateur(
        email=email,
        nom=donnees.nom.strip(),
        prenom=donnees.prenom.strip(),
        hashed_password=get_password_hash(pwd),
        supabase_uid=f"local-cabinet-{uuid.uuid4()}",
        is_active=True,
        is_admin=False,
        must_change_password=must_change,
        role=ROLE_CABINET,
        cabinet_owner_id=cabinet_owner_id,
        cabinet_nom=cabinet_nom,
        cabinet_telephone=cabinet_telephone,
        cabinet_ville=cabinet_ville,
        cabinet_suspendu=False,
    )
    # Le type et le sous-domaine ne sont portés que par le propriétaire ; les
    # membres en héritent.
    if cabinet_owner_id is None:
        compte.type_cabinet = type_cabinet
        compte.sous_domaine = sous_domaine
    db.add(compte)
    db.flush()

    entreprise = type_cabinet == TYPE_CABINET_ENTREPRISE
    if not envoyer_email:
        return compte, mot_de_passe_initial, False, None

    sujet, contenu = email_acces_cree(
        compte.prenom,
        compte.nom,
        compte.email,
        pwd,
        None,
        lien_connexion(sous_domaine),
        changement_requis=must_change,
        espace_libelle="Espace Entreprise" if entreprise else "Espace Cabinet",
        espace_usage=(
            "gérer la paie de votre entreprise"
            if entreprise
            else "administrer la paie des sociétés du cabinet"
        ),
    )
    envoye, motif = send_email(compte.email, sujet, contenu)
    return compte, mot_de_passe_initial, envoye, motif


# ─────────────────────────────────────────
#  Endpoints
# ─────────────────────────────────────────

@router.get("/cabinets", response_model=list[CabinetOut])
def lister_cabinets(
    db: Session = Depends(get_db),
    current_user: Utilisateur = Depends(get_current_user),
):
    """Liste tous les cabinets de la plateforme, avec leurs administrateurs."""
    require_admin(current_user)
    proprietaires = (
        db.query(Utilisateur)
        .filter(
            Utilisateur.role == ROLE_CABINET,
            Utilisateur.cabinet_owner_id.is_(None),
            Utilisateur.is_admin.is_(False),
        )
        .order_by(func.lower(Utilisateur.cabinet_nom), Utilisateur.id)
        .all()
    )
    return [_presenter_cabinet(db, proprietaire) for proprietaire in proprietaires]


@router.get("/cabinets/{cabinet_id}", response_model=CabinetOut)
def detail_cabinet(
    cabinet_id: int,
    db: Session = Depends(get_db),
    current_user: Utilisateur = Depends(get_current_user),
):
    require_admin(current_user)
    return _presenter_cabinet(db, _proprietaire_ou_404(db, cabinet_id))


@router.post("/cabinets", response_model=CabinetCreationOut, status_code=status.HTTP_201_CREATED)
def creer_cabinet(
    payload: CabinetCreate,
    db: Session = Depends(get_db),
    current_user: Utilisateur = Depends(get_current_user),
):
    """Crée un cabinet et son administrateur propriétaire.

    Le compte est actif immédiatement ; un mot de passe peut être fourni ou
    généré et envoyé par email (affiché une seule fois à l'administrateur).
    """
    require_admin(current_user)
    nom_cabinet = payload.cabinet_nom.strip()
    if not nom_cabinet:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Le nom du cabinet est obligatoire.")
    email = payload.administrateur.email.strip().lower()
    if _email_deja_pris(db, email):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Cette adresse email est déjà utilisée.")
    sous_domaine = _sous_domaine_valide(db, payload.sous_domaine) if payload.sous_domaine else generer_sous_domaine(db, nom_cabinet)

    proprietaire, mot_de_passe, envoye, motif = _creer_admin(
        db,
        payload.administrateur,
        cabinet_owner_id=None,
        cabinet_nom=nom_cabinet,
        cabinet_telephone=payload.cabinet_telephone,
        cabinet_ville=payload.cabinet_ville,
        type_cabinet=payload.type_cabinet,
        sous_domaine=sous_domaine,
    )
    # Le compte vient d'être créé : il devient sa propre racine.
    proprietaire.cabinet_owner_id = None
    # Une entreprise arrive directement sur sa société : on la crée avec le compte.
    if payload.type_cabinet == TYPE_CABINET_ENTREPRISE:
        creer_societe_entreprise(db, proprietaire)
    db.commit()
    db.refresh(proprietaire)

    cabinet = _presenter_cabinet(db, proprietaire)
    return CabinetCreationOut(
        **cabinet.model_dump(),
        mot_de_passe_initial=mot_de_passe,
        email_envoye=envoye,
        email_message=None if envoye else motif,
    )


@router.post(
    "/cabinets/{cabinet_id}/administrateurs",
    response_model=CabinetAdminCreationOut,
    status_code=status.HTTP_201_CREATED,
)
def ajouter_administrateur(
    cabinet_id: int,
    payload: CabinetAdminCreate,
    db: Session = Depends(get_db),
    current_user: Utilisateur = Depends(get_current_user),
):
    """Ajoute un administrateur (co-administrateur) à un cabinet existant."""
    require_admin(current_user)
    proprietaire = _proprietaire_ou_404(db, cabinet_id)
    compte, mot_de_passe, envoye, motif = _creer_admin(
        db,
        payload,
        cabinet_owner_id=proprietaire.id,
        cabinet_nom=proprietaire.cabinet_nom,
        cabinet_telephone=proprietaire.cabinet_telephone,
        cabinet_ville=proprietaire.cabinet_ville,
        type_cabinet=proprietaire.type_cabinet or TYPE_CABINET,
        sous_domaine=proprietaire.sous_domaine,
    )
    db.commit()
    db.refresh(compte)

    admin = _presenter_admin(compte, proprietaire.id)
    return CabinetAdminCreationOut(
        **admin.model_dump(),
        mot_de_passe_initial=mot_de_passe,
        email_envoye=envoye,
        email_message=None if envoye else motif,
    )


def _sous_domaine_valide(db: Session, valeur: str, sauf_id: int | None = None) -> str:
    sous_domaine = normaliser_sous_domaine(valeur)
    erreur = erreur_sous_domaine(sous_domaine)
    if erreur:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=erreur)
    if not sous_domaine_libre(db, sous_domaine, sauf_id):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Le sous-domaine « {sous_domaine} » est déjà utilisé par un autre cabinet.",
        )
    return sous_domaine


@router.put("/cabinets/{cabinet_id}/sous-domaine", response_model=CabinetOut)
def changer_sous_domaine(
    cabinet_id: int,
    payload: CabinetSousDomaineUpdate,
    db: Session = Depends(get_db),
    current_user: Utilisateur = Depends(get_current_user),
):
    """Change l'adresse de connexion d'un cabinet.

    Les sessions ouvertes sur l'ancienne adresse ne sont plus valables : les
    comptes du cabinet devront se reconnecter à la nouvelle.
    """
    require_admin(current_user)
    proprietaire = _proprietaire_ou_404(db, cabinet_id)
    proprietaire.sous_domaine = _sous_domaine_valide(db, payload.sous_domaine, sauf_id=proprietaire.id)
    db.commit()
    db.refresh(proprietaire)
    return _presenter_cabinet(db, proprietaire)


@router.put("/cabinets/{cabinet_id}/statut", response_model=CabinetOut)
def changer_statut_cabinet(
    cabinet_id: int,
    payload: CabinetStatutUpdate,
    db: Session = Depends(get_db),
    current_user: Utilisateur = Depends(get_current_user),
):
    """Suspend ou réactive un cabinet.

    La suspension bloque la connexion et les appels API de tous les membres ;
    elle ne modifie ni les comptes ni les données.
    """
    require_admin(current_user)
    proprietaire = _proprietaire_ou_404(db, cabinet_id)
    if bool(proprietaire.cabinet_suspendu) != payload.suspendu:
        journaliser(
            db, "cabinet.suspendre" if payload.suspendu else "cabinet.reactiver",
            objet_type="cabinet", objet_id=proprietaire.id, acteur=current_user,
            avant={"suspendu": bool(proprietaire.cabinet_suspendu)}, apres={"suspendu": payload.suspendu},
        )
    proprietaire.cabinet_suspendu = payload.suspendu
    # Aligne aussi les membres rattachés : la vérification d'accès peut ainsi
    # s'appuyer sur le drapeau du membre, y compris pour les comptes historiques.
    db.query(Utilisateur).filter(
        Utilisateur.cabinet_owner_id == proprietaire.id,
    ).update({Utilisateur.cabinet_suspendu: payload.suspendu}, synchronize_session=False)
    db.commit()
    db.refresh(proprietaire)
    return _presenter_cabinet(db, proprietaire)


# ─────────────────────────────────────────
#  Administrateurs de la plateforme
# ─────────────────────────────────────────

def _presenter_admin_plateforme(compte: Utilisateur, moi: Utilisateur) -> AdminPlateformeOut:
    return AdminPlateformeOut(
        id=compte.id,
        email=compte.email,
        prenom=compte.prenom or "",
        nom=compte.nom or "",
        is_active=bool(compte.is_active),
        must_change_password=bool(compte.must_change_password),
        est_moi=compte.id == moi.id,
        created_at=compte.created_at,
    )


@router.get("/administrateurs", response_model=list[AdminPlateformeOut])
def lister_admins_plateforme(
    db: Session = Depends(get_db),
    current_user: Utilisateur = Depends(get_current_user),
):
    """Comptes administrateurs de la plateforme."""
    require_admin(current_user)
    comptes = (
        db.query(Utilisateur)
        .filter(Utilisateur.is_admin.is_(True))
        .order_by(Utilisateur.created_at, Utilisateur.id)
        .all()
    )
    return [_presenter_admin_plateforme(compte, current_user) for compte in comptes]


@router.post("/administrateurs", response_model=AdminPlateformeCreationOut, status_code=status.HTTP_201_CREATED)
def creer_admin_plateforme(
    payload: CabinetAdminCreate,
    db: Session = Depends(get_db),
    current_user: Utilisateur = Depends(get_current_user),
):
    """Crée un administrateur de la plateforme, avec les mêmes droits que soi.

    Le compte n'est rattaché à aucun cabinet : il se connecte sur l'adresse
    principale. Un mot de passe peut être fourni ou généré et envoyé par email.
    """
    require_admin(current_user)
    email = payload.email.strip().lower()
    if _email_deja_pris(db, email):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"L'adresse {email} est déjà utilisée par un compte.")

    mot_de_passe_initial = None
    if payload.password:
        validate_password_strength(payload.password, minimum=8)
        pwd = payload.password
    else:
        pwd = mot_de_passe_initial = generate_password()

    compte = Utilisateur(
        email=email,
        nom=payload.nom.strip(),
        prenom=payload.prenom.strip(),
        hashed_password=get_password_hash(pwd),
        supabase_uid=f"local-admin-{uuid.uuid4()}",
        is_active=True,
        is_admin=True,
        must_change_password=mot_de_passe_initial is not None,
        role=ROLE_CABINET,
    )
    db.add(compte)
    db.commit()
    db.refresh(compte)

    sujet, contenu = email_acces_cree(
        compte.prenom,
        compte.nom,
        compte.email,
        pwd,
        "PayOHADA",
        lien_connexion(),
        changement_requis=mot_de_passe_initial is not None,
        espace_libelle="Administration",
        espace_usage="administrer la plateforme PayOHADA et ses cabinets",
    )
    envoye, motif = send_email(compte.email, sujet, contenu)
    return AdminPlateformeCreationOut(
        **_presenter_admin_plateforme(compte, current_user).model_dump(),
        mot_de_passe_initial=mot_de_passe_initial,
        email_envoye=envoye,
        email_message=None if envoye else motif,
    )


@router.put("/administrateurs/{admin_id}/statut", response_model=AdminPlateformeOut)
def changer_statut_admin_plateforme(
    admin_id: int,
    payload: AdminPlateformeStatutUpdate,
    db: Session = Depends(get_db),
    current_user: Utilisateur = Depends(get_current_user),
):
    """Désactive ou réactive un administrateur de la plateforme."""
    require_admin(current_user)
    compte = (
        db.query(Utilisateur)
        .filter(Utilisateur.id == admin_id, Utilisateur.is_admin.is_(True))
        .first()
    )
    if not compte:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Administrateur introuvable.")
    if not payload.actif:
        if compte.id == current_user.id:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Vous ne pouvez pas désactiver votre propre compte.")
        actifs = (
            db.query(func.count(Utilisateur.id))
            .filter(Utilisateur.is_admin.is_(True), Utilisateur.is_active.is_(True), Utilisateur.id != compte.id)
            .scalar()
        )
        if not actifs:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="La plateforme doit garder au moins un administrateur actif.")
    compte.is_active = payload.actif
    db.commit()
    db.refresh(compte)
    return _presenter_admin_plateforme(compte, current_user)


def _derniers_mois(nombre: int, reference: date) -> list[tuple[int, int]]:
    """Les `nombre` derniers mois (mois, année), du plus ancien au courant."""
    mois, annee = reference.month, reference.year
    periodes = []
    for _ in range(nombre):
        periodes.append((mois, annee))
        mois, annee = (12, annee - 1) if mois == 1 else (mois - 1, annee)
    return list(reversed(periodes))


@router.get("/tableau-de-bord", response_model=TableauDeBordPlateforme)
def tableau_de_bord(
    db: Session = Depends(get_db),
    current_user: Utilisateur = Depends(get_current_user),
):
    """Indicateurs d'usage du SaaS, agrégés par cabinet.

    Seuls des effectifs sont renvoyés : aucun nom de société, de salarié ni
    montant de paie.
    """
    require_admin(current_user)
    aujourd_hui = date.today()

    proprietaires = (
        db.query(Utilisateur)
        .filter(
            Utilisateur.role == ROLE_CABINET,
            Utilisateur.cabinet_owner_id.is_(None),
            Utilisateur.is_admin.is_(False),
        )
        .all()
    )
    limite_nouveaux = datetime.now(timezone.utc) - timedelta(days=30)

    def _est_recent(moment):
        if moment is None:
            return False
        if moment.tzinfo is None:
            moment = moment.replace(tzinfo=timezone.utc)
        return moment >= limite_nouveaux

    cabinets = IndicateursCabinets(
        total=len(proprietaires),
        actifs=sum(1 for p in proprietaires if not p.cabinet_suspendu),
        suspendus=sum(1 for p in proprietaires if p.cabinet_suspendu),
        nouveaux_30_jours=sum(1 for p in proprietaires if _est_recent(p.created_at)),
    )

    utilisateurs_par_role = {
        role or "inconnu": total
        for role, total in (
            db.query(Utilisateur.role, func.count(Utilisateur.id))
            .filter(Utilisateur.is_admin.is_(False))
            .group_by(Utilisateur.role)
            .all()
        )
    }

    # Chaque société est rattachée au cabinet de son créateur (le propriétaire
    # lui-même ou un membre qui pointe vers lui).
    racine = func.coalesce(Utilisateur.cabinet_owner_id, Utilisateur.id)
    societes_par_cabinet = dict(
        db.query(racine, func.count(Dossier.id))
        .join(Utilisateur, Utilisateur.id == Dossier.utilisateur_id)
        .group_by(racine)
        .all()
    )
    salaries_par_cabinet = dict(
        db.query(racine, func.count(Salarie.id))
        .join(Etablissement, Etablissement.id == Salarie.etablissement_id)
        .join(Dossier, Dossier.id == Etablissement.dossier_id)
        .join(Utilisateur, Utilisateur.id == Dossier.utilisateur_id)
        .filter(Salarie.is_active.isnot(False))
        .group_by(racine)
        .all()
    )
    bulletins_par_cabinet = {
        cabinet: (total, derniere)
        for cabinet, total, derniere in (
            db.query(
                racine,
                func.sum(case(
                    (
                        (BulletinPaie.mois == aujourd_hui.month)
                        & (BulletinPaie.annee == aujourd_hui.year),
                        1,
                    ),
                    else_=0,
                )),
                func.max(BulletinPaie.updated_at),
            )
            .join(Dossier, Dossier.id == BulletinPaie.dossier_id)
            .join(Utilisateur, Utilisateur.id == Dossier.utilisateur_id)
            .group_by(racine)
            .all()
        )
    }
    utilisateurs_par_cabinet = dict(
        db.query(racine, func.count(Utilisateur.id))
        .filter(Utilisateur.is_admin.is_(False), Utilisateur.role.in_((ROLE_CABINET, "gestionnaire_paie")))
        .group_by(racine)
        .all()
    )

    usage = []
    for proprietaire in proprietaires:
        total_mois, derniere = bulletins_par_cabinet.get(proprietaire.id, (0, None))
        usage.append(UsageCabinet(
            id=proprietaire.id,
            cabinet_nom=proprietaire.cabinet_nom,
            suspendu=bool(proprietaire.cabinet_suspendu),
            utilisateurs=utilisateurs_par_cabinet.get(proprietaire.id, 0),
            societes=societes_par_cabinet.get(proprietaire.id, 0),
            salaries_actifs=salaries_par_cabinet.get(proprietaire.id, 0),
            bulletins_mois_courant=int(total_mois or 0),
            derniere_activite=derniere,
        ))
    usage.sort(key=lambda u: (-u.salaries_actifs, (u.cabinet_nom or "").lower()))

    periodes = _derniers_mois(6, aujourd_hui)
    annees = {annee for _, annee in periodes}
    comptes = {
        (mois, annee): (total, valides)
        for mois, annee, total, valides in (
            db.query(
                BulletinPaie.mois,
                BulletinPaie.annee,
                func.count(BulletinPaie.id),
                func.sum(case((BulletinPaie.statut == "valide", 1), else_=0)),
            )
            .filter(BulletinPaie.annee.in_(annees))
            .group_by(BulletinPaie.mois, BulletinPaie.annee)
            .all()
        )
    }
    activite = [
        ActiviteMensuelle(
            mois=mois,
            annee=annee,
            bulletins=comptes.get((mois, annee), (0, 0))[0],
            bulletins_valides=int(comptes.get((mois, annee), (0, 0))[1] or 0),
        )
        for mois, annee in periodes
    ]

    return TableauDeBordPlateforme(
        cabinets=cabinets,
        utilisateurs_par_role=utilisateurs_par_role,
        societes=sum(societes_par_cabinet.values()),
        salaries_actifs=sum(salaries_par_cabinet.values()),
        bulletins_mois_courant=activite[-1].bulletins,
        activite=activite,
        usage_cabinets=usage,
    )
