#!/bin/sh
# Met la base au niveau des modèles (migrations Alembic), puis démarre l'API.
# Plusieurs instances peuvent démarrer ensemble : un verrou PostgreSQL
# (alembic/env.py) garantit qu'une seule migre.
set -eu
echo "[payohada] Migrations de la base (alembic upgrade head)..."
alembic upgrade head
echo "[payohada] Démarrage de l'API..."
exec uvicorn app.main:app --host 0.0.0.0 --port 8000
