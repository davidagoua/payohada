"""Traitements exécutés en tâche de fond.

Les droits sont vérifiés par la route qui crée la tâche ; un traitement
s'exécute ensuite pour le compte de cet utilisateur, sur les seuls éléments
(contrats, bulletins, import) déjà autorisés et listés dans ses paramètres.
"""
from __future__ import annotations

import io
import logging

from sqlalchemy.orm import Session

from app.models.models import BulletinPaie, Contrat, ImportJob, PeriodePaie, Salarie, Tache, Utilisateur
from app.taches import Avancement, traitement

logger = logging.getLogger(__name__)

#: Statut d'un import dont l'exécution est confiée à une tâche.
STATUT_EXECUTION = "execution"

#: Contrats calculés par appel au moteur : l'avancement est publié entre deux paquets.
PAQUET_CALCUL = 250
#: Bulletins rendus par fragment de PDF (avancement, mémoire bornée).
PAQUET_PDF = 25
#: Erreurs détaillées conservées dans le résultat d'une tâche.
MAX_ERREURS = 500


def _decouper(elements: list, taille: int):
    for i in range(0, len(elements), taille):
        yield elements[i:i + taille]


@traitement("calcul_paie")
def calcul_paie(db: Session, tache: Tache, avancement: Avancement) -> dict:
    """Calcule les bulletins des contrats de la tâche, par paquets."""
    from app.services.payroll import calculer_bulletins

    p = tache.parametres
    mois, annee, contrat_ids = int(p["mois"]), int(p["annee"]), list(p["contrat_ids"])
    commentaire = p.get("commentaire")
    avancement(0, len(contrat_ids), "Calcul des bulletins")

    calcules, erreurs = 0, []
    for fait, paquet in enumerate(_decouper(contrat_ids, PAQUET_CALCUL)):
        issues = calculer_bulletins(db, [(cid, mois, annee, None) for cid in paquet])
        reussis = [b.id for b in issues if isinstance(b, BulletinPaie)]
        calcules += len(reussis)
        if commentaire and reussis:
            db.query(BulletinPaie).filter(BulletinPaie.id.in_(reussis)).update(
                {"commentaire": commentaire}, synchronize_session=False,
            )
            db.commit()
        echecs = [(cid, issue) for cid, issue in zip(paquet, issues) if isinstance(issue, Exception)]
        if echecs:
            infos = {
                c.id: (c.salarie_id, c.matricule_salarie, s)
                for c, s in db.query(Contrat, Salarie).outerjoin(Salarie, Salarie.id == Contrat.salarie_id)
                .filter(Contrat.id.in_([cid for cid, _ in echecs]))
            }
            for cid, issue in echecs:
                salarie_id, matricule, salarie = infos.get(cid, (None, None, None))
                logger.warning("Échec du calcul de paie du contrat %s (%s/%s) : %s", cid, mois, annee, issue)
                erreurs.append({
                    "contrat_id": cid, "salarie_id": salarie_id, "matricule": matricule,
                    "nom_complet": f"{salarie.prenom} {salarie.nom}" if salarie else None,
                    "message": str(issue) or issue.__class__.__name__,
                })
        avancement(min((fait + 1) * PAQUET_CALCUL, len(contrat_ids)), len(contrat_ids))

    # Calcul d'un dossier entier : la période passe à « calculée » si au moins
    # un bulletin a été produit et qu'aucune erreur n'est survenue.
    if p.get("periode_dossier_id") and calcules and not erreurs:
        periode = db.query(PeriodePaie).filter(
            PeriodePaie.dossier_id == p["periode_dossier_id"],
            PeriodePaie.annee == str(annee),
            PeriodePaie.mois == mois,
        ).first()
        if periode:
            periode.statut = "calcule"
            db.commit()

    return {
        "periode": f"{mois:02d}/{annee}",
        "total_contrats": len(contrat_ids),
        "total_calcules": calcules,
        "total_erreurs": len(erreurs),
        "erreurs": erreurs[:MAX_ERREURS],
    }


def _nom(bulletin: BulletinPaie | None) -> str | None:
    salarie = bulletin.contrat.salarie if bulletin is not None and bulletin.contrat else None
    return f"{salarie.prenom} {salarie.nom}" if salarie else None


