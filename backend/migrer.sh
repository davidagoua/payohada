#!/bin/sh
# Migrations du schéma de la base du cabinet (Alembic), jusqu'à la dernière
# révision. Idempotent ; un verrou PostgreSQL (alembic/env.py) garantit qu'une
# seule exécution migre à la fois.
#
# Avec le PostgreSQL mutualisé de la Console, l'instance tourne sous un rôle
# limité au DML, qui ne peut ni créer de table ni lire `alembic_version`. Ce
# script est alors lancé en tâche ponctuelle, avant le démarrage de l'API,
# avec DATABASE_URL_MIGRATION (rôle propriétaire du schéma) :
#
#   docker compose run --rm -e DATABASE_URL_MIGRATION=postgresql://… backendv1 ./migrer.sh
#
# Sans DATABASE_URL_MIGRATION, DATABASE_URL est utilisée (déploiement où le
# rôle de l'application possède le schéma).
set -eu
DATABASE_URL="${DATABASE_URL_MIGRATION:-${DATABASE_URL:?DATABASE_URL ou DATABASE_URL_MIGRATION requise}}"
export DATABASE_URL
echo "[payohada] Migrations de la base (alembic upgrade head)..."
exec alembic upgrade head
