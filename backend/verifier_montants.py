#!/usr/bin/env python
"""Contrôle, sans rien modifier, que la migration 0005 (montants en NUMERIC)
ne changera aucune valeur de la base désignée par DATABASE_URL.

    python verifier_montants.py          # code 0 : conversion sans écart

Lecture seule : à lancer sur une copie de production (ou en production avec
le rôle de l'application) avant de déployer. Si une colonne est signalée,
corriger ses valeurs ou élargir son échelle avant de migrer.
"""
import importlib.util
import sys
from pathlib import Path

from sqlalchemy import create_engine

from app.config import settings

ICI = Path(__file__).resolve().parent


def charger_migration():
    chemin = ICI / "alembic" / "versions" / "0005_montants_exacts.py"
    spec = importlib.util.spec_from_file_location("montants_exacts", chemin)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def main() -> int:
    if not settings.DATABASE_URL.startswith("postgres"):
        print("DATABASE_URL doit désigner une base PostgreSQL.", file=sys.stderr)
        return 2
    migration = charger_migration()
    moteur = create_engine(settings.DATABASE_URL)
    with moteur.connect() as connexion:
        connexion.exec_driver_sql("set transaction read only")
        types = dict(connexion.exec_driver_sql(
            "select table_name || '.' || column_name, data_type from information_schema.columns "
            "where table_schema = 'public'"
        ).all())
        a_convertir = [c for c in migration.COLONNES if types.get(f"{c[0]}.{c[1]}") == "double precision"]
        if not a_convertir:
            print("Montants déjà en NUMERIC : rien à vérifier.")
            return 0
        migration.COLONNES = a_convertir
        problemes = migration.ecarts(lambda sql: connexion.exec_driver_sql(sql).first())
    if problemes:
        print("Écarts : la migration 0005 serait refusée.")
        for p in problemes:
            print("  " + p)
        return 1
    print(f"Aucun écart sur {len(a_convertir)} colonnes : la conversion ne modifiera aucune valeur.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
