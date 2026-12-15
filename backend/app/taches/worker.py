"""Worker des tâches de fond : `python -m app.taches.worker`.

* `TACHES_PARALLELISME` fils réservent et exécutent les tâches en attente ;
  plusieurs conteneurs worker peuvent tourner ensemble (SKIP LOCKED).
* Un fil d'entretien publie le battement des tâches en cours, déclare en
  échec celles dont le worker a disparu et purge les tâches anciennes.
* SIGTERM (arrêt du conteneur) : plus aucune tâche n'est réservée, celles en
  cours se terminent. Prévoir un délai d'arrêt suffisant (`stop_grace_period`).
"""
from __future__ import annotations

import logging
import signal
import threading
import time
from pathlib import Path

from sqlalchemy.exc import OperationalError

from app import taches
from app.config import settings

logger = logging.getLogger("app.taches.worker")

#: Fichier dont la fraîcheur sert de sonde de santé au conteneur.
FICHIER_SANTE = Path("/tmp/worker-vivant")
ATTENTE_FILE_VIDE = 1.0
INTERVALLE_BATTEMENT = 30.0
INTERVALLE_PURGE = 3600.0


class Worker:
    def __init__(self, parallelisme: int):
        self.parallelisme = max(1, parallelisme)
        self.arret = threading.Event()
        self._en_cours: set[str] = set()
        self._verrou = threading.Lock()

    def _boucle(self) -> None:
        while not self.arret.is_set():
            try:
                tache_id = taches.reserver()
            except OperationalError:
                logger.exception("Base de données injoignable : nouvel essai dans 5 s")
                self.arret.wait(5)
                continue
            if tache_id is None:
                self.arret.wait(ATTENTE_FILE_VIDE)
                continue
            with self._verrou:
                self._en_cours.add(tache_id)
            try:
                taches.executer(tache_id)
            except Exception:  # noqa: BLE001 - le fil ne doit jamais mourir
                logger.exception("Exécution de la tâche %s impossible", tache_id)
            finally:
                with self._verrou:
                    self._en_cours.discard(tache_id)

    def _entretien(self) -> None:
        derniere_purge = 0.0
        while not self.arret.is_set():
            try:
                with self._verrou:
                    en_cours = list(self._en_cours)
                taches.signaler_vie(en_cours)
                taches.recuperer_interrompues()
                if time.monotonic() - derniere_purge > INTERVALLE_PURGE:
                    purgees = taches.purger()
                    if purgees:
                        logger.info("%d tâche(s) ancienne(s) purgée(s)", purgees)
                    derniere_purge = time.monotonic()
                FICHIER_SANTE.touch()
            except Exception:  # noqa: BLE001
                logger.exception("Entretien de la file impossible")
            self.arret.wait(INTERVALLE_BATTEMENT)

    def lancer(self) -> None:
        if taches.mode_execution() != "file":
            raise SystemExit("Le worker exige PostgreSQL (TACHES_EXECUTION=file).")
        FICHIER_SANTE.touch()
        fils = [threading.Thread(target=self._boucle, name=f"tache-{i}") for i in range(self.parallelisme)]
        fils.append(threading.Thread(target=self._entretien, name="entretien", daemon=True))
        for f in fils:
            f.start()
        logger.info("Worker démarré : %d tâche(s) en parallèle", self.parallelisme)
        for f in fils[:-1]:
            f.join()
        logger.info("Worker arrêté")


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s : %(message)s")
    from app.observabilite import initialiser_bugsink

    initialiser_bugsink("worker")
    if settings.METRIQUES_PORT_WORKER:
        from prometheus_client import start_http_server

        # Compteurs du worker (calculs en lot : moteur, bulletins). L'état de
        # la file est déjà publié par l'API.
        start_http_server(settings.METRIQUES_PORT_WORKER)
        logger.info("Métriques du worker sur le port %d", settings.METRIQUES_PORT_WORKER)
    worker = Worker(settings.TACHES_PARALLELISME)

    def arreter(signum, _frame):
        logger.info("Signal %s reçu : fin des tâches en cours, puis arrêt", signal.Signals(signum).name)
        worker.arret.set()

    signal.signal(signal.SIGTERM, arreter)
    signal.signal(signal.SIGINT, arreter)
    worker.lancer()


if __name__ == "__main__":
    main()
