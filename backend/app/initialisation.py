"""Initialisation de la base : référentiels de paie.

Opérations idempotentes, qui n'écrasent jamais une valeur saisie par un
administrateur. Exécutées **une fois** au démarrage du conteneur, après les
migrations (`docker-entrypoint.sh` : `python -m app.initialisation`), et non à
l'import de l'application : chaque processus de l'API (ou du worker) les
rejouerait sinon, en concurrence.

En développement (`uvicorn app.main:app --reload`), l'API les lance à son
démarrage tant que `INITIALISATION_AU_DEMARRAGE` vaut vrai (défaut) ; avec
SQLite, elle crée aussi les tables depuis les modèles.
"""
import logging

from app.config import settings
from app.database import Base, SessionLocal, engine
from app.database_seeder import seed_database

logger = logging.getLogger("app.initialisation")


def initialiser() -> None:
    if settings.DATABASE_URL.startswith("sqlite"):
        Base.metadata.create_all(bind=engine)

    with SessionLocal() as db:
        try:
            seed_database(db)
        except Exception:  # pragma: no cover - le démarrage ne doit pas échouer
            db.rollback()
            logger.exception("Échec du peuplement des référentiels de paie (migrations appliquées ?)")


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s : %(message)s")
    initialiser()
    logger.info("Base initialisée.")
