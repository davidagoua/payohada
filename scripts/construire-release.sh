#!/usr/bin/env bash
# Construit la release commune aux cabinets de la Console (ADR-005) :
#   <prefixe>_backend:<sha>, <prefixe>_moteur-paie:<sha> et <prefixe>_caddy:<sha>
# À lancer sur le serveur des cabinets. Usage :
#   scripts/construire-release.sh [prefixe]     (défaut : localreleasepayohada0001)
#
# ATTENTION : dès la fin du build, la Console utilise cette version pour les
# NOUVEAUX cabinets. Les cabinets existants ne changent qu'avec le bouton
# « Mettre à jour » de la Console.
#
# L'application exige désormais le moteur de paie Go, Redis et un stockage S3,
# et n'utilise plus Supabase. Une Console qui ne les fournit pas encore (voir
# CHANGEMENTS_CONSOLE.md) créerait des cabinets en panne : le build est refusé
# tant que CONSOLE_COMPATIBLE=oui n'est pas précisé.
set -euo pipefail
if [ "${CONSOLE_COMPATIBLE:-non}" != "oui" ]; then
  echo "Release refusée : la Console doit d'abord suivre CHANGEMENTS_CONSOLE.md (moteur Go, Redis, S3)." >&2
  echo "Une fois à jour : CONSOLE_COMPATIBLE=oui $0" >&2; exit 1
fi
cd "$(dirname "$0")/.."
PREFIXE="${1:-localreleasepayohada0001}"
SHA="$(git rev-parse HEAD)"

if [ -n "$(git status --porcelain)" ]; then
  echo "Modifications non commitées : la release doit correspondre à un commit." >&2; exit 1
fi
git fetch --quiet origin
if [ -z "$(git branch -r --contains "$SHA")" ]; then
  echo "Le commit $SHA n'est pas sur GitHub : poussez-le d'abord (une release doit rester retrouvable)." >&2; exit 1
fi

# Étiquette coolify.managed : sans elle, le nettoyage de Coolify supprime l'image.
etiquettes=(--label coolify.managed=true --label "org.opencontainers.image.revision=$SHA")

# Un build après l'autre : deux builds Nuxt simultanés saturent le serveur.
docker build "${etiquettes[@]}" -t "${PREFIXE}_backend:$SHA" ./backend
docker build "${etiquettes[@]}" -t "${PREFIXE}_moteur-paie:$SHA" ./moteur-paie
docker build "${etiquettes[@]}" -t "${PREFIXE}_caddy:$SHA" -f frontend/Dockerfile \
  --build-arg NUXT_PUBLIC_API_BASE=/api/v1 .
echo "Release prête : $SHA"
