#!/usr/bin/env bash
# Régénère les stubs gRPC (Go et Python) depuis proto/paie/v1/moteur.proto.
#
# Prérequis : protoc, protoc-gen-go, protoc-gen-go-grpc (go install …) et
# grpcio-tools dans l'environnement Python du backend.
set -euo pipefail

RACINE="$(cd "$(dirname "$0")/.." && pwd)"
PROTO="$RACINE/proto"
PY="${PYTHON:-$RACINE/backend/.venv/bin/python}"
export PATH="$PATH:$(go env GOPATH)/bin"

# Go
rm -rf "$RACINE/moteur-paie/gen"
mkdir -p "$RACINE/moteur-paie/gen"
protoc -I "$PROTO" \
  --go_out="$RACINE/moteur-paie/gen" --go_opt=paths=source_relative \
  --go-grpc_out="$RACINE/moteur-paie/gen" --go-grpc_opt=paths=source_relative \
  "$PROTO/paie/v1/moteur.proto"

# Python : les modules générés importent `paie.v1.*` ; le paquet
# app.moteur ajoute _gen au chemin d'import.
SORTIE="$RACINE/backend/app/moteur/_gen"
rm -rf "$SORTIE"
mkdir -p "$SORTIE"
"$PY" -m grpc_tools.protoc -I "$PROTO" \
  --python_out="$SORTIE" --pyi_out="$SORTIE" --grpc_python_out="$SORTIE" \
  "$PROTO/paie/v1/moteur.proto"
touch "$SORTIE/paie/__init__.py" "$SORTIE/paie/v1/__init__.py"

echo "Stubs régénérés."
