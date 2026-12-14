#!/bin/sh
# Planificateur : sauvegarde chaque jour à SAUVEGARDE_HEURE (HH:MM, heure de
# TZ, défaut 02:30), puis exercice de restauration le dimanche.
# Avec un argument, exécute la commande demandée (restaurer.sh …) et s'arrête.
set -eu
if [ "$#" -gt 0 ]; then
  exec "$@"
fi
. /usr/local/bin/commun.sh

date +%s > "$ETAT/demarrage"
HEURE="${SAUVEGARDE_HEURE:-02:30}"
journal "planificateur démarré : sauvegarde chaque jour à $HEURE ($(date +%Z))"

if [ "${SAUVEGARDE_AU_DEMARRAGE:-non}" = "oui" ]; then
  sauvegarder.sh || true
fi

while true; do
  maintenant=$(date +%s)
  cible=$(date -d "$(date +%Y-%m-%d) $HEURE" +%s)
  [ "$cible" -le "$maintenant" ] && cible=$((cible + 86400))
  journal "prochaine sauvegarde dans $(( (cible - maintenant) / 60 )) min"
  sleep $((cible - maintenant))
  if sauvegarder.sh && [ "$(date +%u)" = "7" ]; then
    restaurer.sh verifier || true
  fi
done
