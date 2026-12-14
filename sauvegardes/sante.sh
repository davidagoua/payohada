#!/bin/sh
# Sain si la dernière sauvegarde réussie a moins de 26 h, ou si le service a
# démarré il y a moins de 26 h (la première sauvegarde n'a pas encore eu lieu).
ETAT=/tmp/sauvegardes
limite=$(( $(date +%s) - 26 * 3600 ))
for f in derniere-reussite demarrage; do
  if [ -f "$ETAT/$f" ] && [ "$(cat "$ETAT/$f")" -ge "$limite" ]; then
    exit 0
  fi
done
echo "aucune sauvegarde réussie depuis plus de 26 h" >&2
exit 1
