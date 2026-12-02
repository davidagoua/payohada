"""Démarre le moteur de paie (sidecar Go) pour la durée des tests.

* `MOTEUR_PAIE_ADDR` déjà défini : on utilise ce moteur (CI, Docker…).
* Sinon : le binaire est compilé depuis `moteur-paie/` (le cache de `go build`
  rend la compilation quasi instantanée après la première fois), puis lancé
  sur un port libre et arrêté à la fin du processus.
"""
import atexit
import os
import pathlib
import socket
import subprocess
import tempfile
import time

RACINE = pathlib.Path(__file__).resolve().parents[2]
SOURCES = RACINE / "moteur-paie"


def _port_libre() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _attendre(adresse: str, processus: subprocess.Popen, delai: float = 15.0) -> None:
    hote, port = adresse.rsplit(":", 1)
    fin = time.monotonic() + delai
    while time.monotonic() < fin:
        if processus.poll() is not None:
            raise RuntimeError(f"Le moteur de paie s'est arrêté au démarrage (code {processus.returncode}).")
        try:
            with socket.create_connection((hote, int(port)), timeout=0.2):
                return
        except OSError:
            time.sleep(0.05)
    raise RuntimeError(f"Le moteur de paie ne répond pas sur {adresse}.")


def demarrer_moteur() -> str:
    adresse = os.environ.get("MOTEUR_PAIE_ADDR")
    if adresse:
        return adresse

    binaire = pathlib.Path(tempfile.gettempdir()) / "payohada-moteur-paie-tests"
    subprocess.run(
        ["go", "build", "-o", str(binaire), "./cmd/moteur-paie"],
        cwd=SOURCES, check=True,
    )
    adresse = f"127.0.0.1:{_port_libre()}"
    processus = subprocess.Popen(
        [str(binaire)],
        env={**os.environ, "MOTEUR_PAIE_ADDR": adresse, "LOG_LEVEL": "error"},
        stdout=subprocess.DEVNULL,
    )
    atexit.register(processus.terminate)
    _attendre(adresse, processus)
    return adresse
