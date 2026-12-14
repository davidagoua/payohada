#!/usr/bin/env python
"""Reprend les fichiers écrits sur disque (ancien dossier `uploads/`) dans le
stockage objet (RustFS), sous le préfixe de leur cabinet.

* `uploads/<salarie_id>_<…>`        → cabinets/<cab>/salaries/<salarie_id>/<nom>
* `uploads/imports/<…>` (imports en cours) → cabinets/<cab>/imports/<nom>,
  et `imports.fichier_chemin` est mis à jour.

Les URL enregistrées en base (`/api/v1/salaries/documents/<nom>`) ne changent
pas. Idempotent : un fichier déjà présent dans le stockage n'est pas renvoyé.
Les fichiers locaux ne sont jamais supprimés.

Usage (dans le conteneur de l'API, avec S3_* renseignés) :

    python migrer_fichiers.py --dry-run
    python migrer_fichiers.py [--source uploads]
"""
from __future__ import annotations

import argparse
import mimetypes
import sys
from pathlib import Path

from app.database import SessionLocal
from app.models.models import Dossier, Etablissement, ImportJob, Salarie
from app.services import fichiers


def cabinet_du_salarie(db, salarie_id: int):
    return (
        db.query(Dossier.utilisateur_id)
        .join(Etablissement, Etablissement.dossier_id == Dossier.id)
        .join(Salarie, Salarie.etablissement_id == Etablissement.id)
        .filter(Salarie.id == salarie_id)
        .scalar()
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--source", default="uploads", help="dossier local à reprendre (défaut : uploads)")
    parser.add_argument("--dry-run", action="store_true", help="n'écrit rien, affiche ce qui serait fait")
    args = parser.parse_args()

    source = Path(args.source)
    if not source.is_dir():
        print(f"Rien à reprendre : {source} n'existe pas.")
        return 0
    stockage = fichiers.stockage()
    if isinstance(stockage, fichiers.StockageLocal) and Path(stockage.racine).resolve() == source.resolve():
        print("S3_ENDPOINT n'est pas renseigné : la source et la destination sont le même dossier.", file=sys.stderr)
        return 2

    db = SessionLocal()
    envoyes = deja = orphelins = 0
    try:
        # Pièces jointes RH
        for chemin in sorted(p for p in source.iterdir() if p.is_file()):
            prefixe = chemin.name.split("_", 1)[0]
            cabinet = cabinet_du_salarie(db, int(prefixe)) if prefixe.isdigit() else None
            if cabinet is None:
                print(f"  orphelin (salarié introuvable) : {chemin.name}")
                orphelins += 1
                continue
            cle = fichiers.cle_cabinet(cabinet, "salaries", prefixe, chemin.name)
            if stockage.existe(cle):
                deja += 1
                continue
            print(f"  {chemin} → {cle}")
            if not args.dry_run:
                stockage.deposer(cle, chemin.read_bytes(), mimetypes.guess_type(chemin.name)[0] or "application/octet-stream")
            envoyes += 1

        # Fichiers d'import encore référencés
        for job in db.query(ImportJob).filter(ImportJob.fichier_chemin.isnot(None)).all():
            if job.fichier_chemin.startswith("cabinets/"):
                continue
            chemin = Path(job.fichier_chemin)
            if not chemin.is_file():
                print(f"  import {job.id} : fichier local absent ({chemin}), référence effacée")
                if not args.dry_run:
                    job.fichier_chemin = None
                continue
            cabinet = db.query(Dossier.utilisateur_id).filter(Dossier.id == job.dossier_id).scalar()
            cle = fichiers.cle_cabinet(cabinet, "imports", chemin.name)
            print(f"  import {job.id} : {chemin} → {cle}")
            if not args.dry_run:
                stockage.deposer(cle, chemin.read_bytes())
                job.fichier_chemin = cle
            envoyes += 1
        if not args.dry_run:
            db.commit()
    finally:
        db.close()

    verbe = "à envoyer" if args.dry_run else "envoyés"
    print(f"{envoyes} fichier(s) {verbe}, {deja} déjà présent(s), {orphelins} orphelin(s).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