@traitement("envoi_bulletins")
def envoi_bulletins(db: Session, tache: Tache, avancement: Avancement) -> dict:
    """Envoie les bulletins un par un ; un échec n'arrête pas les suivants."""
    from app.config import settings
    from app.services.envoi_bulletins import EnvoiImpossible, envoyer_bulletin

    if not settings.SMTP_HOST:
        # Inutile de préparer des centaines de PDF pour échouer à chaque envoi.
        raise ValueError("L'envoi d'emails n'est pas configuré sur ce serveur (SMTP_HOST absent).")
    p = tache.parametres
    ids = list(p["bulletin_ids"])
    expediteur = db.get(Utilisateur, tache.utilisateur_id)
    envoyes, erreurs = 0, []
    for fait, bulletin_id in enumerate(ids):
        avancement(fait, len(ids))
        bulletin = db.get(BulletinPaie, bulletin_id)
        try:
            if bulletin is None:
                raise LookupError("Bulletin de paie introuvable.")
            envoyer_bulletin(db, bulletin, p["destinataire"], expediteur)
            envoyes += 1
        except Exception as exc:  # noqa: BLE001 - rapporté dans le résultat
            if isinstance(exc, EnvoiImpossible):
                logger.warning("Envoi du bulletin %s impossible : %s", bulletin_id, exc)
            elif not isinstance(exc, (LookupError, ValueError)):
                logger.exception("Envoi du bulletin %s impossible", bulletin_id)
            erreurs.append({"bulletin_id": bulletin_id, "nom_complet": _nom(bulletin), "message": str(exc)})
        db.rollback()  # lectures seules : libère la transaction entre deux envois
    return {"total": len(ids), "envoyes": envoyes, "total_erreurs": len(erreurs), "erreurs": erreurs[:MAX_ERREURS]}


@traitement("pdf_bulletins")
def pdf_bulletins(db: Session, tache: Tache, avancement: Avancement) -> dict:
    """Réunit les bulletins dans un PDF déposé dans le stockage du cabinet."""
    from pypdf import PdfWriter

    from app.services.bulletin_cumuls import compute_bulletin_cumuls
    from app.services.bulletin_saari import AffichageBulletin, generer_pdf_lot_saari
    from app.services.fichiers import cle_cabinet, stockage

    p = tache.parametres
    ids = list(p["bulletin_ids"])
    choix = p.get("affichage")
    affichage = AffichageBulletin.depuis(choix.get("infos_employeur"), choix.get("signatures", True)) if choix else None

    document = PdfWriter()
    cabinet_id = None
    for fait, paquet in enumerate(_decouper(ids, PAQUET_PDF)):
        avancement(fait * PAQUET_PDF, len(ids), "Mise en page des bulletins")
        elements = []
        for bulletin in db.query(BulletinPaie).filter(BulletinPaie.id.in_(paquet)).order_by(BulletinPaie.id):
            contrat = bulletin.contrat
            if not contrat or not contrat.salarie:
                raise ValueError(f"Le bulletin {bulletin.id} n'a pas de contrat ou de salarié associé.")
            cabinet_id = cabinet_id or (bulletin.dossier.utilisateur_id if bulletin.dossier else None)
            elements.append({
                "bulletin": bulletin, "contrat": contrat, "salarie": contrat.salarie,
                "etablissement": getattr(contrat, "etablissement", None),
                "dossier": getattr(bulletin, "dossier", None),
                "cumuls": compute_bulletin_cumuls(db, bulletin), "affichage": affichage,
            })
        # Ordre de la demande, pas celui de la base.
        rang = {bid: i for i, bid in enumerate(paquet)}
        elements.sort(key=lambda e: rang[e["bulletin"].id])
        if elements:
            document.append(io.BytesIO(generer_pdf_lot_saari(elements)))
        db.rollback()
    if cabinet_id is None:
        raise ValueError("Aucun bulletin à éditer.")

    sortie = io.BytesIO()
    document.write(sortie)
    contenu = sortie.getvalue()
    cle = cle_cabinet(cabinet_id, "exports", f"{tache.id}.pdf")
    stockage().deposer(cle, contenu, "application/pdf")
    avancement.joindre_fichier(cle, "bulletins_paie.pdf")
    logger.info("PDF groupé généré : %d bulletins, %d octets", len(ids), len(contenu))
    return {"nombre_bulletins": len(ids), "octets": len(contenu)}


@traitement("import")
def import_donnees(db: Session, tache: Tache, avancement: Avancement) -> dict:
    """Exécute un import analysé ; en cas d'échec, l'import peut être relancé."""
    from app.schemas.imports import ImportExecutionOut, ImportJobOut
    from app.services import imports as service

    p = tache.parametres
    job = db.get(ImportJob, p["job_id"])
    if job is None:
        raise ValueError("Import introuvable.")
    try:
        execution, _ = service.executer_job(db, job, bool(p.get("ignorer_erreurs")), avancement)
    except Exception:
        db.rollback()
        job = db.get(ImportJob, p["job_id"])
        if job is not None and job.statut == STATUT_EXECUTION:
            job.statut = p.get("statut_precedent") or "analyse"
            db.commit()
        raise
    return ImportExecutionOut(
        job=ImportJobOut.model_validate(job),
        crees=execution.crees,
        mis_a_jour=execution.mis_a_jour,
        ignores=execution.ignores,
        erreurs=execution.erreurs[:200],
        message=(
            f"{execution.crees} création(s), {execution.mis_a_jour} mise(s) à jour, "
            f"{execution.ignores} ligne(s) ignorée(s)."
        ),
    ).model_dump(mode="json")
