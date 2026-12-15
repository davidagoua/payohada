#!/bin/sh
# Démarrage du conteneur de l'API :
# 1. migrations (Alembic, ./migrer.sh), sauf MIGRATIONS_AU_DEMARRAGE=non :
#    c'est le cas quand la Console les lance dans une tâche ponctuelle avec un
#    rôle propriétaire du schéma, l'instance n'ayant que des droits DML ;
# 2. initialisation idempotente (référentiels de paie, sous-domaines), une
#    fois, et non dans chaque processus de l'API (DML uniquement) ;
# 3. l'API, en WEB_CONCURRENCY processus (2 par défaut).
set -eu
case "${MIGRATIONS_AU_DEMARRAGE:-oui}" in
  non|false|0) echo "[payohada] Migrations laissées à la tâche de migration (MIGRATIONS_AU_DEMARRAGE=non)." ;;
  *) ./migrer.sh ;;
esac
echo "[payohada] Initialisation de la base..."
python -m app.initialisation
export INITIALISATION_AU_DEMARRAGE=false

# Sans Redis, sessions et limiteurs de débit vivent en mémoire : un seul
# processus, sinon chacun aurait les siens.
if [ -z "${REDIS_URL:-}" ]; then
  WEB_CONCURRENCY=1
fi
# Métriques Prometheus agrégées entre les processus de l'API : répertoire
# partagé, vidé à chaque démarrage (fichiers des processus précédents).
export PROMETHEUS_MULTIPROC_DIR="${PROMETHEUS_MULTIPROC_DIR:-/tmp/metriques-api}"
rm -rf "$PROMETHEUS_MULTIPROC_DIR" && mkdir -p "$PROMETHEUS_MULTIPROC_DIR"

echo "[payohada] Démarrage de l'API (${WEB_CONCURRENCY:-2} processus)..."
exec uvicorn app.main:app --host 0.0.0.0 --port 8000 \
  --workers "${WEB_CONCURRENCY:-2}" --timeout-graceful-shutdown 30
