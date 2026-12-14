"""Envoi d'un bulletin de paie par e-mail, au salarié ou au gestionnaire du dossier.

Partagé par les routes d'envoi unitaire et par la tâche d'envoi en lot.
"""
import logging
from typing import Optional

from sqlalchemy.orm import Session

from app.models.models import BulletinPaie, Contrat, Salarie, Utilisateur
from app.services.bulletin_cumuls import compute_bulletin_cumuls
from app.services.bulletin_saari import generer_pdf_saari, nom_fichier_bulletin
from app.services.email import send_email
from app.services.email_templates import email_bulletin_employe, email_bulletin_gestionnaire

logger = logging.getLogger(__name__)

EMPLOYE, GESTIONNAIRE = "employe", "gestionnaire"


class EnvoiImpossible(RuntimeError):
    """Le serveur d'e-mails a refusé ou n'a pas pu acheminer le message."""


def piece_jointe_bulletin(db: Session, bulletin: BulletinPaie, contrat: Contrat, salarie: Salarie) -> list:
    """Bulletin au format Sage Saari, prêt à être joint à un e-mail.

    Retourne une liste vide si la génération échoue : l'e-mail part alors sans
    pièce jointe plutôt que d'échouer entièrement. L'incident est journalisé.
    """
    try:
        pdf = generer_pdf_saari(
            bulletin,
            contrat=contrat,
            salarie=salarie,
            etablissement=getattr(contrat, "etablissement", None),
            dossier=getattr(bulletin, "dossier", None),
            cumuls=compute_bulletin_cumuls(db, bulletin),
        )
        nom = nom_fichier_bulletin(salarie, bulletin)
        logger.info("Bulletin PDF généré pour l'envoi : %s (%d octets)", nom, len(pdf))
        return [(nom, pdf, "application/pdf")]
    except Exception:
        logger.exception(
            "Génération du bulletin PDF impossible pour le bulletin %s : "
            "l'email sera envoyé sans pièce jointe.",
            getattr(bulletin, "id", "?"),
        )
        return []


def envoyer_bulletin(
    db: Session, bulletin: BulletinPaie, destinataire: str, expediteur: Optional[Utilisateur],
) -> dict:
    """Envoie le bulletin et renvoie `{message, piece_jointe}`.

    Lève `ValueError` si l'envoi est impossible faute de données (contrat,
    salarié, adresse), `EnvoiImpossible` si le serveur d'e-mails échoue.
    """
    contrat = bulletin.contrat
    if not contrat:
        raise LookupError("Contrat associé introuvable.")
    salarie = contrat.salarie
    if not salarie:
        raise LookupError("Salarié associé introuvable.")

    if destinataire == EMPLOYE:
        adresse = salarie.email
        if not adresse:
            raise ValueError(
                f"Le salarié {salarie.prenom} {salarie.nom} n'a pas d'adresse email configurée dans sa fiche."
            )
        gabarit = email_bulletin_employe
        cible = f"à l'employé {salarie.prenom} {salarie.nom} ({adresse})"
    elif destinataire == GESTIONNAIRE:
        dossier = bulletin.dossier
        if not dossier:
            raise LookupError("Dossier associé introuvable.")
        adresse = dossier.adresse_email or (expediteur.email if expediteur else None)
        if not adresse:
            raise ValueError("Aucune adresse e-mail n'est configurée pour le dossier ou l'utilisateur connecté.")
        gabarit = email_bulletin_gestionnaire
        cible = f"au gestionnaire du dossier {dossier.nom_dossier} ({adresse})"
    else:
        raise ValueError(f"Destinataire inconnu : {destinataire}")

    # Le PDF est préparé avant le corps du message afin que celui-ci puisse
    # annoncer exactement ce qui est joint.
    pieces_jointes = piece_jointe_bulletin(db, bulletin, contrat, salarie)
    sujet, contenu = gabarit(bulletin, salarie, avec_piece_jointe=bool(pieces_jointes))
    succes, retour = send_email(adresse, sujet, contenu, pieces_jointes=pieces_jointes)
    if not succes:
        raise EnvoiImpossible(retour)

    precision = (
        f" avec le bulletin au format PDF ({pieces_jointes[0][0]})"
        if pieces_jointes else " (sans pièce jointe : génération du PDF impossible)"
    )
    return {
        "message": f"Bulletin envoyé {cible}{precision}",
        "piece_jointe": pieces_jointes[0][0] if pieces_jointes else None,
    }
