#!/bin/sh
# Démarrage du conteneur de l'API :
# 1. migrations (Alembic) ; un verrou PostgreSQL (alembic/env.py) garantit
#    qu'une seule instance migre si plusieurs démarrent ensemble ;
# 2. initialisation idempotente (référentiels de paie, sous-domaines), une
#    fois, et non dans chaque processus de l'API ;
# 3. l'API, en WEB_CONCURRENCY processus (2 par défaut).
set -eu
echo "[payohada] Migrations de la base (alembic upgrade head)..."
alembic upgrade head
echo "[payohada] Initialisation de la base..."
python -m app.initialisation
export INITIALISATION_AU_DEMARRAGE=false

# Sans Redis, sessions et limiteurs de débit vivent en mémoire : un seul
# processus, sinon chacun aurait les siens.
if [ -z "${REDIS_URL:-}" ]; then
  WEB_CONCURRENCY=1
fi
echo "[payohada] Démarrage de l'API (${WEB_CONCURRENCY:-2} processus)..."
exec uvicorn app.main:app --host 0.0.0.0 --port 8000 \
  --workers "${WEB_CONCURRENCY:-2}" --timeout-graceful-shutdown 30
