"""Configuration de l'application.

Les valeurs sensibles proviennent exclusivement de l'environnement : aucun
secret n'est écrit dans le code. Une validation refuse les valeurs publiques
connues, afin qu'un déploiement ne puisse pas partir avec une clé de signature
que tout le monde peut lire.
"""
from typing import List, Optional

from pydantic import AliasChoices, Field, field_validator
from pydantic_settings import BaseSettings

#: Valeurs de démonstration publiées dans des documentations ou des dépôts.
#: Les utiliser comme clé de signature HS256 permet à quiconque de forger un
#: jeton pour n'importe quel compte, administrateur compris.
SECRETS_PUBLICS = frozenset({
    "your-super-secret-jwt-token-with-at-least-32-characters-long",
    "super-secret-jwt-token-with-at-least-32-characters-long",
    "your-anon-key",
    "changeme",
    "change-me",
    "secret",
    "test",
})


class Settings(BaseSettings):
    # Base de données (SQLite par défaut pour le développement)
    DATABASE_URL: str = "sqlite:///./paie.db"
    #: Connexions SQLAlchemy par processus (API, worker). Avec le PostgreSQL
    #: mutualisé de la Console, les réduire et/ou passer par un pooler
    #: (PgBouncer) pour ne pas saturer `max_connections`.
    DB_POOL_SIZE: int = 10
    DB_MAX_OVERFLOW: int = 20

    # Jetons de session — AUCUNE valeur par défaut : à fournir via
    # l'environnement. JWT_SECRET est la clé de signature HS256 : sa fuite
    # permet de forger un jeton pour n'importe quel compte. L'ancien nom
    # SUPABASE_JWT_SECRET reste accepté le temps de la migration.
    JWT_SECRET: str = Field(default="", validation_alias=AliasChoices("JWT_SECRET", "SUPABASE_JWT_SECRET"))
    SECRET_KEY: str = ""
    ALGORITHM: str = "HS256"

    #: Jeton d'accès (JWT) : courte durée, renouvelé par le jeton de rafraîchissement.
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 15
    #: Jeton de rafraîchissement (opaque, stocké dans Redis, renouvelé à chaque
    #: usage) : durée d'inactivité maximale avant reconnexion.
    REFRESH_TOKEN_EXPIRE_DAYS: int = 30
    #: Délai pendant lequel un jeton de rafraîchissement déjà échangé reste
    #: accepté (onglets qui se renouvellent en même temps). Au-delà, sa
    #: présentation est traitée comme un vol et ferme la session.
    REFRESH_REUSE_GRACE_SECONDS: int = 30
    #: Cookie httpOnly portant le jeton de rafraîchissement.
    REFRESH_COOKIE_NAME: str = "payohada_refresh"
    REFRESH_COOKIE_PATH: str = "/api/v1/auth"
    #: À laisser à vrai : les navigateurs acceptent un cookie Secure sur
    #: http://localhost. Ne le désactiver que pour un hôte de test en HTTP.
    REFRESH_COOKIE_SECURE: bool = True

    # Redis : sessions (jetons de rafraîchissement, révocations) et limiteurs
    # de débit partagés entre les instances. Vide : stockage en mémoire, réservé
    # au développement et aux tests (une seule instance, perdu au redémarrage).
    REDIS_URL: str = ""
    #: Préfixe des clés Redis. Vide : dérivé du nom de la base PostgreSQL
    #: (`payohada:<base>:`), pour que plusieurs cabinets partageant le même
    #: Redis n'écrasent pas leurs sessions ni leurs compteurs de débit.
    REDIS_PREFIXE: str = ""

    # Moteur de calcul de paie (sidecar Go, gRPC). Réseau interne uniquement :
    # le moteur n'est jamais exposé publiquement.
    MOTEUR_PAIE_ADDR: str = "localhost:50051"
    #: Délai maximal d'un appel au moteur, en secondes.
    MOTEUR_PAIE_TIMEOUT: float = 10.0

    #: Référentiels de paie et sous-domaines initialisés au démarrage de l'API.
    #: Faux en conteneur : docker-entrypoint.sh le fait une fois, avant de
    #: lancer les processus de l'API.
    INITIALISATION_AU_DEMARRAGE: bool = True

    # Tâches de fond (calcul en lot, envois d'e-mails, PDF groupés, imports).
    #: « file » : la tâche est enregistrée et exécutée par le worker
    #: (`python -m app.taches.worker`, PostgreSQL requis). « immediate » :
    #: exécutée dans la requête (développement SQLite, tests). Vide : « file »
    #: avec PostgreSQL, « immediate » sinon.
    TACHES_EXECUTION: str = ""
    #: Tâches exécutées en parallèle par un worker.
    TACHES_PARALLELISME: int = 2
    #: Durée de conservation des tâches terminées et de leurs fichiers, en jours.
    TACHES_RETENTION_JOURS: int = 7

    # App
    APP_NAME: str = "Logiciel de Paie"
    APP_VERSION: str = "1.0.0"
    DEBUG: bool = False

    # Journalisation des erreurs (facultatif : aucun DSN en dur dans le code)
    BUGSINK_DSN: Optional[str] = None
    #: Étiquette d'environnement jointe aux événements (production, staging…).
    BUGSINK_ENVIRONMENT: str = "production"
    #: Échantillonnage des traces de performance.
    #: Bugsink ne collecte que les erreurs : il répond un en-tête
    #: `x-sentry-rate-limits` pour les transactions et les écarte. Les laisser
    #: activées consomme ce quota et retarde les erreurs, d'où la valeur par
    #: défaut à 0. Ne l'augmenter que face à un Sentry complet.
    BUGSINK_TRACES_SAMPLE_RATE: float = 0.0

    # Observabilité
    #: Nom de l'instance (cabinet) joint aux erreurs et aux métriques. Vide :
    #: nom de la base de données, propre à chaque cabinet.
    INSTANCE_NOM: str = ""
    #: Version déployée (ex. sha git injecté par la CI) ; vide : APP_VERSION.
    VERSION_DEPLOYEE: str = ""
    #: Port HTTP des métriques Prometheus du worker (vide : non exposées).
    #: L'API, elle, les sert sur /api/v1/internal/metriques.
    METRIQUES_PORT_WORKER: Optional[int] = None

    # CORS : origines séparées par des virgules. En production, renseigner
    # explicitement le domaine du frontend (jamais "*" avec credentials).
    CORS_ORIGINS: str = "http://localhost:3000,http://127.0.0.1:3000"

    # Anti brute-force sur l'authentification
    LOGIN_MAX_ATTEMPTS: int = 10
    LOGIN_WINDOW_SECONDS: int = 300

    # Réinitialisation de mot de passe
    #: Durée de validité d'un lien de réinitialisation.
    PASSWORD_RESET_EXPIRE_MINUTES: int = 30
    #: URL publique du frontend, utilisée pour construire le lien envoyé par
    #: email (ex. https://app.payohada.cloud).
    FRONTEND_BASE_URL: str = "http://localhost:3000"
    #: Domaines de base du cloisonnement par cabinet, séparés par des virgules
    #: (ex. « payohada.cloud »). Vide : cloisonnement désactivé. Le cabinet
    #: `cabinet-x` est alors servi sur cabinet-x.payohada.cloud, le domaine nu
    #: (et app./www.) étant réservé à l'administrateur plateforme.
    DOMAINES_PLATEFORME: str = ""

    # Téléversement de documents
    MAX_UPLOAD_SIZE_BYTES: int = 10 * 1024 * 1024  # 10 Mo
    ALLOWED_UPLOAD_EXTENSIONS: str = ".pdf,.png,.jpg,.jpeg,.webp,.doc,.docx,.xls,.xlsx,.txt,.csv"

    # Stockage des fichiers (pièces jointes RH, fichiers d'import).
    #: Point d'accès S3 externe (RustFS mutualisé géré par la Console).
    #: Vide : fichiers écrits sur disque dans STOCKAGE_DOSSIER_LOCAL
    #: (développement, tests).
    S3_ENDPOINT: str = ""
    S3_ACCESS_KEY: Optional[str] = None
    S3_SECRET_KEY: Optional[str] = None
    S3_BUCKET: str = "payohada-documents"
    S3_REGION: str = "us-east-1"
    STOCKAGE_DOSSIER_LOCAL: str = "uploads"

    # SMTP Configuration
    SMTP_HOST: str = ""
    SMTP_PORT: int = 1025
    SMTP_USER: Optional[str] = None
    SMTP_PASSWORD: Optional[str] = None
    SMTP_SECURE: bool = False
    #: Délai maximal des opérations SMTP (l'envoi est synchrone dans la requête :
    #: sans timeout, un serveur muet immobiliserait un worker FastAPI).
    SMTP_TIMEOUT: int = 20
    EMAIL_FROM: str = "noreply@payohada.com"
    EMAIL_FROM_NAME: str = "payohada Paie"

    #: Assistant (chatbot) : webhook n8n appelé par l'API, jamais par le
    #: navigateur. Vide : assistant indisponible.
    ASSISTANT_WEBHOOK_URL: str = ""
    #: Secret facultatif envoyé à n8n dans l'en-tête `X-Payohada-Secret`
    #: (authentification « Header Auth » du nœud Webhook).
    ASSISTANT_WEBHOOK_SECRET: str = ""
    ASSISTANT_TIMEOUT: int = 60
    ASSISTANT_MESSAGES_PAR_MINUTE: int = 10
    ASSISTANT_MESSAGES_PAR_JOUR: int = 200

    #: Clé partagée avec la Console : protège les routes `/api/v1/internal/*`
    #: (en-tête `X-Service-Key`). Vide : ces routes sont désactivées (404).
    INTERNAL_SERVICE_KEY: str = ""

    @field_validator("JWT_SECRET", "SECRET_KEY", "INTERNAL_SERVICE_KEY")
    @classmethod
    def _refuser_secret_public(cls, valeur: Optional[str], info) -> Optional[str]:
        """Refuse une clé de signature publique ou triviale.

        Le contrôle porte sur la valeur exacte : il ne rejette pas les secrets
        courts utilisés par les tests, mais interdit ceux qui sont publiés dans
        des documentations ou dans des dépôts d'exemple.
        """
        if valeur and valeur.strip().lower() in SECRETS_PUBLICS:
            raise ValueError(
                f"{info.field_name} contient une valeur publique connue. "
                "Elle permet à n'importe qui de forger un jeton valide pour "
                "n'importe quel compte. Générez une valeur aléatoire d'au moins "
                "32 caractères (ex. `openssl rand -hex 32`)."
            )
        return valeur

    @property
    def cors_origins(self) -> List[str]:
        return [origin.strip() for origin in self.CORS_ORIGINS.split(",") if origin.strip()]

    @property
    def allowed_upload_extensions(self) -> set:
        return {
            ext.strip().lower()
            for ext in self.ALLOWED_UPLOAD_EXTENSIONS.split(",")
            if ext.strip()
        }

    class Config:
        env_file = ".env"
        extra = "ignore"


settings = Settings()
