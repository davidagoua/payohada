# 📖 Documentation — PayOHADA Paie

##  Vue d'ensemble
**PayOHADA** est une solution moderne de gestion de la paie et des ressources humaines conforme aux normes juridiques, fiscales et sociales de l'espace **OHADA** (notamment la Côte d'Ivoire et les pays de la zone UEMOA). La solution repose sur un backend **FastAPI (Python)** avec base de données relationnelle (PostgreSQL / SQLite) et un frontend **Nuxt 4 / Vue 3** propulsé par TailwindCSS et les composants **PrimeVue 4** (thème `app/theme/payohada.ts`).

> 📘 **Manuel utilisateur par rôle** : [manuel-utilisation-payohada.pdf](docs/manuel-utilisation-payohada.pdf) — version 1.6, 38 pages, guides Cabinet, Entreprise et Salarié (source DOCX et générateur dans [`docs/manuel/`](docs/manuel/)).

##  Démarrage rapide

### Prérequis
- Python 3.10+
- Bun (`bun --version`) ou Node.js 18+
- PostgreSQL (mutualisé, fourni par la Console) ou SQLite en développement

### Lancement du Backend
```bash
cd backend
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
alembic upgrade head     # Schéma PostgreSQL (avec SQLite : tables créées au démarrage)
uvicorn app.main:app --reload --port 8000
```

> Les constantes de paie (SMIG, plafonds et taux CNPS, CMU, RICF) et le plan de
> paie sont insérés **automatiquement et de façon idempotente** au démarrage :
> une valeur modifiée par la Console n'est jamais écrasée. Le propriétaire du
> cabinet est créé par la Console (`POST /api/v1/internal/proprietaire`) ; en
> développement, `python set_password.py` fixe le mot de passe d'un compte.

### Tests

```bash
cd backend
python -m unittest discover -s tests -t . -v      # SQLite, rapide
# Comme en CI et en production : PostgreSQL, schéma construit par Alembic
DATABASE_URL_TESTS=postgresql://payohada:…@localhost:5432/payohada_tests \
  python -m unittest discover -s tests -t . -v
```

La suite couvre le moteur de paie (CNPS, ITS, RICF, heures supplémentaires,
absences, prêts, mode net→brut, idempotence) et le contrôle d'accès de l'API
(isolation multi-tenant, rôles, pièces jointes, anti brute-force).

> Architecture (moteur de paie Go, Redis, sessions) : voir `docs/architecture.md`.
> Bascule depuis Supabase : voir `docs/migration-supabase.md`.

##  Migrations de base de données

Le schéma PostgreSQL est géré par **Alembic** (`backend/alembic/`). Les modèles
SQLAlchemy (`app/models/models.py`) décrivent le schéma ; chaque évolution est
une révision versionnée.

| Révision | Contenu |
|---|---|
| `0001_reference` | Ancien `schema.sql`, figé (`alembic/versions/sql/0001_reference.sql`). Base vide : exécuté en entier. Base créée avant Alembic : seule sa section idempotente est rejouée. |
| `0002_alignement` | Noms d'index, index redondants, horodatages obligatoires : après elle, base et modèles concordent exactement. |
| `0003_taches` | File des tâches de fond (`taches`). |
| `0004_journal_audit` | Journal d'audit (`journal_audit`). |
| `0005_montants_exacts` | 55 colonnes de montants de `double precision` à `NUMERIC(14,2)` (`NUMERIC(16,4)` pour le taux horaire et les bases de ligne, qui portent aussi des heures ou des jours). **Refuse de migrer** si une seule valeur changerait (voir ci-dessous). |

**Avant de déployer 0005**, vérifier la base de production, en lecture seule :

```bash
cd backend && DATABASE_URL=postgresql://… python verifier_montants.py
```

