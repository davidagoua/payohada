#!/usr/bin/env python
"""Écrit le schéma OpenAPI de l'API dans `frontend/openapi.json`.

    python exporter_openapi.py            # régénère le fichier
    python exporter_openapi.py --verifier # code 1 si le fichier n'est pas à jour (CI)

Le frontend en dérive ses types TypeScript (`bun run types:api`). Le fichier
est versionné : toute modification de l'API apparaît ainsi dans la revue de
code, côté backend comme côté frontend.
"""
import json
import os
import sys
from pathlib import Path

# Le schéma ne dépend pas de la configuration : valeurs neutres si absentes.
os.environ.setdefault("JWT_SECRET", "export-openapi-" + "x" * 32)

from app.main import app  # noqa: E402

CIBLE = Path(__file__).resolve().parents[1] / "frontend" / "openapi.json"


def schema() -> str:
    return json.dumps(app.openapi(), ensure_ascii=False, indent=2, sort_keys=True) + "\n"


def main() -> int:
    contenu = schema()
    if "--verifier" in sys.argv:
        if not CIBLE.exists() or CIBLE.read_text(encoding="utf-8") != contenu:
            print(
                f"{CIBLE.relative_to(CIBLE.parents[1])} n'est pas à jour : lancer "
                "`python backend/exporter_openapi.py` puis `bun run types:api` dans frontend/.",
                file=sys.stderr,
            )
            return 1
        print("Schéma OpenAPI à jour.")
        return 0
    CIBLE.write_text(contenu, encoding="utf-8")
    print(f"Écrit : {CIBLE}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
