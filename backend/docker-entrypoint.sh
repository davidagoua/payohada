#!/bin/sh
# Applique les migrations idempotentes avant de démarrer l'API.
# La table `imports` (et les colonnes ajoutées) doivent exister en production.
set -eu
# Base neuve (instance provisionnée par la Console) : crée les tables absentes
# depuis les modèles. Sans effet sur une base existante (create_all est idempotent).
echo "[payohada] Création des tables manquantes..."
python create_tables.py
echo "[payohada] Application des migrations de schéma..."
python apply_migrations.py
echo "[payohada] Démarrage de l'API..."
exec uvicorn app.main:app --host 0.0.0.0 --port 8000
