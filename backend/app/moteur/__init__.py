"""Client du moteur de calcul de paie (sidecar Go, gRPC).

Le moteur est pur et sans état : ce paquet se contente de traduire les
données lues en base en messages protobuf, puis les réponses en objets Python.
Les stubs générés vivent dans `_gen` (voir scripts/gen-proto.sh) ; ils
importent `paie.v1.*`, d'où l'ajout de ce dossier au chemin d'import.
"""
import pathlib
import sys

_GEN = str(pathlib.Path(__file__).resolve().parent / "_gen")
if _GEN not in sys.path:
    sys.path.insert(0, _GEN)

from paie.v1 import moteur_pb2 as pb  # noqa: E402
from paie.v1 import moteur_pb2_grpc as pb_grpc  # noqa: E402

from app.moteur.client import MoteurIndisponible, appeler, fermer  # noqa: E402

__all__ = ["pb", "pb_grpc", "appeler", "fermer", "MoteurIndisponible"]