Code 0 : la conversion ne modifiera aucune valeur (le bruit binaire des
`double`, comme `1234.5600000000002`, n'est pas un écart). Code 1 : liste des
colonnes dont des valeurs ont plus de décimales que l'échelle cible ou la
dépassent ; les corriger (ou élargir l'échelle dans la migration) avant de
migrer. La migration refait ce contrôle, puis recompare nombre et somme de
chaque colonne après conversion.

### Appliquer les migrations

```bash
cd backend
alembic upgrade head          # sur DATABASE_URL
alembic current               # révision de la base
alembic check                 # écart entre les modèles et la base ? (doit être vide)
```

En Docker, `docker-entrypoint.sh` lance `./migrer.sh` (`alembic upgrade head`)
avant l'API. Un verrou PostgreSQL empêche deux instances de migrer en même
temps.

**PostgreSQL mutualisé (Console).** L'instance y tourne sous un rôle limité au
DML, qui ne peut ni créer de table ni lire `alembic_version` : les migrations
au démarrage échoueraient. La Console lance alors `./migrer.sh` en tâche
ponctuelle avec `DATABASE_URL_MIGRATION` (rôle propriétaire du schéma), avant
de démarrer l'API avec `MIGRATIONS_AU_DEMARRAGE=non` :

```bash
docker compose run --rm -e DATABASE_URL_MIGRATION=postgresql://cab_x_mig:…@hote/cabinet_x backendv1 ./migrer.sh
```

L'initialisation des référentiels (`python -m app.initialisation`) reste au
démarrage : elle n'écrit que des données (DML). Une base de
production existante (créée par `schema.sql`, sans table `alembic_version`) est
prise en charge au premier démarrage, sans manipulation.

### Faire évoluer le schéma

1. Modifier les modèles.
2. Générer la révision, puis **la relire** (renommages, données à reprendre,
   valeurs par défaut des colonnes `NOT NULL` ajoutées à une table remplie) :
   ```bash
   alembic revision --autogenerate -m "ajout de la colonne X"
   ```
3. `alembic upgrade head` sur une base locale, puis la suite de tests sur
   PostgreSQL. `tests/test_migrations.py` échoue si un modèle a changé sans
   migration.

Ne jamais modifier une révision déjà déployée : en ajouter une nouvelle.

### Lancement du Frontend
```bash
cd frontend
bun install
bun run dev              # Lance le serveur sur http://localhost:3000
```

### Types de l'API (frontend)

Les types TypeScript des réponses et requêtes de l'API sont **générés** depuis
son schéma OpenAPI, versionné dans `frontend/openapi.json` :

```bash
python backend/exporter_openapi.py   # après toute modification de l'API
cd frontend && bun run types:api     # régénère app/types/api.d.ts
```

Dans le code : `import type { Schema } from '~/types/schemas'` puis
`Schema<'TacheOut'>`. Ne jamais modifier `api.d.ts` à la main. La CI échoue si
l'un des deux fichiers n'est pas à jour, et lance le contrôle des types
(`bun run typecheck`).

##  Configuration

### Variables d'environnement Backend (`backend/.env`)
- `DATABASE_URL` : URL libpq de la **base du cabinet** dans le PostgreSQL mutualisé (`postgresql://...`) ou SQLite en développement (`sqlite:///./paie.db`). Chaque cabinet a sa propre base.
- `DB_POOL_SIZE`, `DB_MAX_OVERFLOW` : connexions SQLAlchemy par processus (2 + 3 par défaut en conteneur) ; à réduire ou compléter par un pooler (PgBouncer) avec un PostgreSQL mutualisé.
- `JWT_SECRET` : clé HS256 de signature des jetons d'accès (l'ancien nom `SUPABASE_JWT_SECRET` est encore lu).
- `INTERNAL_SERVICE_KEY` : clé partagée avec la Console pour les routes `/api/v1/internal/*` (vide : désactivées).
- `MIGRATIONS_AU_DEMARRAGE` : `non` quand les migrations sont lancées à part (`./migrer.sh` avec `DATABASE_URL_MIGRATION`), voir « Migrations ».
- `REDIS_URL` : Redis mutualisé des sessions, révocations et limiteurs de débit (vide : stockage en mémoire, développement uniquement).
- `REDIS_PREFIXE` : préfixe des clés Redis pour isoler le cabinet ; vide = dérivé du nom de la base (`payohada:<base>:`).
- `MOTEUR_PAIE_ADDR`, `MOTEUR_PAIE_TIMEOUT` : adresse et délai du moteur de paie (sidecar Go, gRPC).
- `S3_ENDPOINT`, `S3_ACCESS_KEY`, `S3_SECRET_KEY`, `S3_BUCKET`, `S3_REGION` : stockage S3 externe mutualisé géré par la Console (RustFS). Sans `S3_ENDPOINT`, les fichiers vont sur disque dans `STOCKAGE_DOSSIER_LOCAL` (développement uniquement).
- `ACCESS_TOKEN_EXPIRE_MINUTES`, `REFRESH_TOKEN_EXPIRE_DAYS`, `REFRESH_COOKIE_SECURE` : durées de session et cookie de rafraîchissement.
- `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD` : Configuration d'envoi d'emails.
- `CORS_ORIGINS` : origines autorisées, séparées par des virgules (obligatoire en production).
- `DEBUG` : `false` en production (désactive `/api/v1/docs` et le détail des erreurs).
- `LOGIN_MAX_ATTEMPTS` / `LOGIN_WINDOW_SECONDS` : quota anti brute-force sur la connexion.
- `MAX_UPLOAD_SIZE_BYTES` / `ALLOWED_UPLOAD_EXTENSIONS` : limites des pièces jointes.
- `BUGSINK_DSN` : facultatif ; si vide, la télémétrie d'erreurs est désactivée.
- `TACHES_EXECUTION` (`file` | `immediate`), `TACHES_PARALLELISME`, `TACHES_RETENTION_JOURS` : tâches de fond (voir `docs/architecture.md`). Vide : `file` avec PostgreSQL (service `worker`), `immediate` avec SQLite.
- `WEB_CONCURRENCY` : processus de l'API en conteneur (2 par défaut ; 1 sans Redis).

### Configuration du parcours « mot de passe oublié »

```bash
# URL publique du frontend : sert à construire le lien envoyé par email
FRONTEND_BASE_URL=https://app.payohada.ci
# Durée de validité d'un lien (minutes)
PASSWORD_RESET_EXPIRE_MINUTES=30
```

Le lien envoyé est de la forme
`{FRONTEND_BASE_URL}/reset-password?token=…`. Si `FRONTEND_BASE_URL` est absent
ou faux, l'email part mais le lien ne mène nulle part.

### Configuration de l'envoi d'emails (SMTP)

L'envoi des bulletins utilise `backend/app/services/email.py`. Deux modes sont
supportés :

| Mode | `SMTP_SECURE` | Port typique | Comportement |
|---|---|---|---|
| **SSL implicite** | `true` | `465` | Connexion chiffrée dès l'ouverture (`SMTP_SSL`) |
| **STARTTLS** | `false` | `587` | Connexion en clair puis négociation TLS |

Exemple validé avec Hostinger :

```bash
SMTP_HOST=smtp.hostinger.com
SMTP_PORT=465
SMTP_USER=support@payohada.com
SMTP_PASSWORD=<mot-de-passe-de-la-boite>
SMTP_SECURE=true
SMTP_TIMEOUT=20
EMAIL_FROM=support@payohada.com
EMAIL_FROM_NAME=payohada Paie   # nom affiché chez le destinataire (espaces conseillés)
```

Points d'attention :

- **`SMTP_TIMEOUT`** (défaut 20 s) : l'envoi est synchrone dans la requête HTTP.
  Sans timeout, un serveur SMTP qui ne répond pas immobiliserait un worker
  FastAPI indéfiniment.
- `SMTP_USER` et `SMTP_PASSWORD` doivent correspondre à la **boîte** utilisée
  comme expéditeur, sinon le serveur renvoie `535` et l'API répond
  « Authentification SMTP refusée ».
- L'authentification `SMTPAuthenticationError` **n'expose jamais le mot de passe**
  dans la réponse HTTP ni dans les journaux.
- Sur un serveur de développement sans TLS (MailHog, Mailpit), `SMTP_SECURE=false`
  et l'absence de STARTTLS sont tolérées : l'envoi se poursuit en clair et
  l'événement est journalisé en niveau `INFO`.
- **Vérification rapide** : `POST /api/v1/bulletins/{id}/envoyer-employe`
  renvoie `500` avec un motif exploitable si la configuration est incorrecte.

### Variables d'environnement Frontend (`frontend/.env`)
- `NUXT_PUBLIC_API_BASE` : URL de base de l'API, **préfixe `/api/v1` inclus**
  (ex: `http://localhost:8000/api/v1`).
- `NUXT_PUBLIC_BUGSINK_DSN` : facultatif (télémétrie d'erreurs).
- Assistant (chatbot) : `ASSISTANT_WEBHOOK_URL` côté **backend** (facultatif ; vide = assistant masqué). Le navigateur appelle `/api/v1/assistant/messages` ; l'API vérifie la session, applique un quota par compte (`ASSISTANT_MESSAGES_PAR_MINUTE`, `ASSISTANT_MESSAGES_PAR_JOUR`) et relaie le flux de n8n. L'URL du webhook n'est plus publiée dans le frontend ; protéger le webhook avec `ASSISTANT_WEBHOOK_SECRET` (en-tête `X-Payohada-Secret`, « Header Auth » dans n8n).

> ⚠️ **Sécurité** : les secrets de ce projet ont été exposés dans l'historique
> Git. La rotation est décrite dans [`SECURITY.md`](SECURITY.md) et doit être
> effectuée avant toute mise en production.

---

##  Fonctionnalités

### 1. Architecture à 3 Plateformes Distinctes

Le système est cloisonné en trois espaces dédiés avec contrôles d'accès stricts (RBAC) basés sur le champ `role` (`cabinet`, `client`, `salarie`) :

####  Plateforme Cabinet (Expertise Comptable / Gestionnaire de Paie)
- **Rôles** : `cabinet` (propriétaire ou co-administrateur du cabinet), `gestionnaire_paie` (sociétés affectées) et administrateurs plateforme.
- **Accès** : `/dossiers`, `/simulation`, `/admin/reclamations` et `/admin` (administration du cabinet ; constantes et plan de paie réservés à l'administrateur plateforme).
- **Fonctionnalités** :
  - Supervision et administration multi-dossiers (création, modification, archivage).
  - Gestion des comptes d'accès pour les entreprises clientes (`POST /dossiers/{id}/comptes-clients`).
  - Configuration globale de la paie : Constantes (SMIG, plafonds CNPS, CMU, barèmes fiscaux), Plan de paie, Secteurs et grilles conventionnelles.
  - Suivi des variables saisies et transmises par les clients pour chaque mois.
  - Calcul individuel et **calcul en lot** des bulletins pour toute l'entreprise (`POST /dossiers/{id}/bulletins/calculer-lot`).
  - Validation et clôture des périodes de paie.
  - Traitement des réclamations déposées par les salariés (réponse, statut `traite` ou `rejete`).
  - **Administration du cabinet** (`/admin/utilisateurs`) : inviter des collaborateurs, attribuer le rôle *administrateur du cabinet* ou *gestionnaire de paie*, activer/désactiver un compte. Le propriétaire (compte créé à l'inscription) est protégé : ni rétrogradé, ni désactivé.
  - **Consultation des référentiels globaux** : les constantes de paie et le plan comptable sont visibles depuis l'administration du cabinet, en **lecture seule** (boutons de création, modification et suppression masqués ; l'API refuse toute écriture). Leur modification reste réservée à l'administrateur plateforme.

####  Plateforme Client (Entreprise / Dossier)
- **Rôle** : `client` (rattaché à son entreprise via `dossier_id`).
- **Accès** : `/client`, `/client/variables`, `/client/bulletins`, `/client/salaries`, `/client/demandes`, `/client/reclamations`.
- **Fonctionnalités** :
  - **Tableau de bord Entreprise** : Indicateurs de la période active (Mois / Année), effectif, statut d'avancement du cycle de paie.
  - **Saisie des Variables de Paie du Mois** :
    - Grille collective interactive de tous les salariés avec ajout rapide d'éléments :
      * **Heures supplémentaires** (HS15, HS25, HS50, HS75, HS100) avec calcul des majorations.
      * **Congés & Absences** (Congés payés, maladie ordinaire, accident du travail, maternité, absence injustifiée, avec dates et nombre de jours/heures).
      * **Primes & Indemnités** (rendement, transport exceptionnel, panier, gratification, acomptes).
    - Téléchargement de la **Maquette Excel QPXL1501** pré-remplie avec le personnel de l'entreprise.
    - Réimportation directe du fichier Excel complété.
    - **Bouton officiel de transmission au cabinet** (`POST .../transmettre`), marquant la période comme transmise et prête pour le calcul.
  - **Consultation des Bulletins de Paie Entreprise** :
    - Vue globale de la masse salariale brute, du total net à verser et des cotisations patronales.
    - Consultation détaillée et impression/téléchargement des bulletins calculés par le cabinet.
  - **Validation des demandes du personnel** (`/client/demandes`) : file unique pour les
    congés et les acomptes, filtrable par statut et par salarié. Valider un congé crée
    l'absence correspondante ; valider un acompte le fait retenir sur le bulletin du mois.
    Un refus est motivé et le salarié voit la réponse. C'est la seule autorité de décision :
    ni le cabinet ni le salarié ne peuvent trancher à sa place.
  - **Gestion de l'Effectif** : Annuaire des salariés de l'entreprise et détails des contrats.
  - **Suivi des Réclamations Salariés** : Vue sur toutes les demandes des salariés de l'entreprise et les retours du cabinet (lecture seule : le traitement est réservé au cabinet).

####  Plateforme Employé (Salarié)
- **Rôle** : `salarie` (rattaché à sa fiche salarié via `salarie_id`).
- **Accès** : `/salaries/bulletins`, `/salaries/conges`, `/salaries/acomptes`.
- **Fonctionnalités** :
  - Consultation chronologique de tous ses bulletins de paie.
  - Visualisation détaillée conforme (Salaire de base, sursalaire, primes, cotisations CNPS/CMU, impôts IBS/RICF, net à payer).
  - Impression et téléchargement individuel.
  - Suivi des compteurs de congés acquis, pris et restants.
  - **Demande de congés** : dates et motif, solde affiché (calculé par le serveur, le même que celui du bulletin), puis suivi de la décision de l'entreprise.
  - **Demande d'acompte** : montant et mois de paie ; une fois validée, l'avance est retenue sur le bulletin de ce mois.
  - **Dépôt de réclamations** : Formulaire pour contester une anomalie sur un bulletin ou un congé avec suivi en direct de la réponse du gestionnaire.
  - Modification sécurisée du mot de passe personnel.

---

##  API / Interfaces

### Authentification & Utilisateurs (`/api/v1/auth`)
- `GET /api/v1/auth/espace` : nom et type du cabinet de l'instance (`cabinet_nom`, `type_cabinet`), affichés sur la page de connexion ; `null` tant que la Console n'a pas créé le propriétaire.
- `GET /api/v1/auth/me` : Récupère le profil de l'utilisateur connecté avec son rôle (`cabinet`, `client`, `salarie`), son `dossier_id`, son `nom_dossier` et les métadonnées cabinet (`cabinet_nom`, `cabinet_telephone`, `cabinet_ville`).
- `POST /api/v1/auth/login` : Authentification locale (email + mot de passe) renvoyant le token JWT et les métadonnées de rôle et cabinet.
- `POST /api/v1/auth/change-password` : Modification du mot de passe.

### Mot de passe oublié (`/api/v1/auth`)
- `POST /api/v1/auth/forgot-password` : Envoie par email un lien de réinitialisation. La réponse est **toujours identique**, que l'adresse existe ou non, afin de ne pas permettre de découvrir les comptes enregistrés.
- `GET /api/v1/auth/reset-password/valider?token=…` : Vérifie un lien **avant** d'afficher le formulaire et retourne l'email masqué (`cd*****@gm***.com`).
- `POST /api/v1/auth/reset-password` : Définit le nouveau mot de passe à partir du jeton.

Parcours utilisateur :

```text
/login  →  « Mot de passe oublié ? »  →  /forgot-password  (saisie de l'email)
        →  email contenant /reset-password?token=…
        →  /reset-password  (vérification du lien, puis nouveau mot de passe)
        →  /login
```

Propriétés de sécurité :

| Propriété | Mise en œuvre |
|---|---|
| Jeton non stocké en clair | Seul le condensat SHA-256 est enregistré (`password_reset_tokens.token_hash`) |
| Durée limitée | `PASSWORD_RESET_EXPIRE_MINUTES` (défaut 30 minutes) |
| Usage unique | `used_at` renseigné à la consommation ; un rejeu répond 400 |
| Un seul lien actif | Une nouvelle demande invalide les jetons précédents |
| Pas d'énumération | Réponse et statut identiques pour une adresse inconnue ; un échec SMTP n'est pas révélé |
| Anti brute-force | 5 demandes / 15 min par compte, 20 / 15 min par IP, 20 / 15 min sur la consommation |
| Jeton invalide après changement | Un changement de mot de passe (profil ou réinitialisation) invalide tous les jetons en attente |
| Ménage | Les jetons expirés depuis plus de 7 jours sont purgés automatiquement |

> Le lien pointe vers `FRONTEND_BASE_URL` : cette variable **doit** être renseignée
> avec l'URL publique du frontend, sinon le lien reçu par email sera inutilisable.

### Dossiers & Comptes Clients (`/api/v1/dossiers`)
- `GET /api/v1/dossiers` : Liste les dossiers (filtrés par propriétaire pour le cabinet, ou restreint au dossier assigné pour le client).
- `POST /api/v1/dossiers` : Création d'un dossier client (réservé au cabinet).
- `GET /api/v1/dossiers/{id}/comptes-clients` : Liste les utilisateurs clients attachés à un dossier.
- `POST /api/v1/dossiers/{id}/comptes-clients` : Création par le cabinet d'un compte client d'accès à l'entreprise. Les identifiants (identifiant, mot de passe provisoire, lien de connexion) sont **envoyés par email** au client ; la réponse porte `email_envoye` / `email_message`, et `mot_de_passe_initial` quand un mot de passe a été généré, pour le cas où l'envoi échoue.
- `POST /api/v1/dossiers/{id}/comptes-clients/{user_id}/envoyer-acces` : Renvoie les identifiants d'un compte client (**cabinet propriétaire uniquement**). Le mot de passe n'étant stocké que haché, un nouveau mot de passe provisoire est généré — l'ancien cesse de fonctionner — puis envoyé ; il est aussi renvoyé dans la réponse (`mot_de_passe_provisoire`) au cas où le SMTP serait indisponible.

### Variables Collectives & Périodes (`/api/v1/dossiers/{id}`)
- `GET /api/v1/dossiers/{id}/periodes/{annee}/{mois}/statut` : État de la période (`saisie_en_cours`, `transmis`, `calcule`, `valide`).
- `POST /api/v1/dossiers/{id}/periodes/{annee}/{mois}/transmettre` : Action de transmission des variables saisies au cabinet.
- `PUT /api/v1/dossiers/{id}/periodes/{annee}/{mois}/statut` : Mise à jour du statut de la période par le cabinet.
- `GET /api/v1/dossiers/{id}/variables-mensuelles` : Grille consolidée des salariés avec heures sup, absences, primes et statut bulletin pour le mois.
- `GET /api/v1/dossiers/{id}/export-variables-excel` : Téléchargement de la matrice Excel QPXL1501 pré-remplie.
- `POST /api/v1/dossiers/{id}/import-variables-excel` : Importation de la matrice Excel pour peupler les variables.

### Bulletins de Paie (`/api/v1/bulletins` & `/api/v1/dossiers/{id}/bulletins`)
- `GET /api/v1/dossiers/{id}/bulletins` : Bulletins du dossier (cabinet propriétaire, client du dossier, salarié pour ses propres bulletins).
- `POST /api/v1/dossiers/{id}/bulletins/calculer-lot` : Calcul en masse des bulletins d'un dossier pour un mois. **Réservé au cabinet propriétaire.** Tâche de fond (202) : son résultat vaut `{ periode, total_contrats, total_calcules, total_erreurs, erreurs }`, les échecs par salarié y sont explicites.
- `POST /api/v1/bulletins/calculer-selection` : calcul des bulletins d'une sélection de contrats (`contrat_ids`, `mois`, `annee`, `commentaire`), mêmes droits que le calcul unitaire. Tâche de fond.
- `POST /api/v1/bulletins/envoyer-lot` : envoi de bulletins par e-mail (`bulletin_ids`, `destinataire` = `employe` | `gestionnaire`). Tâche de fond ; résultat `{ envoyes, total_erreurs, erreurs }`.
- `GET /api/v1/taches/{id}` : état d'une tâche de fond (`statut`, `progression`, `total`, `resultat` ou `erreur`) ; `GET /api/v1/taches/{id}/fichier` : fichier produit (PDF groupé) ; `GET /api/v1/taches` : dernières tâches de l'utilisateur.
- `GET /api/v1/salaries/me/bulletins` : Bulletins personnels du salarié connecté.
- `POST /api/v1/bulletins/calculer` : Calcul d'un bulletin individuel (cabinet).
- `PUT /api/v1/bulletins/{id}/valider` : Validation définitive d'un bulletin (cabinet).
- `PUT /api/v1/bulletins/{id}/invalider` : Réouverture d'un bulletin validé ; restaure les remboursements de prêts appliqués (cabinet).
- `DELETE /api/v1/bulletins/{id}` : Suppression d'un bulletin non validé (cabinet).

> **Intégrité** : un bulletin au statut `valide` ne peut pas être recalculé. Il
> faut d'abord l'invalider — ce qui rend le cycle *invalider → recalculer →
> valider* idempotent et empêche tout double remboursement de prêt.

### Pièces jointes RH
- `POST /api/v1/salaries/{id}/upload-document` : Téléversement (extensions en liste blanche, 10 Mo maximum, nom de fichier généré côté serveur).
- `GET /api/v1/salaries/documents/{fichier}` : Téléchargement **authentifié et contrôlé** (le dossier `/uploads` n'est plus exposé publiquement ; les fichiers sont dans le stockage objet S3 mutualisé géré par la Console, sous le préfixe du cabinet).

### Accès des salariés (`/api/v1/salaries/{id}`)
- `POST /api/v1/etablissements/{id}/salaries` et `PUT /api/v1/salaries/{id}` : la fiche porte l'email personnel. Dès qu'un compte d'accès est créé (création de la fiche avec email, ou email ajouté plus tard), ses identifiants partent par email. La réponse expose `acces_email_envoye` / `acces_email_message` et, à la création du compte seulement, `mot_de_passe_initial` — pour le cas où l'envoi échoue.
- `POST /api/v1/salaries/{id}/envoyer-acces` : Renvoie les identifiants (**cabinet uniquement**). Un nouveau mot de passe provisoire est généré — l'ancien cesse de fonctionner — puis envoyé ; il est aussi renvoyé dans la réponse (`mot_de_passe_provisoire`). 400 si la fiche n'a pas d'email ou si le compte est désactivé.

### Demandes du salarié (`/api/v1/demandes`)
Un circuit court : le salarié dépose, l'**entreprise** décide, la paie applique.

- `POST /api/v1/demandes/conges` : le salarié connecté dépose des congés (`date_debut`, `date_fin`, `motif`). 409 si une demande en attente ou validée couvre déjà ces dates.
- `GET /api/v1/demandes/conges` : les siennes pour un salarié, celles de son entreprise pour un compte client, celles de ses dossiers pour le cabinet.
- `GET /api/v1/demandes/conges/solde` : solde de congés du salarié connecté (acquis, pris, solde, ancienneté retenue). **Même calcul que le bulletin** : `app/services/conges.py`.
- `POST /api/v1/demandes/conges/{id}/valider` : **gestionnaire entreprise uniquement**. Crée l'absence « Congés payés » de `salaries_absences` (celle que consomme le moteur) et la référence dans `absence_id`. 409 si un bulletin de la période est déjà validé.
- `POST /api/v1/demandes/conges/{id}/refuser` : idem, avec un motif facultatif (`commentaire`) ; aucune absence n'est créée.
- `POST /api/v1/demandes/acomptes` : le salarié demande un acompte (`montant`, `mois`, `annee`, `motif`).
- `GET /api/v1/demandes/acomptes` : même portée que les congés.
- `POST /api/v1/demandes/acomptes/{id}/valider` : validation par l'entreprise ; le bulletin du mois retient alors le montant **sans ressaisie**. 409 si le bulletin est déjà validé.
- `POST /api/v1/demandes/acomptes/{id}/refuser` : refus motivé.

Une décision est définitive : une demande déjà traitée ne peut plus changer de statut (409).

### Réclamations (`/api/v1/reclamations`)
- `POST /api/v1/reclamations` : Création d'une réclamation par un salarié sur l'un de ses bulletins.
- `GET /api/v1/reclamations` : Liste des réclamations — les siennes pour un salarié, celles de son entreprise pour un compte client, celles de ses dossiers pour le cabinet.
- `PUT /api/v1/reclamations/{id}` : Réponse et traitement de la réclamation (**cabinet uniquement** ; un compte client ne peut pas traiter une réclamation).

### Calculateurs réglementaires CI (`/api/v1/contrats/{id}/...`)

Les six calculateurs issus du référentiel ivoirien sont exposés par l'API. Le
détail des règles et des sources est documenté dans
[`docs/REFERENTIEL_CALCULS_CI.md`](docs/REFERENTIEL_CALCULS_CI.md).

| Endpoint | Rôle |
|---|---|
| `POST /contrats/{id}/calculs/rupture` | Indemnité de licenciement ou de départ à la retraite (30/35/40 %, décret n° 2017-210) |
| `POST /contrats/{id}/calculs/deces` | Indemnité de décès + frais funéraires (3/4/6 × SMHC) |
| `POST /contrats/{id}/calculs/fin-cdd` | Indemnité de fin de CDD (3 %, art. 15.8) |
| `GET /contrats/{id}/calculs/gratification` | Gratification annuelle (75 % du SMHC, prorata 360 jours) |
| `GET /contrats/{id}/calculs/conges` | Droits à congés (2,2 j/mois) et indemnité, deux méthodes comparées |
| `POST /contrats/{id}/calculs/avantages-nature` | Simulation du barème DGI du 08/07/2024 |
| `GET/POST/DELETE /contrats/{id}/avantages-nature` | Saisie des avantages en nature d'un mois |
| `POST /contrats/{id}/solde-tout-compte/complet` | **Calcule et enregistre** le solde de tout compte selon le motif de fin |

Les endpoints `.../calculs/...` sont **sans effet de bord** : ils ne font que
produire un résultat et servir de simulateur. Seul
`solde-tout-compte/complet` écrit en base (départ + solde + détail du calcul).

### Administration du cabinet (`/api/v1/admin`)

| Méthode | Endpoint | Rôle |
|---|---|---|
| `GET` | `/api/v1/admin/utilisateurs` | Propriétaire ou co-administrateur du cabinet. |
| `POST` | `/api/v1/admin/utilisateurs` | Crée un membre du cabinet (`cabinet` ou `gestionnaire_paie`), mot de passe éventuellement généré et envoyé par email. |
| `PUT` | `/api/v1/admin/utilisateurs/{id}` | Change le rôle et/ou l'état d'activation ; propriétaire protégé. |

La portée est assurée par `utilisateurs.cabinet_owner_id` : le propriétaire du
cabinet est sa propre racine, ses membres pointent vers lui. Un membre promu
`cabinet` accède à toutes les sociétés du propriétaire ; un `gestionnaire_paie`
reste limité aux sociétés affectées.

![Administration des utilisateurs du cabinet](docs/captures/admin-utilisateurs.png)

### Routes internes de la Console (`/api/v1/internal`)

Appelées par la Console seule, jamais par le navigateur. Authentification par
l'en-tête `X-Service-Key`, ou `Authorization: Bearer <clé>` (forme native de
Prometheus), comparé en temps constant à `INTERNAL_SERVICE_KEY`, unique par
cabinet ; sans clé configurée, les routes répondent 404. Absentes
de la documentation OpenAPI.

| Méthode | Endpoint | Rôle |
|---|---|---|
| `POST` | `/api/v1/internal/proprietaire` | Crée le propriétaire (`email`, `prenom`, `nom`, `mot_de_passe_initial`, `cabinet_nom`, `cabinet_telephone`, `cabinet_ville`, `type_cabinet` ; un `sous_domaine` envoyé par une ancienne Console est ignoré). Aucun e-mail envoyé ; mot de passe à changer à la 1re connexion. **201** créé, **409** ce propriétaire existe déjà (reprise : succès), **400** adresse prise par un autre compte ou autre propriétaire déjà présent. |
| `POST` | `/api/v1/internal/administrateurs` | Ajoute un co-administrateur (`email`, `prenom`, `nom`, `mot_de_passe_initial`, `proprietaire_email` si la base compte plusieurs cabinets). 201 / 409 (déjà administrateur de ce cabinet) / 400. |
| `GET` | `/api/v1/internal/usage?mois=&annee=` | Compteurs agrégés pour la facturation : utilisateurs actifs (par rôle), sociétés, établissements, salariés actifs, bulletins du mois (dont validés), dernière activité. Aucun nom ni montant. |
| `GET` | `/api/v1/internal/metriques` | Métriques Prometheus (format texte) : requêtes HTTP par gabarit de route, moteur de paie, bulletins calculés, file des tâches, disponibilité des composants. Voir [observabilité](docs/exploitation/observabilite.md). |
| `POST` / `PUT` / `DELETE` | `/api/v1/internal/constantes[/{id}]` | Écriture des constantes de paie du cabinet (lecture pour l'application : `GET /api/v1/constantes`). Journalisé avec l'acteur `console`. |
| `POST` / `PUT` / `DELETE` | `/api/v1/internal/plan-paie[/{id}]` | Écriture du plan de paie (lecture : `GET /api/v1/plan-paie`). Journalisé. |
| `GET` / `POST` / `PUT` / `DELETE` | `/api/v1/internal/modes-paiement[/{id}]` | Modes de paiement : liste complète (actifs et inactifs) et écriture ; l'application ne lit que les modes actifs (`GET /api/v1/modes-paiement`). Journalisé. |
| `GET` | `/api/v1/internal/journal` | Journal d'audit, du plus récent au plus ancien ; filtres `action`, `objet_type`, `objet_id`, `dossier_id`, pagination `avant_id` + `limite` (≤ 500). |

`GET /api/v1/health` est un alias de `GET /api/v1/sante` (contrôle de santé de
la Console).

### Assistant (`/api/v1/assistant`)

| Méthode | Endpoint | Rôle |
|---|---|---|
| `GET` | `/api/v1/assistant/etat` | `{"disponible": bool}` : l'assistant est-il configuré (`ASSISTANT_WEBHOOK_URL`) ? |
| `POST` | `/api/v1/assistant/messages` | `{"message", "conversation"}` → réponse de n8n relayée en flux (NDJSON). Authentification requise ; quota par compte (429) ; 503 si non configuré, 502 si n8n est en erreur. |

L'identifiant de conversation transmis à n8n est préfixé par celui du compte
(`u<id>_…`) : chaque utilisateur a sa propre mémoire de conversation.

### Journal d'audit

Table `journal_audit` : qui (compte ou `console`), quoi (`action`, objet),
quand, adresse IP (premier maillon de `X-Forwarded-For`), valeurs avant/après.
L'entrée est écrite dans la transaction de l'opération : une opération annulée
ou refusée ne laisse pas de trace, une opération validée en laisse toujours une.

| Action | Déclencheur | Avant / après |
|---|---|---|
| `constante.creer` / `.modifier` / `.supprimer` | `/api/v1/internal/constantes` | valeurs complètes ; seulement les champs changés pour une modification |
| `plan_paie.creer` / `.modifier` / `.supprimer` | `/api/v1/internal/plan-paie` | idem |
| `mode_paiement.creer` / `.modifier` / `.supprimer` | `/api/v1/internal/modes-paiement` | idem |
| `bulletin.valider` / `bulletin.invalider` | `/api/v1/bulletins/{id}/valider`, `/invalider` | statut, salarié, contrat, période |
| `compte.proprietaire.creer` / `compte.administrateur.creer` | routes internes | adresse, cabinet (jamais le mot de passe) |

Les entrées ne sont jamais modifiées par l'application. Sur le PostgreSQL
mutualisé, la Console peut le garantir en retirant `UPDATE` et `DELETE` sur
`journal_audit` au rôle de l'application.

**Modèle.** Un cabinet n'est pas une table séparée : il est représenté par son
propriétaire (`utilisateurs.role = cabinet`, `cabinet_owner_id IS NULL`) ; les
co-administrateurs pointent vers lui via `cabinet_owner_id`.

**Suspension.** La colonne `utilisateurs.cabinet_suspendu` est portée par le
propriétaire et propagée à ses membres. `get_current_user` et `POST /auth/login`
refusent alors l'accès (403) au propriétaire comme à ses administrateurs et
gestionnaires, y compris avec un jeton déjà émis. Les données, sociétés et
bulletins sont conservés ; la réactivation rétablit l'accès. Depuis le retrait
de la couche plateforme, aucune route de l'application ne modifie cette
colonne : le mécanisme est conservé en attendant que la Console expose la
suspension d'un cabinet.

**Référentiels.** Constantes, plan de paie et modes de paiement sont en lecture
seule dans l'application (onglets Constantes et Plan de paie de
l'administration du cabinet) ; ils suivent les versions et la Console les
modifie par cabinet via les routes `/api/v1/internal/*` ci-dessus.

### Autorisations
La matrice complète des rôles et les règles de portée sont documentées dans
[`SECURITY.md`](SECURITY.md#matrice-des-rôles). Ces contrôles sont appliqués
**côté API** ; le middleware Nuxt (`frontend/app/middleware/auth.global.ts`)
n'est qu'une aide à la navigation.

---

##  Architecture

```text
logiciel_paie/
├── backend/
│   ├── app/
│   │   ├── models/models.py       # Utilisateur (rôles), PeriodePaie, Dossier, Salarie, Contrat, BulletinPaie...
│   │   ├── routers/
│   │   │   ├── auth.py            # Authentification et enrichissement de profil (rôles)
│   │   │   ├── dossiers.py        # Gestion des dossiers et comptes clients
│   │   │   ├── variables.py       # Saisie des variables individuelles et collectives, statut des périodes
│   │   │   ├── bulletins.py       # Routes : calcul unitaire et en lot, PDF, envois, simulation
│   │   │   ├── import_export_excel.py # Export/import matrice QPXL1501
│   │   │   └── reclamations.py    # Dépôt et traitement des réclamations
│   │   ├── schemas/               # Modèles Pydantic pour validation
│   │   └── services/
│   │       ├── payroll.py         # Moteur de calcul de paie OHADA / UEMOA
│   │       ├── bulletin_cumuls.py # Cumuls mensuels et annuels d'un bulletin
│   │       ├── simulation_paie.py # Simulateur de bulletin en mémoire (brut, net→brut)
│   │       ├── email_templates.py # Gabarits des emails (accès, mot de passe, bulletins)
│   │       ├── security.py        # JWT, hachage, génération de mots de passe
│   │       ├── permissions.py     # Rôles et portée multi-tenant
│   │       └── rate_limit.py      # Anti brute-force sur l'authentification
│   ├── tests/                     # Tests de non-régression (unittest)
│   ├── set_password.py            # Fixe le mot de passe d'un compte (développement)
│   └── alembic/                   # Migrations du schéma PostgreSQL (alembic upgrade head)
├── frontend/
│   ├── app/
│   │   ├── components/            # BulletinVariablesModales, etablissement/ (onglets Infos, Bulletins), salarie/ (rubriques RH)
│   │   ├── composables/           # useAuth.ts (session, renouvellement & rôles), useApi.ts, useRessourceRh.ts (rubriques RH)
│   │   ├── utils/format.ts        # formatXOF, getPeriodLabel, normaliserRecherche (auto-importés)
│   │   ├── middleware/auth.global.ts # Garde de navigation par rôle (confort, pas sécurité)
│   │   ├── layouts/default.vue    # Layout adaptatif avec barre de navigation par plateforme
│   │   └── pages/
│   │       ├── client/            # 🏬 Espace Entreprise (Dashboard, Saisie Variables, Bulletins, Salariés, Réclamations)
│   │       ├── dossiers/          # 🏢 Espace Cabinet (Dossiers, Gestion des paies)
│   │       ├── salaries/          # 👤 Espace Salarié (Bulletins personnels, Réclamations)
│   │       └── login.vue          # Page de connexion unifiée avec cartes d'accès rapide 1-clic pour chaque rôle
├── SECURITY.md                    # Procédure de rotation des secrets & matrice des rôles
├── scripts/purge_git_secrets.sh   # Purge des secrets de l'historique Git (dry-run par défaut)
├── .github/workflows/ci.yml       # Tests backend, build frontend, détection de secrets
└── DOCUMENTATION.md               # Ce fichier unique de documentation
```

**Services mutualisés.** PostgreSQL, Redis et le stockage S3/RustFS sont gérés
par la Console, pour tous les cabinets. Une instance PayOHADA ne déploie plus
ces services : elle reçoit `DATABASE_URL` (base propre au cabinet),
`REDIS_URL` (clés préfixées par cabinet) et les variables `S3_*` du stockage
partagé. Chaque instance dispose de son propre secret `JWT_SECRET`.

---

##  Changelog

### [Unreleased] — Fusion de `main` : régimes des primes, transport, congés, acomptes

#### Added
- Régimes ITS et CNPS des primes, réglés par rubrique du plan de paie (frais d'emploi plafonnés à 10 %, franchises CNPS, frais réels, transport) ; la Console les modifie via `/api/v1/internal/plan-paie`. Migration `0007_regimes_primes`.
- Reprise des soldes de congés (`GET`/`PUT /api/v1/contrats/{id}/reprise-conges`, colonnes d'import) et cumuls de congés de l'année passée et en cours sur le bulletin.

#### Changed
- Transport et téléphone hors de toutes les bases, au bas du bulletin ; transport versé au prorata des jours travaillés.
- Un calcul qui ne précise pas d'acompte garde la part saisie à la main (`acompte_saisi`) ; un 0 l'efface. Les demandes validées ne sont retenues qu'une fois.
- Ces règles, écrites en Python sur `main`, sont appliquées par le moteur Go (`moteur-paie/internal/calcul/primes.go`).

### [Unreleased] — Retrait de la couche plateforme

La Console est la seule administration du SaaS : une instance et une base par
cabinet.

#### Removed
- Comptes administrateurs plateforme (`is_admin`), routes `/api/v1/platform/*`, espace « Plateforme SaaS » de l'interface (tableau de bord, cabinets, administrateurs, modes de paiement) et script `create_admin.py`.
- Sous-domaines par cabinet (`sous_domaine`, `DOMAINES_PLATEFORME`, contrôle du domaine dans le jeton) : chaque cabinet a sa propre instance.
- Inscription publique d'un cabinet (`POST /api/v1/auth/signup-cabinet`) et son formulaire : la Console crée le propriétaire via `POST /api/v1/internal/proprietaire`.

#### Changed
- Constantes, plan de paie et modes de paiement : lecture seule dans l'application ; écriture par la Console via `/api/v1/internal/constantes`, `/internal/plan-paie` et `/internal/modes-paiement` (clé de service, journalisée avec l'acteur `console`). Les anciennes routes d'écriture répondent 405.
- `GET /api/v1/auth/espace` renvoie `{cabinet_nom, type_cabinet}` du cabinet de l'instance.
- Les liens de connexion des e-mails utilisent `FRONTEND_BASE_URL`.

#### Migration
- `0006_sans_plateforme` supprime les comptes `is_admin` (le journal d'audit et les autres références sont conservés, l'auteur passant à `NULL`) puis les colonnes `is_admin` et `sous_domaine`. Elle s'arrête sans rien modifier si un de ces comptes possède des dossiers, des membres ou un rattachement dossier/salarié.

### [Unreleased] — Observabilité : métriques, tableau de bord, alertes

#### Added
- **Métriques Prometheus** sur `GET /api/v1/internal/metriques` (clé de service, aussi acceptée en `Authorization: Bearer`) : requêtes et durées par gabarit de route, appels au moteur (`ok` / `refus` / `erreur`) et leur durée, bulletins calculés, état de la file des tâches, disponibilité de la base, du moteur, de Redis et du stockage. Agrégées entre les processus de l'API ; le worker publie ses compteurs sur `METRIQUES_PORT_WORKER` s'il est défini.
- **Tableau de bord Grafana et règles d'alerte** dans `observabilite/` (alertes testées par `promtool test rules`). Runbook : [docs/exploitation/observabilite.md](docs/exploitation/observabilite.md).
- **Bugsink** : le worker remonte désormais ses erreurs ; chaque événement porte `instance` (cabinet), `composant` (`api`, `worker`, `navigateur`) et la `release` (`VERSION_DEPLOYEE`, `NUXT_PUBLIC_VERSION_DEPLOYEE`).

#### Security
- Événements Bugsink nettoyés avant l'envoi : corps, cookies et paramètres des requêtes, en-têtes d'authentification et clés, utilisateur, variables locales ; côté navigateur, messages de console.

#### Fixed
- Moteur de paie indisponible : le calcul et la simulation d'un bulletin répondaient 400 (« erreur de calcul ») au lieu de 503.
- Après une panne du moteur, l'API pouvait continuer à répondre 503 jusqu'à 2 minutes après son retour (attente de reconnexion gRPC) ; plafonnée à 5 s.

### [Unreleased] — Frontend : types générés, pages découpées, assistant via l'API

#### Changed
- **Assistant** : le navigateur appelle `/api/v1/assistant/messages` ; l'API vérifie la session, applique un quota par compte et relaie le flux de n8n. `NUXT_PUBLIC_N8N_CHAT_WEBHOOK` est supprimée (plus d'URL de webhook publiée dans le frontend ni dans la CSP) ; remplacée côté backend par `ASSISTANT_WEBHOOK_URL` et `ASSISTANT_WEBHOOK_SECRET`. Caddy relaie les réponses en flux sans tampon.
- **Types TypeScript générés depuis l'OpenAPI** (`frontend/openapi.json` → `app/types/api.d.ts`), contrôlés en CI avec le typecheck. Premier usage : les tâches de fond (`statut` typé côté API).
- **Pages découpées** : bulletin (fiche imprimable, variables actives, saisie), dossier (onglets départements, accès client, gestionnaires), bulletins (variables Excel, synthèse), contrat (départ et solde de tout compte) passent dans des composants dédiés (`components/bulletin`, `dossier`, `contrat`).

#### Fixed
- Fiche contrat : « Calculer un bulletin » et « Déclaration rapide » de départ échouaient (`post` non importé).
- Déclaration rapide de départ : codes de motif obsolètes (10, 20…) refusés par l'API ; elle reprend la liste officielle partagée avec la page de départ.
- Deux erreurs de typage préexistantes (locale PrimeVue, ressources RH) corrigées : `bun run typecheck` passe.

### [Unreleased] — Services mutualisés gérés par la Console

#### Changed
- **RustFS retiré de la pile PayOHADA** : plus de service `rustfs`, de volume ni de variables `RUSTFS_*`. L'API utilise le stockage S3 mutualisé géré par la Console via `S3_ENDPOINT`, `S3_ACCESS_KEY`, `S3_SECRET_KEY`, `S3_BUCKET` et `S3_REGION` (les fichiers restent sur disque en développement sans `S3_ENDPOINT`).
- **PostgreSQL et Redis retirés de la pile** : chaque cabinet a sa propre base dans le PostgreSQL mutualisé (`DATABASE_URL`) et utilise le Redis mutualisé (`REDIS_URL`). Le préfixe des clés Redis (`REDIS_PREFIXE`) est dérivé du nom de la base s'il est vide, pour isoler les cabinets sur le Redis partagé.
- **Sauvegardes** : le service utilise `DATABASE_URL` (et non plus `PGHOST`/`PGUSER`/`PGPASSWORD`/`PGDATABASE`) pour `pg_dump`/`pg_restore` ; l'exercice de restauration crée sa base temporaire sur le serveur mutualisé.
- Documentation, exemples de configuration et CI mis à jour en conséquence (la CI conserve des PostgreSQL/Redis éphémères pour les tests).

### [Unreleased] — Espace plateforme orienté gestion du SaaS

#### Changed
- **L'administrateur plateforme n'accède plus aux dossiers des cabinets.** `is_staff`, `peut_gerer_dossier` et `dossiers_gérés` (`app/services/permissions.py`) l'excluent, et les contournements `is_admin` des routeurs bulletins, dossiers, demandes, réclamations et administration du cabinet ont été retirés. Un compte `is_admin` reçoit 403 (ou une liste vide) sur toute donnée de paie, même avec le rôle `cabinet`.
- L'administration des membres (`/api/v1/admin/utilisateurs`) est réservée au cabinet ; la plateforme gère les cabinets depuis `/api/v1/platform`.

#### Added
- `GET /api/v1/platform/tableau-de-bord` : indicateurs d'usage agrégés par cabinet.
- Espace « Plateforme SaaS » côté interface : tableau de bord (`PlateformeTableauDeBord`) avec indicateurs clés, activité de paie sur six mois, comptes par rôle et usage par cabinet ; navigation dédiée ; redirection de l'admin vers `/admin` hors de ses rubriques.
- Tests : isolation de l'admin (dossiers, salariés, contrats, bulletins, réclamations, création et calcul refusés), tableau de bord, et règles de navigation de l'espace plateforme.

### [Unreleased] — Dépendances, découpage du code et ménage

#### Security
- **`python-jose` remplacé par `PyJWT`** (`app/services/security.py`) : `python-jose` n'est plus maintenu et reste exposé aux CVE-2024-33663 et CVE-2024-33664. Les jetons (HS256, `aud` non vérifié pour Supabase) sont inchangés.
- **`passlib` retiré** : il n'était importé nulle part, le hachage PBKDF2 étant implémenté directement.
- `datetime.utcnow()` (déprécié) remplacé par `datetime.now(timezone.utc)` pour l'expiration des jetons.

#### Changed
- **Dépendances figées** dans `backend/requirements.txt` (versions exactes, celles validées par la suite de tests ; résolution vérifiée sous Python 3.11, celui de l'image Docker et de la CI).
- **`routers/bulletins.py` allégé** (1 355 → 612 lignes) : les cumuls passent dans `services/bulletin_cumuls.py` (`compute_bulletin_cumuls`), le simulateur et sa recherche net→brut dans `services/simulation_paie.py` (`simuler_bulletin`), les emails d'envoi de bulletin dans `services/email_templates.py`. Les routes et leurs réponses ne changent pas.
- **Pages frontend découpées** :
  - page établissement (2 781 → 491 lignes) : onglets `EtablissementInfos` et `EtablissementBulletins` ;
  - fiche salarié (1 795 → 618 lignes) : les huit rubriques RH dans `SalarieRubriquesRh`, sur le composable `useRessourceRh` qui remplace huit copies du même code ;
  - modales de saisie des variables (heures sup., absence, prime, acompte) mutualisées dans `BulletinVariablesModales`, partagées par la page établissement et la gestion des bulletins (`bulletins.vue`, 1 588 → 1 148 lignes) ;
  - `formatXOF`, `getPeriodLabel` et `normaliserRecherche` regroupés dans `utils/format.ts` au lieu d'être recopiés dans chaque page.

#### Removed
- `backend/frontend/index.html` : ancienne page vitrine statique de la première version, référencée nulle part.
- `QPXL1501.xls` n'est plus suivi par Git (il était listé dans `.gitignore` mais avait été commité) ; le fichier reste en local.
- `.DS_Store` ajouté au `.gitignore`.

### [Unreleased] — Correctifs d'audit sécurité & intégrité

#### Security
- **Suppression de la backdoor mot de passe** : `Payohada@123` n'est plus accepté pour les comptes sans mot de passe, et il n'existe plus aucun mot de passe partagé. Les comptes créés par le cabinet reçoivent un mot de passe aléatoire retourné une seule fois (`mot_de_passe_initial`) avec obligation de le changer (`must_change_password`).
- **Suppression de la création implicite de compte** : un jeton dont le `sub` est inconnu est rejeté (auparavant, il créait un compte `cabinet`).
- **Anti brute-force** sur `/auth/login` (10 tentatives / 5 min par compte, 50 par IP) et message d'erreur unique pour empêcher l'énumération des comptes.
- **CORS restreint** aux origines de `CORS_ORIGINS` (fin du `*` avec credentials).
- **`/uploads` n'est plus public** : les pièces jointes passent par un endpoint authentifié avec contrôle de portée ; extensions en liste blanche et taille limitée à 10 Mo.
- Suppression du compte de démonstration créé sans mot de passe par `alter_db.py` ; la `DATABASE_URL` n'est plus journalisée en clair.
- DSN Bugsink et webhook n8n retirés du code : uniquement par variables d'environnement.
- Ajout de `SECURITY.md`, d'un script de purge d'historique et d'une détection de secrets en CI.

#### Fixed
- **Exports et téléchargements en 404 (`/api/v1/api/v1/…`)** : `apiBase`
  contient déjà le préfixe `/api/v1`. Sept URL d'export/import le répétaient —
  export des éditions, PDF d'un bulletin, PDF d'un lot, export et import Excel
  des variables — d'où le 404. Les liens de pièces jointes RH souffraient du
  même doublon (et ne transmettaient pas le jeton) ; elles se téléchargent
  désormais via un appel authentifié. Commentaire ajouté dans `nuxt.config.ts`
  pour éviter la récidive.
- **Calcul en lot (IDOR)** : la restriction ne portait que sur le rôle `cabinet` ; un compte client pouvait recalculer la paie de n'importe quel dossier. Réservé au cabinet propriétaire.
- **Collision de codes de lignes** : deux absences (ou deux HS/primes) de même nature dans un mois faisaient échouer le bulletin entier (`UNIQUE constraint failed`). Les codes sont désormais suffixés (`ABS_MALADIE`, `ABS_MALADIE_2`).
- **Bulletins validés protégés** : un recalcul écrasait silencieusement un bulletin clôturé et permettait un double remboursement de prêt. Le recalcul exige une invalidation préalable.
- **Heures supplémentaires 75 % et 100 %** payées au taux de base ; le barème complet (15/25/50/75/100) est maintenant appliqué, avec journalisation des codes inconnus.
- **Cumuls d'heures supplémentaires** : le préfixe littéral `HS_` empêchait la prise en compte des codes `HS15`.
- **`net_imposable`** recalculé avec des taux codés en dur ; il provient désormais du calcul des cotisations, avec déduction de la CMU salariale.
- **`est_persistant` NULL** excluait silencieusement primes et options de la paie.
- **Journée d'absence** incohérente (7 h d'un côté, 8 h de l'autre) ; une base unique est utilisée. Défauts d'horaires alignés sur 40 h/semaine et 173,33 h/mois (au lieu de 35 h / 151,67 h).
- **Bootstrap SQLite** : un index dupliqué (`ix_dossiers_siret`) faisait échouer `create_all` sur une base vierge.
- **Seeder réactivé et rendu idempotent** : les constantes et le plan de paie sont insérés au démarrage, sans jamais écraser une valeur administrateur. Ajout de `create_admin.py` pour disposer d'un administrateur.
- **Entrées non validées** : statut de période contraint à `saisie_en_cours | transmis | calcule | valide` (réservé au cabinet), heures supplémentaires et absences positives, mois 1-12, montants de prime positifs.
- **Réclamations** : un compte client voyait une liste vide ; il voit désormais celles de son entreprise, sans pouvoir les traiter.
- **Rôles** : validation/invalidation/suppression de bulletin et envoi d'emails réservés au cabinet ; modification du dossier réservée au cabinet propriétaire.
- **Routeur `auth` monté deux fois** (`/api/v1/auth` et `/auth`) : montage unique.
- Échappement HTML des données d'état civil dans les emails de bulletins.
- Vérification du mot de passe en temps constant (`hmac.compare_digest`).

#### Base de données (`backend/schema.sql`)
- Ajout d'une section incrémentale idempotente couvrant les correctifs d'audit : colonne `utilisateurs.must_change_password`, défauts d'horaires `173.33` / `40.0`, et entrées `plan_paie` `HS_75` / `HS_100`.
- **Correction d'un défaut bloquant** : `lignes_bulletins_paies.pret_id` référençait `prets_salaries` avant sa création, ce qui faisait échouer toute installation sur base vierge (`relation "prets_salaries" does not exist`). La colonne est désormais ajoutée dans la section incrémentale.
- **Correction d'un fichier corrompu** : 35 lignes contenaient du balisage de document (`[span_N](start_span)`) qui avait fait perdre le préfixe `--` de 28 commentaires et polluait 7 lignes de valeurs de l'`INSERT` « GENS DE MAISON ». Le fichier est maintenant syntaxiquement valide et sans donnée polluée.
- Les deux contraintes de clé étrangère sur `utilisateurs` sont encapsulées dans des blocs `DO $$` idempotents : la section incrémentale est rejouable.
- Le plafond CNPS Prestations Familiales / AT / Maternité (75 000 → 70 000 FCFA) est fourni **commenté** : il modifie le montant des cotisations et doit être validé contre les textes officiels avant activation.

#### Added
- **Espace plateforme « Cabinets »** : création d'un cabinet et de son administrateur propriétaire, ajout de co-administrateurs, liste avec compteurs de membres/sociétés, suspension et réactivation. Nouvelle colonne `utilisateurs.cabinet_suspendu` ; la suspension bloque la connexion et l'API de tous les membres. 7 tests dédiés, 426 tests backend au total.
- **Recherche dans les listes** : champs de recherche par **nom, prénom, matricule** (et numéro de contrat) sur les listes de salariés, de contrats et de bulletins de paie ; la sélection « tout » ne porte que sur les lignes visibles et un état vide dédié s'affiche quand aucun résultat ne correspond.
- **Robustesse de l'import en production** : exécution automatique des migrations au démarrage du conteneur backend (`docker-entrypoint.sh`), endpoint de diagnostic `/api/v1/imports/diagnostic`, erreurs 503 explicites si la table manque ou si le dossier d'écriture est inaccessible, et message d'erreur détaillé côté interface.
- **API base de production** : arguments de build Docker pour `NUXT_PUBLIC_API_BASE` et repli automatique sur `/api/v1` de l'origine courante si la build contient `localhost`, afin qu'une build locale déployée en production ne pointe pas vers le poste de l'utilisateur.
- **Robustesse de l'import en production** : exécution automatique des migrations au démarrage du conteneur backend (`docker-entrypoint.sh`), endpoint de diagnostic `/api/v1/imports/diagnostic`, erreurs 503 explicites si la table manque ou si le dossier d'écriture est inaccessible, et message d'erreur détaillé côté interface.
- **Imports de données de base (Excel/CSV)** : assistant par dossier pour les établissements, salariés, contrats et **cumuls de reprise** ; modèles Excel générés, mapping automatique ou corrigeable, analyse à blanc avec rapport d'erreurs ligne par ligne, exécution idempotente (upsert par code établissement / matricule / numéro de contrat, puis par contrat + code + année pour les cumuls), historique et audit. 19 tests dédiés, 419 tests backend au total.
- **Manuel d'utilisation par rôle** ([PDF](docs/manuel-utilisation-payohada.pdf), source [DOCX](docs/manuel-utilisation-payohada.docx)) : version 1.6, 38 pages, captures d'écran, guides Cabinet / Entreprise / Salarié, import Excel/CSV détaillé, recherche dans les listes (colonnes des modèles, rapport, limites, FAQ), saisie groupée des variables, sécurité, FAQ, matrice des rôles, glossaire et annexes (sans la partie administration plateforme). Générateur reproductible dans [`docs/manuel/`](docs/manuel/).
- **Administration du cabinet** : le menu « Administration » est visible pour le propriétaire du cabinet (et les co-administrateurs), pas seulement pour l'administrateur plateforme. Nouveaux onglets d'administration et page `/admin/utilisateurs` : liste des membres, invitation, changement de rôle (`cabinet` / `gestionnaire_paie`) et activation/désactivation.
- **Référentiels globaux en lecture seule pour le cabinet** : les onglets Constantes et Plan de paie sont de nouveau visibles et consultables, avec les actions d'écriture masquées ; l'API conserve `require_admin` sur les créations, modifications et suppressions. Modification réservée à l'administrateur plateforme.

![Constantes consultées par un cabinet, en lecture seule](docs/captures/admin-constantes-lecture.png)
- Colonne `utilisateurs.cabinet_owner_id` (migration idempotente + reprise des gestionnaires existants) : un membre rattaché au propriétaire ; le rôle `cabinet` ouvre les sociétés du propriétaire, le rôle `gestionnaire_paie` reste limité aux affectations. Le propriétaire est protégé (ni rétrogradé, ni désactivé).
- Endpoints `GET/POST /api/v1/admin/utilisateurs` et `PUT /api/v1/admin/utilisateurs/{id}`, avec isolation entre cabinets et garde-fous.
- 13 tests (`tests/test_admin_cabinet.py`) : portée, isolation, promotion/rétrogradation, protections et désactivation.
- 5 tests (`tests/test_referentiels_lecture_seule.py`) : lecture des constantes et du plan de paie autorisée au cabinet, écritures refusées (403).
- Suite de tests de non-régression (moteur de paie et API) : `python -m unittest discover -s tests -t . -v`.

#### Appliquer les migrations
Voir [Migrations de base de données](#-migrations-de-base-de-données) :
`alembic upgrade head`, lancé automatiquement par `backend/docker-entrypoint.sh`.

Vérification du module d'import en production (compte cabinet) :

```bash
curl -H "Authorization: Bearer <token>"   https://<votre-domaine>/api/v1/imports/diagnostic
```

La réponse doit contenir `"table_imports": true` et `"ecriture_possible": true`.

Le frontend statique doit être reconstruit avec l'URL d'API de production
(`NUXT_PUBLIC_API_BASE`, par exemple `https://<votre-domaine>/api/v1`). Une build
faite localement avec `http://localhost:8000/api/v1` ne doit pas être copiée telle
quelle sur le serveur : le navigateur appellerait le poste de l'utilisateur.
`app/utils/apiBase.ts` bascule désormais automatiquement sur `/api/v1` de
l'origine courante lorsque la build contient une valeur `localhost` et que la
page n'est pas servie depuis localhost.
Si `ecriture_possible` est faux, le stockage des fichiers S3 (RustFS mutualisé
géré par la Console) est injoignable ou refuse les clés : vérifiez les
variables `S3_ENDPOINT`, `S3_ACCESS_KEY`, `S3_SECRET_KEY` et `S3_BUCKET`
(voir `docs/architecture.md`). Si un proxy
amont (Traefik, nginx, Cloudflare) limite la taille des requêtes, autorisez au
moins **30 Mo** pour les imports (le module accepte 25 Mo).

#### Module Éditions (états de paie)
Inspiré du menu Éditions des logiciels de paie : un **catalogue d'états**, une
**période**, un **aperçu dans l'application**, puis un **export** ou un **envoi
par email**.

Principe structurant : chaque état ne décrit que ses colonnes et ses lignes.
Un pipeline unique produit ensuite toutes les sorties depuis ce **même modèle
tabulaire** — ce que l'aperçu affiche est exactement ce que le fichier contient.
Les états **ne recalculent rien** : ils agrégent les lignes déjà produites par le
moteur de paie, ce qui interdit toute divergence entre un bulletin et un état.

| Fichier | Rôle |
|---|---|
| `app/services/editions.py` | Socle : catalogue, modèle tabulaire, périodes, rendus PDF/Excel/CSV |
| `app/services/editions_paie.py` | Les cinq états collectifs |
| `app/routers/editions.py` | `GET /editions`, `POST /editions/{code}/generer`, `/export`, `/envoyer` |
| `frontend/app/pages/dossiers/[dossierId]/etablissements/[etabId]/editions.vue` | Catalogue, aperçu, exports et envoi |

**États livrés** — journal de paie (synthèse par salarié et par mois), livre de
paie (détail de toutes les rubriques, ligne à ligne), état des cotisations CNPS
(bases et parts salariale et patronale par branche), état de l'ITS (brut
imposable, parts, impôt brut, RICF, impôt net) et récapitulatif des charges
patronales (CNPS, CMU, contribution nationale, taxe d'apprentissage, formation
continue).

**Sorties** : PDF (moteur xhtml2pdf déjà utilisé pour le bulletin, orientation
paysage pour les états larges), Excel (openpyxl, en-tête figé et filtres) et CSV
(séparateur point-virgule et BOM UTF-8, attendus par Excel et les logiciels
comptables francophones). Le CSV contient des **nombres**, pas la présentation de
l'aperçu : les montants y sont arrondis et écrits sans séparateur de milliers,
pour qu'un tableur puisse les additionner sans les reconvertir. La ligne de pied
porte le libellé « TOTAUX » dans l'aperçu comme dans les trois fichiers, sur la
première colonne non totalisée. L'écran n'affiche que les formats que l'état
déclare (`formats`) : un document disponible en PDF seul ne propose donc pas un
export Excel que le serveur refuserait.

**Exemples** : les cinq états sont versionnés en PDF dans `docs/exemples`
(dossier SID DISTRIBUTION, trois salariés, juin 2025), produits par le rendu réel
du module. Les chiffres se recoupent d'un état à l'autre — 1 050 000 de gains,
135 944 de retenues, 124 875 de charges patronales — ce qui en fait une
référence visuelle et un contrôle de cohérence.

**Autorisations** : les états collectifs exposent l'ensemble des rémunérations
de l'établissement. Ils sont réservés au cabinet (`require_staff`) et
`check_etablissement_ownership` vérifie que l'établissement lui appartient ; un
client ou un salarié reçoit 403.

**Périmètre : l'établissement.** C'est le niveau auquel la paie est tenue dans
l'application, et celui attendu par les utilisateurs. Une édition ne couvre donc
jamais qu'un seul établissement, même lorsque plusieurs appartiennent au même
dossier — un test vérifie cet isolement. La période se choisit par mois et année
de début et de fin. Les bulletins en brouillon sont exclus : un état de paie ne
reflète que des bulletins arrêtés.

**Accès** : onglet « Éditions » de la barre d'onglets de l'établissement, à côté
de Salariés, Contrats, Bulletins de Salaire et Information Générale. Le module
ayant été déplacé du dossier vers l'établissement, le raccourci qui existait sur
la page dossier a été retiré : il n'avait plus de cible.

**Limite connue** : le nombre de parts de l'impôt n'est pas persisté en base ; il
est extrait du libellé de la ligne RICF. Le jour où il sera stocké, seule
l'extraction sera à remplacer.

#### Module Éditions : finitions des sorties
- **CSV** : les montants sortaient en flottants Python (`1234567.0`) alors que les
  colonnes de nombres utilisaient déjà la virgule française (`2,50`) — deux
  conventions décimales dans le même fichier. `format_csv()` les écrit désormais
  comme des nombres arrondis, sans séparateur de milliers (`1234567`), ce
  qu'attendent Excel et les logiciels comptables.
- **Ligne de totaux** : le pied d'état sortait un montant sans libellé en PDF et
  en Excel, alors que l'aperçu affichait « TOTAUX ». Le mot est maintenant écrit
  dans les trois formats, sur la première colonne non totalisée
  (`LIBELLE_TOTAUX`, `index_libelle_totaux()`, `ligne_totaux()`).
- **Bandeau** : la société apparaissait deux fois de suite dans l'en-tête, en
  titre puis en tête du bandeau. `bandeau_etat()` la retire du bandeau, qui cite
  désormais l'établissement, la période et l'horodatage.
- **Formats déclarés** : l'écran affichait systématiquement PDF, Excel et CSV ; il
  suit maintenant `formats` de l'état, et `telecharger()` refuse un format non
  déclaré au lieu de laisser le serveur répondre 400.
- **Schéma** : `PeriodeEdition.etablissement_id` était déclaré deux fois, la
  seconde en `Optional[int] = None`. Le champ, obligatoire par conception,
  passait donc la validation : une requête sans établissement recevait un 404
  trompeur (« Établissement introuvable ou accès refusé ») au lieu d'un 422. La
  déclaration dupliquée est supprimée.
- **Exemples** : les PDF de `docs/exemples` dataient d'avant le recentrage sur
  l'établissement. Les cinq états sont régénérés avec le code courant — dont le
  **livre de paie**, qui manquait — sur le même dossier d'exemple, et leurs
  chiffres se recoupent (gains 1 050 000, retenues 135 944, charges patronales
  124 875).
- **Tests** : 11 tests ajoutés (CSV relisible par un tableur, libellé des totaux
  dans les trois formats, bandeau sans doublon, établissement obligatoire,
  formatage des montants), soit 43 tests pour le module.

#### Module Imports de données de base (Excel / CSV)

Pour les entreprises qui arrivent avec des milliers de salariés déjà saisis dans un
autre outil, l'import manuel est impossible. Le module charge les **données de
base** — établissements, salariés, contrats et **cumuls de reprise** — depuis un
fichier Excel ou CSV, en deux temps :

1. **analyse à blanc** : lecture, rapprochement des colonnes, validation ligne par
   ligne, rapport d'erreurs ; aucune écriture en base ;
2. **exécution** : création ou mise à jour des seules lignes valides, avec des
   clés métier naturelles (code établissement, matricule, numéro de contrat ; pour
les cumuls, contrat + code + année).

| Fichier | Rôle |
|---|---|
| `backend/app/services/imports.py` | Modèles, lecture XLSX/CSV, mapping, validation, upserts, génération des modèles Excel |
| `backend/app/routers/imports.py` | Endpoints d'analyse, d'exécution, d'historique et de modèles |
| `backend/app/models/models.py` (`ImportJob`) | Job d'import, compteurs, mapping et rapport JSON |
| `frontend/app/pages/dossiers/[dossierId]/imports.vue` | Assistant : type, modèle, dépôt, rapport, exécution, historique |
| `backend/tests/test_imports.py` | 19 tests : analyse sans écriture, upserts, erreurs, mapping CSV, cumuls, permissions |

**Endpoints** :
- `GET /api/v1/imports/diagnostic` — état de la table `imports` et du dossier d'écriture (production) ;
- `GET /api/v1/imports/types` — types disponibles et colonnes attendues ;
- `GET /api/v1/imports/modeles/{type}` — modèle Excel officiel (feuille Données + Instructions) ;
- `POST /api/v1/imports/analyser` — multipart (`dossier_id`, `type_import`, `fichier`, `mapping` optionnel) ;
- `POST /api/v1/imports/{job_id}/executer` — exécution en tâche de fond (202, suivie sur `/taches/{id}`), `ignorer_erreurs` pour n'importer que les lignes valides ;
- `GET /api/v1/imports?dossier_id=…` — historique (50 derniers) ;
- `GET /api/v1/imports/{job_id}` — détail et rapport.

**Mapping et validation.** Le mapping est automatique à partir des en-têtes
(accents, casse, synonymes) et peut être corrigé côté API/assistant pour les
fichiers dont les colonnes diffèrent. La validation vérifie les champs
obligatoires, les doublons dans le fichier, les références (établissement et
salarié existants), les dates, les montants, les emails, l'IBAN et les codes
(type de contrat, statut professionnel). Les erreurs sont conservées dans le
rapport JSON du job, avec le numéro de ligne, le champ, le message et la valeur.

**Cumuls de reprise.** Le quatrième type alimente `variables_reprise_dossier`,
utilisée par `compute_bulletin_cumuls` pour additionner les cumuls annuels repris
de l'ancien logiciel aux bulletins de l'année. Colonnes : code établissement,
matricule, année, code cumul, valeur, et facultativement n° de contrat et libellé.
Codes acceptés : `CUMUL_BRUT`, `CUMUL_BRUT_IMPOSABLE`, `CUMUL_BRUT_CNPS`,
`CUMUL_BRUT_CONGES`, `CUMUL_IBS`, `CUMUL_RICF`, `CUMUL_CMU`, `CUMUL_RETRAITE`,
`CUMUL_HEURES`, `CUMUL_JOURS`, `CUMUL_HEURES_SUPP`, `CUMUL_ABSENCES`. Le n° de
contrat est facultatif : sans lui, le contrat actif le plus récent du salarié est
retenu. Un réimport remplace la valeur existante pour le même contrat, le même
code et la même année.

**Idempotence et audit.** Un réimport met à jour l'enregistrement existant au lieu
de le dupliquer. L'historique expose le fichier, le type, les compteurs et le
statut ; le fichier est supprimé après exécution pour limiter la conservation de
données personnelles. L'accès est réservé au personnel du cabinet et vérifié par
dossier (`require_staff` + `get_dossier_or_403`).

**Limites de cette première version** : traitement synchrone (adapté à quelques
milliers de lignes), 25 Mo par fichier, et pas encore de reprise des cumuls de
paie ni des soldes de congés — ces éléments relèvent d'un import d'ouverture
distinct. Un client peut déposer, mais le cabinet reste seul à exécuter l'import.

#### Identifiants du compte client envoyés par email
Le cabinet créait l'accès du client, mais aucun canal ne transmettait le mot de
passe : il n'apparaissait que dans une notification à l'écran, que personne ne
communiquait. Le client n'avait donc aucun moyen de connaître son accès, et
devait passer par « mot de passe oublié » pour sa première connexion.

- Nouveau gabarit `email_acces_cree()` (`app/services/email_templates.py`) :
  espace, identifiant, mot de passe provisoire, bouton « Me connecter » et
  consigne de remplacement. Le nom du dossier et l'état civil sont échappés.
- `POST /dossiers/{id}/comptes-clients` envoie les identifiants dès la création,
  que le mot de passe soit généré ou choisi par le cabinet. La réponse expose
  `email_envoye` / `email_message` ; un échec d'envoi ne bloque pas la création,
  le mot de passe restant renvoyé au cabinet (`mot_de_passe_initial`).
- `POST /dossiers/{id}/comptes-clients/{user_id}/envoyer-acces` (nouveau) :
  régénère un mot de passe provisoire puis l'envoie. Réservé au cabinet
  propriétaire du dossier — 404 pour un compte d'un autre dossier, 400 pour un
  compte désactivé, 403 pour un rôle non habilité.
- Écran « Accès Client (Entreprise) » : bouton « Envoyer les identifiants » par
  compte, et notification de création qui distingue l'envoi réussi de l'échec
  (le mot de passe est alors affiché pour être transmis autrement).
- 6 tests : envoi à la création, mot de passe choisi par le cabinet, SMTP
  indisponible, renvoi avec invalidation de l'ancien mot de passe,
  autorisations, échappement du nom du dossier.

#### Identifiants du salarié envoyés par email
Même trou que pour le client, en pire : le compte du salarié était créé
automatiquement avec un mot de passe aléatoire que **rien** ne transmettait, et
aucune interface ne permettait même de le renvoyer. Le salarié était donc
condamné au parcours « mot de passe oublié » pour sa première connexion.

- `sync_salarie_user()` retourne désormais le mot de passe provisoire quand il
  crée le compte, et `None` sinon : l'envoi a lieu exactement à la naissance du
  compte, jamais sur une simple mise à jour de fiche.
- L'email part à la création de la fiche, et aussi lorsqu'un email est ajouté
  plus tard — c'est ce qui crée le compte à ce moment-là.
- `POST /salaries/{id}/envoyer-acces` (nouveau) : régénère un mot de passe
  provisoire et l'envoie. Cabinet uniquement, 400 si la fiche n'a pas d'email ou
  si le compte est désactivé.
- `email_acces_cree()` sert les deux plateformes : `espace_libelle` et
  `espace_usage` adaptent le message (« Espace Salarié » / bulletins et
  réclamations, « Espace Entreprise » / variables de paie et bulletins). Le lien
  de connexion vient de `lien_connexion()`, partagé avec les comptes clients.
- Écrans : bouton « Envoyer les identifiants de connexion » sous l'email de la
  fiche salarié, et notification de création qui signale l'envoi (ou affiche le
  mot de passe si l'email n'est pas parti).
- 7 tests : création avec email, absence d'email, email ajouté plus tard, SMTP
  indisponible, renvoi avec invalidation de l'ancien mot de passe, renvoi sans
  email, autorisations.

#### Demandes de congés et d'acomptes
Le salarié n'avait aucun moyen de demander quoi que ce soit : les congés et les
acomptes étaient saisis directement par le cabinet ou par l'entreprise, sans
trace de la demande ni de la décision.

Deux tables, `demandes_conges` et `demandes_acomptes` (section incrémentale de
`schema.sql`), portent la demande, son statut (`en_attente | validee | refusee`),
son motif, son auteur et la date de décision.

- **Validé = appliqué.** La validation d'un congé crée une absence
  `SalarieAbsence(type_absence="Congés payés")` : le moteur la normalise en
  `CONGES_PAYES`, produit la ligne `CONGES_PRIS` et compense par `ABS_CONGES_PAYES`,
  donc le net n'est pas amputé mais les jours sont comptés.
- La validation d'un acompte laisse `calculate_payslip()` retenir le montant :
  `_acomptes_valides()` somme les demandes validées du salarié sur la période et
  l'ajoute à l'avance éventuellement saisie à la main. L'acompte reste une
  retenue (`montant_cs`), jamais un gain.
- **Un bulletin validé est figé** : valider une demande qui tomberait dessus
  renvoie 409 plutôt que de produire un bulletin incohérent.
- **La décision appartient à l'entreprise** (`client`) : ni le cabinet ni le
  salarié ne peuvent trancher ; une autre entreprise reçoit 404.
- 19 tests : dépôt, chevauchement, dates inversées, portée de lecture par rôle,
  absence créée, net inchangé pour un congé, retenue effective pour un acompte,
  acompte d'un autre mois ignoré, refus motivé, verrou du bulletin, autorisations.

#### Espace salarié : congés et acomptes
- Deux écrans : `/salaries/conges` (solde, demande, historique) et
  `/salaries/acomptes` (montant, mois de paie, historique), ajoutés à la barre
  d'onglets de l'espace Salarié.
- `GET /demandes/conges/solde` expose le solde au salarié.
- **Le calcul du solde était fait deux fois** — dans le bulletin et dans
  l'estimation du départ, avec un test qui vérifiait qu'ils tombaient d'accord.
  Il vit désormais dans `app/services/conges.py` (`solde_conges()`) et sert les
  trois appelants ; le test d'équivalence existant passe sans modification.
- 4 tests : solde du mois en cours, égalité avec le solde du bulletin,
  réduction après validation d'un congé, accès réservé au salarié.

#### Validation des demandes côté entreprise
- Écran `/client/demandes` : une seule file pour les congés et les acomptes, triée
  « en attente d'abord », filtrable par statut (à traiter / traitées / toutes) et par
  salarié, avec le détail propre à chaque type (période et jours, ou montant et mois).
- Valider applique la demande (absence créée, acompte retenu) ; refuser ouvre une
  modale de motif, que le salarié retrouve dans son espace. Après décision, la file se
  recharge et la notification rappelle l'effet en paie.
- Les erreurs du serveur sont remontées telles quelles : notamment le 409 « bulletin
  déjà validé », qui invite à rouvrir le bulletin plutôt qu'à forcer.
- Onglet « Demandes » ajouté entre « Personnel » et « Réclamations ».

Reste à faire pour ce lot : le contrôle du solde de congés à la validation.

#### Interface : style Carbon (IBM) et duo de marque vert / bleu encre
Le vocabulaire visuel suit l'**IBM Carbon Design System**. Le logo associe deux
couleurs : le **vert**, couleur primaire d'action, et le **bleu encre `#01173a`**,
couleur de structure. À la demande du client, les **rayons sont adoucis** :
échelle `rounded-xs` (4 px) à `rounded-4xl` (32 px), `rounded-lg` (10 px) pour
les cartes, champs et boutons. Les jetons vivent dans
`frontend/app/assets/css/main.css` ; la règle d'attribution complète est écrite
dans [`docs/CHARTE_GRAPHIQUE.md`](docs/CHARTE_GRAPHIQUE.md).

> **Structure = bleu encre. Action = vert.**
> En-tête, navigation, pied de page, titres, en-têtes de tableaux et encarts
> d'information portent le navy ; boutons primaires, focus, succès, badges
> « validé » et montants positifs restent verts.

| Élément | Choix Carbon |
|---|---|
| Typographie | **IBM Plex Sans**, auto-hébergée dans `public/fonts` (licence SIL OFL). Aucune requête externe, donc aucune origine à ajouter à la CSP. |
| Corps de texte | 14 px / 18 px (Carbon *body-compact-01*), au lieu du 16 px par défaut. |
| Échelle de gris | Les gris Carbon (gray-10 → gray-100) remplacent l'échelle « slate ». L'application employant ces classes plus de deux mille fois, les redéfinir suffit à basculer toute l'interface. |
| Champs de formulaire | Style *text input* : fond gray-10, **aucune bordure sauf un filet inférieur** gray-50, hauteur 40 px, survol gray-20. |
| Libellés | 12 px, **casse de phrase** — Carbon proscrit les capitales, contrairement à l'ancien style qui les employait partout. |
| En-tête applicatif | Coque **navy** : `#01173a`, logo clair (`payohada-logo-light.png`), onglet actif blanc à soulignement vert, pied de page navy. |
| Tableaux | Style *data table* : aucune bordure verticale, **en-tête navy à texte blanc souligné d'un filet vert de 2 px**, hauteur de ligne 40 px, survol gray-20. |
| Couleur secondaire | Échelle `navy-50 → navy-950` exposée en utilitaires Tailwind ; le thème PrimeVue (`app/theme/payohada.ts`) reprend le vert en primaire et le navy pour les surfaces sélectionnées, les en-têtes de tableaux et les notifications d'information. |
| Focus | Contour de 2 px dans la couleur d'action (vert), à l'intérieur de l'élément — défini une seule fois, globalement. |
| Relief | L'ombre décalée d'origine est remplacée par un relief plat. Carbon sépare par des filets, non par des ombres. |
| Rayons | Interface arrondie : `--radius-lg` = 10 px (cartes, champs, boutons), `--radius-xl` = 12 px (grandes surfaces), `--radius-2xl` = 16 px (modales), 8 px (`border.radius.md`) pour les champs PrimeVue. L'impression remet des angles droits. |
| Composants PrimeVue | Préréglage Aura redéfini dans `app/theme/payohada.ts` : gris Carbon, champ à fond gris et filet inférieur, focus 2 px vert, notifications opaques. `Button`, `Dialog`, `Menu` (via `AppMenu`), `Tag` et `Toast` remplacent les composants Nuxt UI. PrimeVue est figé en 4.5 (licence MIT) : la version 5 exige une clé de licence PrimeUI. |

Classes maison ajoutées : `.carbon-tile`, `.carbon-label`, `.carbon-helper`,
`.carbon-error`, `.carbon-tag`, `.carbon-notification`, `.carbon-divider`,
`.carbon-heading-03/04`, ainsi que les classes de marque `.brand-accent-bar`
(liseré dégradé navy → vert), `.brand-title`, `.brand-rule`, `.brand-tile` et
`.brand-info`. Les pages d'authentification partagent la coque `AuthShell`
(panneau navy + colonne de formulaire).

**Défaut corrigé au passage** : le code employait `slate-350`, `slate-450`,
`slate-550` et `slate-650` — 229 occurrences — alors que ces nuances n'existaient
pas dans le thème. Tailwind n'émettait donc aucune règle et les bordures et
textes concernés retombaient silencieusement sur la couleur héritée. Les quatre
nuances sont désormais définies.


#### Autorisations en écriture
Les gardes de propriété (`check_contrat_ownership`, `check_salarie_ownership`,
`check_dossier_ownership`, `check_etablissement_ownership`…) autorisent
volontairement les rôles « client » et « salarié » : c'est légitime en
**lecture**. Elles ne doivent **jamais** servir de protection unique sur une
écriture.

Toute route d'écriture appelle donc explicitement `require_staff` (cabinet ou
administrateur). Un **invariant structurel** le vérifie
(`tests/test_autorisations_ecriture.py`) en balayant tous les routeurs : toute
route non-GET protégée par une garde de propriété doit porter `require_staff`,
ou un contrôle `is_staff(`.

Seules cinq routes en sont dispensées, car elles ne modifient pas la base :
`/bulletins/pdf-lot` et les quatre simulateurs `/calculs/...`. Elles restent
accessibles à qui a accès à la donnée.

#### Clé de signature des jetons
`JWT_SECRET` est la clé HS256 qui signe et vérifie tous les jetons d'accès.
Sa fuite permet de forger un jeton pour n'importe quel compte, administrateur
compris.

Le démarrage est **refusé** si cette valeur est vide ou correspond à une valeur
publique connue (notamment le placeholder
`your-super-secret-jwt-token-with-at-least-32-characters-long`). La générer avec
`openssl rand -hex 32`. Elle ne doit figurer que dans l'environnement, jamais
dans le dépôt.

#### Journalisation des erreurs (Bugsink / Sentry)
L'intégration est pilotée par l'environnement : aucun DSN n'est écrit dans le code.

| Variable | Rôle |
|---|---|
| `BUGSINK_DSN` (backend) | Active la remontée d'erreurs FastAPI. Vide = désactivée. |
| `NUXT_PUBLIC_BUGSINK_DSN` (frontend) | Active la remontée d'erreurs navigateur. Vide = désactivée. |
| `BUGSINK_ENVIRONMENT` / `NUXT_PUBLIC_BUGSINK_ENVIRONMENT` | Étiquette d'environnement jointe aux événements. |
| `BUGSINK_TRACES_SAMPLE_RATE` | Échantillonnage des traces, **0 par défaut**. |

Côté backend, `sentry_sdk` est initialisé au démarrage et le gestionnaire global
d'exceptions remonte toute erreur 500. Côté frontend, le plugin
`plugins/sentry.client.ts` initialise le SDK et `useApi` capture les erreurs
réseau et les réponses 5xx (jamais les 4xx, qui sont des erreurs d'usage).

**Pourquoi les traces sont désactivées** : Bugsink est un collecteur d'erreurs.
Il répond un en-tête `x-sentry-rate-limits: 86400:transaction;span` pour signaler
qu'il n'accepte pas les transactions de performance. Le SDK les met alors en
file d'attente inutilement et journalise un avertissement de quota. Les
catégories `transaction` et `span` sont concernées ; la catégorie `error` ne
l'est pas — les erreurs sont bien acceptées (HTTP 200 vérifié).

**Origine autorisée automatiquement** : la CSP (`connect-src`) est dérivée du DSN
au démarrage, si bien qu'aucune URL de collecteur n'est codée en dur. Vérifié :
`new URL(dsn).origin` exclut la clé publique, la directive reste donc valide.

#### Envoi du bulletin par email, en PDF au format Sage Saari
Les deux endpoints d'envoi (`/bulletins/{id}/envoyer-employe` et
`/bulletins/{id}/envoyer-gestionnaire`) joignent le bulletin **au format PDF
Sage Saari**, généré côté serveur.

- `app/services/bulletin_saari.py` construit le document : `construire_html_saari()`
  produit le HTML, `generer_pdf_saari()` le convertit en PDF.
- `POST /bulletins/pdf-lot` réunit plusieurs bulletins dans **un seul PDF**, un
  par page, en tâche de fond ; le PDF se télécharge ensuite sur
  `GET /taches/{id}/fichier`. Chaque bulletin est vérifié individuellement : la
  demande entière est rejetée si l'un d'eux appartient à un autre cabinet,
  plutôt que de produire un document partiel. Jusqu'à 5 000 bulletins.
- `GET /bulletins/{id}/pdf` expose le même document en téléchargement
  (`inline`, pour consultation et impression directes). **Le PDF téléchargé et
  celui envoyé par email sont le même document.**
- `send_email()` accepte désormais des pièces jointes. Sans pièce jointe, la
  structure MIME reste `multipart/alternative` (comportement inchangé) ; avec,
  elle passe en `multipart/mixed` afin que le corps HTML et le fichier
  cohabitent — sinon le client de messagerie afficherait la pièce jointe à la
  place du message.
- Si la génération échoue, **l'email part quand même**, sans pièce jointe, et
  l'incident est journalisé : le salarié reçoit sa notification plutôt que rien.
  La réponse HTTP l'indique explicitement (`piece_jointe: null`).

**Choix technique du moteur PDF** : `xhtml2pdf` (reportlab), retenu parce qu'il
est **entièrement en Python**. WeasyPrint produirait un meilleur rendu CSS mais
exige pango, cairo, gobject et harfbuzz — vérifié absents de l'environnement, et
coûteux à ajouter à l'image de déploiement. Contrainte en découlant : pas de
boîtes flex ni de `border-collapse`, la mise en page n'utilise que des tableaux,
comme un état imprimé classique.

**Formatage des taux** : la colonne « Taux » n'affiche un pourcentage que pour
les cotisations et retenues. Sur les lignes de rémunération, `taux_s` est un
**taux horaire ou journalier en francs** ; le suffixe « % » y produisait
« 1 730,8 % » au lieu de « 1 730,80 ». Corrigé des deux côtés, gabarit PDF et
composant Vue.

#### Bulletin de paie au format Sage Saari
Le bulletin officiel destiné au salarié est imprimé via le composant
`components/BulletinPaieSaari.vue`, utilisé par la page d'impression
`print-bulletins` (impression unitaire ou par lot).

Structure reproduite : en-tête employeur (NIF/RCCM, n° employeur CNPS, code
établissement) et identification du salarié (matricule, emploi, catégorie et
échelon, ancienneté, situation familiale, enfants à charge, n° CNPS, régime) ;
tableau des rubriques ventilé en `Code | Désignation | Base | Taux | Gain |
Retenue` avec les charges patronales en regard, groupé en trois sections
(éléments de salaire brut, cotisations et retenues, indemnités et retenues
diverses) ; totaux (salaire brut, retenues, brut imposable ITS, net à payer) ;
**cadre des cumuls** mensuel et annuel ; état des congés ; zones de signature.

Accès : depuis le détail d'un bulletin, le bouton d'impression ouvre la page
dédiée au format A4 portrait. La page d'impression groupée propose
« Télécharger le PDF », qui réunit tous les bulletins sélectionnés en un seul
fichier.

Un exemple est fourni : `docs/exemples/bulletin_paie_saari_exemple.pdf`, généré
avec un dossier réaliste. Le bulletin tient sur une page, cumuls, congés,
totaux, signatures et mentions compris.

#### Sursalaire : composante du salaire brut, jamais un ajout
Le montant saisi dans « Salaire Mensuel Brut (FCFA) » **est** le salaire brut. Le sursalaire en est une composante : les formulaires de contrat le calculent comme `sursalaire = salaire saisi − salaire de la grille`. Le moteur de paie l'ajoutait pourtant au salaire de base, ce qui gonflait le brut du montant du sursalaire (et, par ricochet, les assiettes ITS et CNPS, les indemnités de congés payés et les indemnités de rupture).

- `resoudre_brut_et_sursalaire()` centralise désormais la règle et garantit `salaire de base + sursalaire == salaire brut`. Le bulletin présente la décomposition : « Salaire de base » (part de la grille conventionnelle) + « Sursalaire » (complément), dont la somme égale le brut contractuel.
- Sur un contrat horaire, le sursalaire saisi est un écart de taux horaire : il est ramené au mois en le multipliant par la base horaire.
- Un sursalaire supérieur au brut est plafonné, pour que la base ne devienne jamais négative.
- Corrigé dans les quatre endroits qui recomposaient le brut : calcul du bulletin, simulateur de bulletin, taux journalier de l'indemnité de congés payés du départ, et salaire imposable des calculateurs. Le taux de déduction des absences reste le taux plein, sursalaire compris.

#### ITS : base imposable = brut (réforme 2024)

Le moteur calculait l'ITS sur `brut − CNPS salariale − CMU salariale` (l'ancien
« net imposable »). Depuis la réforme entrée en vigueur le 1er janvier 2024
(ordonnance n° 2023-719), l'impôt est assis sur le **brut imposable** : la part
salariale CNPS et la CMU ne sont plus déductibles, et l'abattement de 20 % a
disparu. Le calcul a été corrigé en conséquence :

- `app/services/payroll.py` : fonctions pures `bareme_its()`,
  `parts_familiales()` et `calculer_its()` ; la base vaut désormais le brut
  imposable. Le champ `net_imposable` conserve son nom en base mais porte cette
  base, libellée « Brut imposable (ITS) » sur le bulletin et dans les états.
- `app/routers/bulletins.py` : le simulateur n'utilise plus la constante
  forfaitaire `IBS_MONTANT` (jamais alimentée) ni une RICF fixe ; il applique le
  même barème et la même RICF que le moteur. Les champs
  `situation_matrimoniale` et `enfants_charge` ont été ajoutés à la simulation
  et à l'écran « Simulateur de paie ».
- Tests : cas de référence recalculé (300 000 F, marié 2 enfants → IBS
  39 000 F, RICF 22 000 F) et nouveau test verrouillant l'exemple DGI (300 000 F,
  1 part → 39 000 F d'ITS), assiettes des avantages nature et du sursalaire
  mises à jour.
- Références : `docs/REFERENTIEL_CALCULS_CI.md`, section 7.

#### Pages Nuxt des calculateurs
- `contrats/[contratId]/depart/index.vue` — formulaire de départ complet : choix du motif (licenciement, retraite, décès, fin de CDD, démission, rupture), saisie ou reprise automatique des 12 salaires de référence, gratification, congés payés (les deux méthodes comparées) et éléments complémentaires. Chaque section alimente un **aperçu en direct** avec le détail du barème, avant enregistrement du solde.
- `contrats/[contratId]/avantages-nature.vue` — écran de saisie mensuelle du barème DGI du 08/07/2024 : logement et charges, climatisation, piscine, domesticité, repas, véhicule. Évaluation fiscale à la volée (composantes détaillées, avantage imposable, brut imposable, assiette CNPS), enregistrement par période, liste et suppression des périodes, avantage récurrent.
- `depart/print-stc.vue` — reçu pour solde de tout compte enrichi d'une **annexe détaillant le calcul** : salaire de référence, barème par tranche, droits à congés, comparaison des deux méthodes, minimum conventionnel de gratification, frais funéraires et assiette de l'indemnité de fin de CDD.
- `layouts/blank.vue` — layout sans habillage, désormais présent : les pages d'impression qui déclaraient `layout: 'blank'` retombaient auparavant sur le layout avec navigation.
- Accès depuis la fiche contrat : boutons « Avantages en nature » et « Départ & solde de tout compte », plus « Recalculer » et « Reçu détaillé » une fois le départ enregistré.

#### Calculateurs réglementaires ivoiriens
- Nouveaux services purs : `app/services/indemnites_rupture.py` (licenciement, retraite, décès, fin de CDD), `app/services/conges_gratification.py` (congés payés, gratification annuelle) et `app/services/avantages_nature.py` (barème logement, domesticité, repas, véhicule).
- Table `avantages_en_nature` et nouvelles colonnes `contrats.smhc_mensuel`, `departs_salaries.motif_fin_contrat` / `sous_motif_fin_cdd` / `conditions_retraite_remplies`, `soldes_tout_compte.indemnite_fin_cdd` / `indemnite_deces` / `frais_funeraires` / `gratification` / `detail_calcul` — ajoutées en migration incrémentale dans `backend/schema.sql`.
- 9 endpoints API dont un solde de tout compte complet qui sélectionne automatiquement les composantes dues selon le motif de fin de contrat.
- **Intégration au bulletin** : les avantages en nature alimentent le brut imposable (donc la base de l'ITS) via des lignes `AN_*`, sont neutralisés sur le net par une retenue compensatoire (ce sont des gains non décaissés), et utilisent la **valeur réelle** pour l'assiette CNPS, distincte de l'évaluation forfaitaire fiscale.
- **Le calcul de l'indemnité de licenciement n'est plus figé à 0** : l'ancien code créait un solde de tout compte avec `indemnite_licenciement = 0.0`.
- `docs/REFERENTIEL_CALCULS_CI.md` : référentiel des règles, formules, exemples chiffrés et sources.
- Trois écrans Nuxt (départ, avantages en nature, reçu détaillé) et le layout `blank` manquant. Les payloads envoyés par les écrans sont verrouillés par des tests d'interface côté backend.
- `GET /contrats/{id}/solde-tout-compte` expose désormais `details` (détail de calcul désérialisé) et les nouvelles composantes ; le recalcul du total au `PUT` intègre fin de CDD, décès, frais funéraires et gratification — il les ignorait auparavant.
- 78 tests dédiés (calculateurs, API, intégration au bulletin) validés sur les montants exacts des classeurs fournis.

#### Mot de passe oublié
- Nouveau parcours complet : pages `/forgot-password` et `/reset-password`, lien « Mot de passe oublié ? » sur l'écran de connexion, et trois endpoints API (`forgot-password`, `reset-password/valider`, `reset-password`).
- Table `password_reset_tokens` ajoutée en migration incrémentale dans `backend/schema.sql` : jeton stocké **haché** (SHA-256), à **usage unique**, à durée limitée, avec cascade à la suppression du compte.
- Nouveau service `app/services/password_reset.py` (création, vérification, consommation, invalidation, purge) et `app/services/email_templates.py` pour le gabarit d'email.
- Réglages `FRONTEND_BASE_URL` et `PASSWORD_RESET_EXPIRE_MINUTES` ; la consommation d'un lien lève l'obligation de changer le mot de passe.
- 27 tests dédiés (usage unique, expiration, absence d'énumération, mot de passe faible, jeton haché, échappement HTML, limitation de débit) et 4 tests de navigation supplémentaires.

#### Emails (`app/services/email.py`)
- `send_email()` retourne désormais `(succès, message)` : les endpoints d'envoi de bulletin remontent un motif exploitable (« Authentification SMTP refusée », « Le destinataire … a été refusé ») au lieu d'un message générique.
- Ajout de `SMTP_TIMEOUT` (défaut 20 s) : sans lui, un serveur SMTP muet immobilisait un worker FastAPI, l'envoi étant synchrone dans la requête.
- Journalisation structurée (`logging`) à la place des `print`, erreurs typées et fermeture de connexion systématique (`finally`).
- `formataddr` pour le nom d'expéditeur et validation TLS explicite en mode SSL.
- 7 tests dédiés (envoi simulé) : retour, transmission du timeout, authentification refusée, serveur injoignable, destinataire refusé, SMTP non configuré, mode STARTTLS.
- Workflow CI GitHub Actions (tests backend, build frontend, détection de secrets).
- Endpoint `GET /api/v1/salaries/documents/{fichier}` (téléchargement contrôlé des pièces jointes).
- Middleware Nuxt `auth.global.ts` pour la navigation par rôle.

### [Unreleased] — Fonctionnalités initiales

#### Added
- Implémentation complète de l'architecture à 3 plateformes : **Cabinet**, **Client (Entreprise)** et **Employé (Salarié)**.
- Champ `role` (`cabinet`, `client`, `salarie`) et clé étrangère `dossier_id` sur le modèle `utilisateurs`.
- Modèle et table `periodes_paie` pour le suivi du statut de transmission de la paie mensuelle (`saisie_en_cours`, `transmis`, `calcule`, `valide`).
- Endpoints de gestion des variables collectives (`GET /dossiers/{id}/variables-mensuelles`) et de transmission officielle au cabinet (`POST /dossiers/{id}/periodes/{annee}/{mois}/transmettre`).
- Endpoint de calcul groupé de tous les bulletins d'un dossier en un clic (`POST /dossiers/{id}/bulletins/calculer-lot`).
- Interface client complète sous `/client` avec tableau de bord, saisie collective des variables (heures sup, congés, absences, primes), consultation des bulletins, annuaire du personnel et suivi des réclamations.
- Onglet « Accès Client (Entreprise) » intégré dans la vue détaillée d'un dossier cabinet ([`[id].vue`](file:///Users/macbookpro/devspace/logiciel_paie/frontend/app/pages/dossiers/%5Bid%5D.vue)) permettant de créer et administrer les accès RH des clients.
- Organisation incrémentale des migrations dans [`backend/schema.sql`](file:///Users/macbookpro/devspace/logiciel_paie/backend/schema.sql) à la fin du fichier, préservant l'historique et la structure des tables initiales.
- Cartes d'accès rapide en mode démo sur `/login` pour tester immédiatement chaque plateforme avec 1 clic.
- Mise à jour du fichier de schéma SQL central [`backend/schema.sql`](file:///Users/macbookpro/devspace/logiciel_paie/backend/schema.sql).

#### Fixed
- Ajout de la dépendance `psycopg[binary]>=3.1.0` dans [`backend/requirements.txt`](file:///Users/macbookpro/devspace/logiciel_paie/backend/requirements.txt) pour corriger l'erreur `ModuleNotFoundError: No module named 'psycopg'` lors de l'utilisation d'URLs `postgresql+psycopg://`.
- Normalisation automatique des schémas d'URL PostgreSQL (`postgres://` vers `postgresql://`) et compatibilité duale `psycopg` / `psycopg2` dans [`backend/app/database.py`](file:///Users/macbookpro/devspace/logiciel_paie/backend/app/database.py), [`backend/alembic/env.py`](file:///Users/macbookpro/devspace/logiciel_paie/backend/alembic/env.py) et [`backend/alter_db.py`](file:///Users/macbookpro/devspace/logiciel_paie/backend/alter_db.py).
