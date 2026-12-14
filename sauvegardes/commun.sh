#!/bin/sh
# Configuration commune : remotes rclone définis par variables d'environnement.
#
#   source   : bucket S3 des fichiers de l'application (lecture)
#   dest     : stockage S3 externe des sauvegardes
#   chiffre  : « dest » vu à travers rclone crypt (contenu ET noms chiffrés)
#
# Tout ce qui part vers l'extérieur passe par « chiffre ». Sans
# SAUVEGARDE_PHRASE, rien ne peut être relu : conservez-la hors du serveur.
set -eu
# Configuration entièrement par variables d'environnement : aucun fichier.
export RCLONE_CONFIG=/dev/null

requis() {
  for v in "$@"; do
    eval "val=\${$v:-}"
    if [ -z "$val" ]; then
      echo "[sauvegardes] variable $v requise" >&2
      exit 2
    fi
  done
}

# Accès à la base : SAUVEGARDE_DATABASE_URL, s'il est fourni, sinon
# DATABASE_URL. Avec le PostgreSQL mutualisé, l'URL de l'application (rôle
# limité au DML, sans accès à `alembic_version`) ne suffit pas : pg_dump doit
# pouvoir lire toutes les tables, et la restauration comme l'exercice du
# dimanche créent une base (droit CREATEDB). Voir docs/exploitation/sauvegardes.md.
DATABASE_URL="${SAUVEGARDE_DATABASE_URL:-${DATABASE_URL:-}}"
export DATABASE_URL

requis DATABASE_URL \
  SAUVEGARDE_S3_ENDPOINT SAUVEGARDE_S3_ACCESS_KEY SAUVEGARDE_S3_SECRET_KEY \
  SAUVEGARDE_S3_BUCKET SAUVEGARDE_PHRASE

# PostgreSQL est mutualisé (Console) : la base du cabinet est désignée par une
# URL libpq complète. On en déduit le nom de la base et l'URL de maintenance
# (base « postgres » du même serveur) pour les créations/suppressions de bases.
case "$DATABASE_URL" in
  postgres://*/*|postgresql://*/*) ;;
  *)
    echo "[sauvegardes] DATABASE_URL doit être une URL postgresql://…/base" >&2
    exit 2
    ;;
esac
DB_URL_SANS_QUERY="${DATABASE_URL%%\?*}"
DB_QUERY=""
case "$DATABASE_URL" in
  *\?*) DB_QUERY="?${DATABASE_URL#*\?}" ;;
esac
DB_NAME="${DB_URL_SANS_QUERY##*/}"
DB_HOTE="${DB_URL_SANS_QUERY%/*}"
if [ -z "$DB_NAME" ] || [ "$DB_HOTE" = "$DB_URL_SANS_QUERY" ]; then
  echo "[sauvegardes] DATABASE_URL ne contient pas de nom de base" >&2
  exit 2
fi
DB_MAINTENANCE_URL="$DB_HOTE/postgres$DB_QUERY"

# URL libpq d'une autre base du même serveur (restauration, exercice).
url_base() {
  printf '%s/%s%s' "$DB_HOTE" "$1" "$DB_QUERY"
}

export RCLONE_CONFIG_DEST_TYPE=s3
export RCLONE_CONFIG_DEST_PROVIDER="${SAUVEGARDE_S3_PROVIDER:-Other}"
export RCLONE_CONFIG_DEST_ENDPOINT="$SAUVEGARDE_S3_ENDPOINT"
export RCLONE_CONFIG_DEST_ACCESS_KEY_ID="$SAUVEGARDE_S3_ACCESS_KEY"
export RCLONE_CONFIG_DEST_SECRET_ACCESS_KEY="$SAUVEGARDE_S3_SECRET_KEY"
export RCLONE_CONFIG_DEST_REGION="${SAUVEGARDE_S3_REGION:-us-east-1}"
export RCLONE_CONFIG_DEST_FORCE_PATH_STYLE=true

export RCLONE_CONFIG_CHIFFRE_TYPE=crypt
export RCLONE_CONFIG_CHIFFRE_REMOTE="dest:$SAUVEGARDE_S3_BUCKET"
RCLONE_CONFIG_CHIFFRE_PASSWORD="$(rclone obscure "$SAUVEGARDE_PHRASE")"
export RCLONE_CONFIG_CHIFFRE_PASSWORD

# Bucket des fichiers de l'application (facultatif : sans lui, seule la base
# est sauvegardée).
if [ -n "${S3_ENDPOINT:-}" ]; then
  requis S3_ACCESS_KEY S3_SECRET_KEY S3_BUCKET
  export RCLONE_CONFIG_SOURCE_TYPE=s3
  export RCLONE_CONFIG_SOURCE_PROVIDER=Other
  export RCLONE_CONFIG_SOURCE_ENDPOINT="$S3_ENDPOINT"
  export RCLONE_CONFIG_SOURCE_ACCESS_KEY_ID="$S3_ACCESS_KEY"
  export RCLONE_CONFIG_SOURCE_SECRET_ACCESS_KEY="$S3_SECRET_KEY"
  export RCLONE_CONFIG_SOURCE_REGION="${S3_REGION:-us-east-1}"
  export RCLONE_CONFIG_SOURCE_FORCE_PATH_STYLE=true
fi

ETAT=/tmp/sauvegardes
mkdir -p "$ETAT"

journal() { echo "[sauvegardes] $(date '+%Y-%m-%d %H:%M:%S') $*"; }

ping_supervision() {
  # SAUVEGARDE_PING_URL : URL de supervision (healthchecks.io, Uptime Kuma…).
  # Succès → URL ; échec → URL/fail.
  [ -n "${SAUVEGARDE_PING_URL:-}" ] || return 0
  curl -fsS -m 10 --retry 3 "$SAUVEGARDE_PING_URL$1" >/dev/null 2>&1 || true
}
