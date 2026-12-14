#!/bin/sh
# Restauration des sauvegardes PayOHADA.
#
#   restaurer.sh lister
#       Sauvegardes de la base disponibles (quotidiennes, hebdo, mensuelles).
#
#   restaurer.sh base [<chemin>|derniere] [<base cible>]
#       Restaure une sauvegarde dans <base cible> (défaut : payohada_restauration),
#       créée vide pour l'occasion. Restaurer dans la base de production
#       ($PGDATABASE) exige RESTAURATION_ECRASER=oui : la base est alors
#       supprimée puis recréée. Arrêtez l'API avant.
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
  psql -d "$1" -Atc "select count(*) from information_schema.tables where table_schema = 'public'"
}

restaurer_base() {
  chemin="${1:-derniere}"
  cible="${2:-payohada_restauration}"
  [ "$chemin" = "derniere" ] && chemin="$(derniere)"
  [ -n "$chemin" ] || { journal "aucune sauvegarde trouvée"; exit 1; }
  if [ "$cible" = "$PGDATABASE" ] && [ "${RESTAURATION_ECRASER:-}" != "oui" ]; then
    journal "refus : restaurer dans la base de production exige RESTAURATION_ECRASER=oui"
    exit 2
  fi
  fichier="/tmp/restauration-$$.dump"
  journal "téléchargement de $chemin"
  rclone copyto "chiffre:$chemin" "$fichier"
  journal "recréation de la base $cible"
  psql -d postgres -v ON_ERROR_STOP=1 -qc "drop database if exists \"$cible\" with (force)"
  psql -d postgres -v ON_ERROR_STOP=1 -qc "create database \"$cible\""
  journal "pg_restore"
  pg_restore --no-owner --exit-on-error --dbname="$cible" "$fichier"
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
    temporaire="payohada_verification_$(date +%Y%m%d%H%M%S)"
    trap 'psql -d postgres -qc "drop database if exists \"$temporaire\" with (force)" >/dev/null 2>&1 || true' EXIT
    restaurer_base derniere "$temporaire"
    attendu=$(nombre_tables "$PGDATABASE")
    obtenu=$(nombre_tables "$temporaire")
    utilisateurs=$(psql -d "$temporaire" -Atc "select count(*) from utilisateurs")
    bulletins=$(psql -d "$temporaire" -Atc "select count(*) from bulletins_paies")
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
    sed -n '2,24p' "$0" | sed 's/^# \{0,1\}//'
    exit 2
    ;;
esac
