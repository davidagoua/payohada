import logging
import os
from contextlib import asynccontextmanager

from fastapi import APIRouter, FastAPI, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.exc import IntegrityError

from app.config import settings
from app.moteur import MoteurIndisponible
from app.services.stockage import StockageIndisponible
from app.routers import (
    auth, dossiers, etablissements, salaries, contrats, variables, bulletins,
    constantes, plan_paie, reclamations, secteurs, salaries_hr, departements,
    import_export_excel, calculs_ci, editions, demandes, admin, imports, platform,
    modes_paiement, declarations_cnps, declarations_annuelles, sante, taches,
)
from app.initialisation import initialiser
from app.routers import assistant, internal
from app.services.audit import MiddlewareAudit

logger = logging.getLogger("app")

# Initialisation Sentry/Bugsink (uniquement si un DSN est configuré)
if settings.BUGSINK_DSN:
    import sentry_sdk
    from sentry_sdk.integrations.fastapi import FastApiIntegration

    sentry_sdk.init(
        dsn=settings.BUGSINK_DSN,
        integrations=[FastApiIntegration()],
        environment=settings.BUGSINK_ENVIRONMENT,
        # Bugsink est un collecteur d'erreurs : les transactions de performance
        # y sont limitées (en-tête x-sentry-rate-limits) et consomment le quota
        # au détriment des erreurs. Désactivées par défaut.
        traces_sample_rate=settings.BUGSINK_TRACES_SAMPLE_RATE,
    )

if not settings.REDIS_URL and not settings.DEBUG:
    logger.warning(
        "REDIS_URL absent : sessions et limiteurs de débit tenus en mémoire. "
        "Acceptable pour une instance unique ; les sessions sont perdues au redémarrage."
    )

@asynccontextmanager
async def cycle_de_vie(_app: FastAPI):
    # En conteneur, l'initialisation est faite une seule fois par
    # docker-entrypoint.sh (INITIALISATION_AU_DEMARRAGE=false) : pas par
    # chacun des processus de l'API.
    if settings.INITIALISATION_AU_DEMARRAGE:
        await run_in_threadpool(initialiser)
    yield


app = FastAPI(
    lifespan=cycle_de_vie,
    title=settings.APP_NAME,
    version=settings.APP_VERSION,
    debug=settings.DEBUG,
    docs_url="/api/v1/docs" if settings.DEBUG else None,
    redoc_url="/api/v1/redoc" if settings.DEBUG else None,
)

# CORS : origines explicites uniquement. `allow_origins=["*"]` combiné à
# `allow_credentials=True` est interdit par la spécification CORS et ouvre
# l'API à n'importe quel site.
# Adresse du client pour le journal d'audit.
app.add_middleware(MiddlewareAudit)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "Accept", "Origin"],
)


@app.exception_handler(IntegrityError)
async def integrity_exception_handler(request: Request, exc: IntegrityError):
    logger.error("Database IntegrityError: %s", str(exc))
    detail = "Cette ressource existe déjà (violation de contrainte d'unicité)."
    err_str = str(exc).lower()
    if "key (code)=" in err_str or "unique constraint" in err_str:
        detail = "Ce code ou identifiant unique est déjà utilisé."
    elif "key (email)=" in err_str:
        detail = "Cette adresse email est déjà utilisée."
    elif "key (matricule)=" in err_str:
        detail = "Ce matricule est déjà utilisé."

    return JSONResponse(status_code=400, content={"detail": detail})


@app.exception_handler(MoteurIndisponible)
async def moteur_indisponible_handler(request: Request, exc: MoteurIndisponible):
    logger.error("Moteur de paie indisponible : %s", exc)
    return JSONResponse(
        status_code=503,
        content={"detail": "Le moteur de calcul de paie est momentanément indisponible. Réessayez dans un instant."},
    )


@app.exception_handler(StockageIndisponible)
async def stockage_indisponible_handler(request: Request, exc: StockageIndisponible):
    logger.error("Stockage des sessions (Redis) indisponible : %s", exc)
    return JSONResponse(
        status_code=503,
        content={"detail": "Le service d'authentification est momentanément indisponible. Réessayez dans un instant."},
    )


@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception):
    logger.exception("Global unhandled exception:")
    if settings.BUGSINK_DSN:
        import sentry_sdk
        sentry_sdk.capture_exception(exc)
    # Le message du backend ne doit pas aller textuellement au frontend
    return JSONResponse(
        status_code=500,
        content={"detail": "Une erreur interne du serveur est survenue. L'incident a été enregistré."}
    )


api_router = APIRouter(prefix="/api/v1")

api_router.include_router(auth.router)
api_router.include_router(dossiers.router)
api_router.include_router(etablissements.router)
api_router.include_router(salaries.router)
api_router.include_router(contrats.router)
api_router.include_router(variables.router)
api_router.include_router(variables.dossier_variables_router)
api_router.include_router(bulletins.router)
api_router.include_router(constantes.router)
api_router.include_router(plan_paie.router)
api_router.include_router(reclamations.router)
api_router.include_router(secteurs.router)
api_router.include_router(salaries_hr.router)
api_router.include_router(departements.router)
api_router.include_router(import_export_excel.router)
api_router.include_router(calculs_ci.router)
api_router.include_router(editions.router)
api_router.include_router(demandes.router)
api_router.include_router(admin.router)
api_router.include_router(imports.router)
api_router.include_router(platform.router)
api_router.include_router(modes_paiement.router)
api_router.include_router(declarations_cnps.router)
api_router.include_router(declarations_annuelles.router)
api_router.include_router(sante.router)
api_router.include_router(taches.router)
api_router.include_router(assistant.router)
api_router.include_router(internal.router)

app.include_router(api_router)

# NOTE : le routeur d'authentification n'est plus monté une seconde fois à la
# racine (« /auth/... ») : cela dupliquait inutilement la surface d'API.

# Les fichiers des cabinets (pièces jointes RH, imports) sont dans le stockage
# objet S3 externe (voir app/services/fichiers.py) et servis uniquement par
# GET /api/v1/salaries/documents/{filename}, qui applique le contrôle de portée.

# Documentation statique optionnelle (présente uniquement si le dossier existe)
_frontend_dir = "./frontend"
if os.path.isdir(_frontend_dir):
    app.frontend("/api/documentation", directory=_frontend_dir)
