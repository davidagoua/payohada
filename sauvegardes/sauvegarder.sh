#!/bin/sh
# Sauvegarde complète : base PostgreSQL puis fichiers des cabinets.
#
# Base : pg_dump au format custom, vérifié par pg_restore --list, rangé dans
#   postgres/quotidien/  (gardé SAUVEGARDE_JOURS_QUOTIDIEN jours, défaut 7)
#   postgres/hebdo/      le dimanche (SAUVEGARDE_JOURS_HEBDO, défaut 35)
#   postgres/mensuel/    le 1er du mois (SAUVEGARDE_JOURS_MENSUEL, défaut 400)
# Fichiers : miroir du bucket dans documents/courant ; les fichiers supprimés
#   ou remplacés depuis la veille sont déplacés dans documents/supprimes/<date>
#   (gardés SAUVEGARDE_JOURS_SUPPRIMES jours, défaut 90).
. /usr/local/bin/commun.sh

echec() {
  journal "ÉCHEC de la sauvegarde"
  ping_supervision /fail
  rm -f "$DUMP"
  exit 1
}

HORODATAGE="$(date +%Y%m%d-%H%M%S)"
NOM="$DB_NAME-$HORODATAGE.dump"
DUMP="/tmp/$NOM"
trap echec EXIT
debut=$(date +%s)

journal "base $DB_NAME : pg_dump"
pg_dump --dbname="$DATABASE_URL" --format=custom --compress=6 --no-owner --file="$DUMP"
pg_restore --list "$DUMP" >/dev/null
taille=$(du -h "$DUMP" | cut -f1)

journal "base : envoi chiffré ($taille)"
rclone copyto "$DUMP" "chiffre:postgres/quotidien/$NOM"
if [ "$(date +%u)" = "7" ]; then
  rclone copyto "$DUMP" "chiffre:postgres/hebdo/$NOM"
fi
if [ "$(date +%d)" = "01" ]; then
  rclone copyto "$DUMP" "chiffre:postgres/mensuel/$NOM"
fi
rm -f "$DUMP"

rclone delete "chiffre:postgres/quotidien" --min-age "${SAUVEGARDE_JOURS_QUOTIDIEN:-7}d"
rclone delete "chiffre:postgres/hebdo" --min-age "${SAUVEGARDE_JOURS_HEBDO:-35}d"
rclone delete "chiffre:postgres/mensuel" --min-age "${SAUVEGARDE_JOURS_MENSUEL:-400}d"

if [ -n "${S3_ENDPOINT:-}" ]; then
  journal "fichiers : miroir du bucket $S3_BUCKET"
  rclone sync "source:$S3_BUCKET" "chiffre:documents/courant" \
    --backup-dir "chiffre:documents/supprimes/$HORODATAGE" --fast-list
  rclone delete "chiffre:documents/supprimes" --min-age "${SAUVEGARDE_JOURS_SUPPRIMES:-90}d"
  rclone rmdirs "chiffre:documents/supprimes" --leave-root 2>/dev/null || true
fi

trap - EXIT
date +%s > "$ETAT/derniere-reussite"
journal "terminée en $(( $(date +%s) - debut )) s"
ping_supervision ""
