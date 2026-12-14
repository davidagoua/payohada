#!/bin/sh
# Restauration des sauvegardes PayOHADA.
#
#   restaurer.sh lister
#       Sauvegardes de la base disponibles (quotidiennes, hebdo, mensuelles).
#
#   restaurer.sh base [<chemin>|derniere] [<base cible>]
#       Restaure une sauvegarde dans <base cible> (défaut : payohada_restauration),
#       créée vide pour l'occasion. Restaurer dans la base de production
#       ($DB_NAME) exige RESTAURATION_ECRASER=oui : son schéma est alors vidé
#       puis rechargé ; la base, son propriétaire et ses droits de connexion
#       sont conservés. Arrêtez l'API et le worker avant, et lancez-la avec un
#       accès administrateur ou propriétaire (SAUVEGARDE_DATABASE_URL) ;
#       RESTAURATION_PROPRIETAIRE=<rôle> rend les objets à ce rôle (celui des
#       migrations) quand l'accès est administrateur.
#
#   restaurer.sh documents [<bucket cible>]
#       Recopie les fichiers sauvegardés dans le bucket (défaut : $S3_BUCKET).
#       N'efface rien dans la cible.
#
#   restaurer.sh verifier
#       Exercice de restauration : restaure la dernière sauvegarde dans une
#       base temporaire, contrôle son contenu, la supprime et affiche la durée.
. /usr/local/bin/commun.sh

derniere() {
  rclone lsf "chiffre:postgres/quotidien" --files-only | sort | tail -1 | sed 's|^|postgres/quotidien/|'
}

nombre_tables() {
  psql "$(url_base "$1")" -Atc "select count(*) from information_schema.tables where table_schema = 'public'"
}

restaurer_base() {
  chemin="${1:-derniere}"
  cible="${2:-payohada_restauration}"
  case "$cible" in
    ''|*[!A-Za-z0-9_.-]*)
      journal "nom de base cible invalide : $cible"
      exit 2
      ;;
  esac
  [ "$chemin" = "derniere" ] && chemin="$(derniere)"
  [ -n "$chemin" ] || { journal "aucune sauvegarde trouvée"; exit 1; }
  if [ "$cible" = "$DB_NAME" ] && [ "${RESTAURATION_ECRASER:-}" != "oui" ]; then
    journal "refus : restaurer dans la base de production exige RESTAURATION_ECRASER=oui"
    exit 2
  fi
  fichier="/tmp/restauration-$$.dump"
  journal "téléchargement de $chemin"
  rclone copyto "chiffre:$chemin" "$fichier"
  proprietaire="${RESTAURATION_PROPRIETAIRE:-}"
  case "$proprietaire" in
    *[!A-Za-z0-9_]*) journal "RESTAURATION_PROPRIETAIRE invalide : $proprietaire"; exit 2 ;;
  esac
  if [ "$cible" = "$DB_NAME" ]; then
    # Base de production : on garde la base (propriétaire, CONNECT réservé aux
    # rôles du cabinet sur le PostgreSQL mutualisé) et on recharge le schéma.
    # Les droits sur les tables (GRANT, ALTER DEFAULT PRIVILEGES) sont rejoués
    # depuis la sauvegarde : le rôle de l'application retrouve son accès.
    journal "réinitialisation du schéma public de $cible"
    psql "$(url_base "$cible")" -v ON_ERROR_STOP=1 -qc \
      "drop schema public cascade; create schema public authorization pg_database_owner"
    droits=""
  else
    # Copie (vérification, consultation) : base neuve, sans les droits, qui
    # désignent les rôles du cabinet et que l'accès de sauvegarde ne peut pas
    # attribuer.
    journal "recréation de la base $cible"
    psql "$DB_MAINTENANCE_URL" -v ON_ERROR_STOP=1 -qc "drop database if exists \"$cible\" with (force)"
    psql "$DB_MAINTENANCE_URL" -v ON_ERROR_STOP=1 -qc "create database \"$cible\""
    droits="--no-privileges"
  fi
  role=""
  [ -n "$proprietaire" ] && role="--role=$proprietaire"
  journal "pg_restore"
  # shellcheck disable=SC2086
  pg_restore --no-owner $droits $role --exit-on-error --dbname="$(url_base "$cible")" "$fichier"
  rm -f "$fichier"
  journal "base $cible restaurée depuis $chemin ($(nombre_tables "$cible") tables)"
}

case "${1:-}" in
  lister)
    total=0
    for d in quotidien hebdo mensuel; do
      echo "== $d"
      liste="$(rclone lsl "chiffre:postgres/$d" 2>/dev/null | sort -k4 || true)"
      [ -n "$liste" ] && echo "$liste" && total=$((total + $(echo "$liste" | wc -l)))
    done
    if [ "$total" -eq 0 ] && [ -n "$(rclone lsf -R --files-only --max-depth 3 "dest:$SAUVEGARDE_S3_BUCKET" 2>/dev/null | head -1)" ]; then
      journal "ATTENTION : le bucket contient des fichiers, mais aucun n'est lisible. SAUVEGARDE_PHRASE est-elle la bonne ?"
      exit 1
    fi
    ;;
  base)
    shift
    restaurer_base "$@"
    ;;
  documents)
    requis S3_ENDPOINT
    cible="${2:-$S3_BUCKET}"
    journal "copie des fichiers sauvegardés vers le bucket $cible"
    rclone copy "chiffre:documents/courant" "source:$cible" --fast-list
    journal "fichiers restaurés"
    ;;
  verifier)
    debut=$(date +%s)
    # PostgreSQL est mutualisé : le nom de la base temporaire inclut celui de
    # la base du cabinet pour que deux exercices simultanés ne se heurtent pas.
    base_courte="$(printf '%s' "$DB_NAME" | cut -c1-20 | tr -c 'A-Za-z0-9_\n' '_')"
    temporaire="payohada_verif_${base_courte}_$(date +%Y%m%d%H%M%S)"
    trap 'psql "$DB_MAINTENANCE_URL" -qc "drop database if exists \"$temporaire\" with (force)" >/dev/null 2>&1 || true' EXIT
    restaurer_base derniere "$temporaire"
    attendu=$(nombre_tables "$DB_NAME")
    obtenu=$(nombre_tables "$temporaire")
    utilisateurs=$(psql "$(url_base "$temporaire")" -Atc "select count(*) from utilisateurs")
    bulletins=$(psql "$(url_base "$temporaire")" -Atc "select count(*) from bulletins_paies")
    journal "vérification : $obtenu/$attendu tables, $utilisateurs utilisateurs, $bulletins bulletins"
    if [ "$obtenu" -lt "$attendu" ] || [ "$utilisateurs" -eq 0 ]; then
      journal "ÉCHEC de l'exercice de restauration"
      ping_supervision /fail
      exit 1
    fi
    date +%s > "$ETAT/derniere-verification"
    journal "exercice de restauration réussi en $(( $(date +%s) - debut )) s"
    ;;
  *)
    sed -n '2,23p' "$0" | sed 's/^# \{0,1\}//'
    exit 2
    ;;
esac
