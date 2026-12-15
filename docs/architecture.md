# Architecture

```
                    ┌──────────── réseau interne de l'instance ────────────┐
navigateur ──► Caddy :80 ──/api/*──► API FastAPI :8000 ──gRPC──► moteur-paie (Go) :50051
   │            (frontend Nuxt      │      │
   │             statique)          │      └──► worker (tâches de fond)
   │                                │
   │                                └──SQL / Redis / S3──► services mutualisés de la Console
   │                                                      (PostgreSQL : 1 base par cabinet, Redis, RustFS)
   └── cookie httpOnly payohada_refresh (Path=/api/v1/auth)
```

| Service | Rôle | Image |
|---|---|---|
| `caddy` | Sert le frontend Nuxt (SPA statique) et proxifie `/api/*` vers l'API | `frontend/Dockerfile` |
| `backend` | API FastAPI (`WEB_CONCURRENCY` processus) : authentification, règles d'accès, lecture/écriture de la base, éditions, déclarations | `backend/Dockerfile` |
| `worker` | Tâches de fond : calcul de paie en lot, envois de bulletins par e-mail, PDF groupés, imports | `backend/Dockerfile` |
| `moteur-paie` | Calcul de paie en Go, appelé en gRPC. Ne lit ni n'écrit la base | `moteur-paie/Dockerfile` |
| `sauvegardes` | Sauvegarde chiffrée nocturne de la base et des fichiers, exercice de restauration le dimanche ([runbook](exploitation/sauvegardes.md)) | `sauvegardes/Dockerfile` |

**Supervision.** Chaque instance expose ses métriques Prometheus sur
`/api/v1/internal/metriques` (clé de service) et remonte ses erreurs (API,
worker, navigateur) à Bugsink, étiquetées par cabinet et par version. Tableau
de bord, alertes et réglages : [runbook](exploitation/observabilite.md).

**Services mutualisés (Console).** PostgreSQL, Redis et le stockage S3/RustFS
n'ont pas de service dans cette pile : ils sont hébergés et gérés par la
Console pour tous les cabinets. Chaque cabinet possède **sa propre base** dans
le PostgreSQL mutualisé ; l'instance la reçoit par `DATABASE_URL`. Elle reçoit
également `REDIS_URL` (sessions, révocations, limiteurs partagés) et les
variables `S3_*` (fichiers). Le schéma de la base du cabinet est géré par
Alembic (`backend/alembic/`) : migré au démarrage de l'API, ou, avec un rôle
d'application limité au DML, par `./migrer.sh` lancé à part par la Console
(`DATABASE_URL_MIGRATION`, puis `MIGRATIONS_AU_DEMARRAGE=non`).

Avec un PostgreSQL partagé entre cabinets, chaque processus ouvre son propre
pool de connexions (`DB_POOL_SIZE` + `DB_MAX_OVERFLOW`, 2 + 3 par défaut en
conteneur). Pour un grand nombre de cabinets, prévoir un pooler (PgBouncer)
ou réduire encore ces valeurs afin de ne pas saturer `max_connections`.

**Console.** Les routes `/api/v1/internal/*` (création du propriétaire et des
co-administrateurs, usage agrégé, journal d'audit) sont réservées à la
Console : clé `X-Service-Key` = `INTERNAL_SERVICE_KEY`, propre à chaque
cabinet. Les opérations sensibles (constantes, plan de paie, validation des
bulletins, suspension, comptes créés par la Console) sont tracées dans
`journal_audit`, dans la transaction de l'opération.

**Santé.** `GET /api/v1/sante` (alias `/api/v1/health`, public, sans données) : 503 si la base ne
répond pas, sinon 200 avec `ok` ou `degrade` et l'état de Redis, du moteur et
du stockage des fichiers. Sert de healthcheck au service `backend` ; Caddy
attend qu'il soit sain.

## Moteur de paie (`moteur-paie/`)

Contrat : `proto/paie/v1/moteur.proto`. Stubs générés par `scripts/gen-proto.sh`
(commités dans `moteur-paie/gen` et `backend/app/moteur/_gen`).

Le moteur reçoit **toutes** les données d'un calcul dans la requête (contrat,
salarié, variables du mois, absences RH, prêts, solde de tout compte,
constantes actives du pays) et renvoie les lignes et totaux. L'API lit la base,
appelle le moteur, puis persiste. Conséquences :

- deux appels identiques donnent le même résultat ; le moteur se teste sans base
  et se réplique sans précaution ;
- une indisponibilité du moteur renvoie un **503** sans rien écrire en base
  (l'appel a lieu avant toute écriture) ;
- les erreurs de saisie (`INVALID_ARGUMENT`) deviennent des `ValueError` côté
  Python, donc des 400 comme auparavant.

| RPC | Usage |
|---|---|
| `CalculerBulletin` | Bulletin mensuel : brut, absences, HS, avantages en nature, CNPS, ITS, net, résolution net → brut |
| `CalculerBulletins` | Lot de bulletins (paie d'un dossier, recalcul après une absence), calculés en parallèle |
| `SimulerBulletin` | Simulateur (aucun contrat en base) |
| `CalculerIts`, `ResoudreBrutEtSursalaire`, `MajorationHeureSup` | Briques réutilisées par d'autres écrans |
| `CalculerAvantageVehicule`, `CalculerAvantagesNature` | Barème DGI du 08/07/2024 |
| `CalculerIndemniteRupture`, `CalculerIndemniteDeces`, `CalculerIndemniteFinCdd` | Décret 2017-210, art. 15.8 |
| `CalculerCongesPayes`, `CalculerGratification` | Congés payés, gratification annuelle |

**Parallélisme.** gRPC sert chaque appel dans sa propre goroutine. Pour un
lot, `CalculerBulletins` répartit les bulletins sur un pool de goroutines et
range chaque résultat à l'index de sa requête (ordre conservé). Un sémaphore
partagé par toutes les requêtes borne le nombre de bulletins calculés en même
temps à `MOTEUR_PAIE_PARALLELISME` (défaut : nombre de cœurs), y compris les
appels unitaires. Une erreur de saisie ou une panique n'échoue que son
bulletin ; une annulation (délai dépassé côté API) arrête le lot. Côté API,
`payroll.calculer_bulletins` prépare toutes les requêtes, fait **un seul**
appel, puis enregistre les bulletins en une transaction. Sur 1 000 bulletins,
le moteur passe de 6,9 ms (un cœur) à 3,2 ms (8 cœurs).

**Préparation et écriture groupées.** Le moteur ne pèse presque rien : le
coût d'un lot est la base. `payroll._DonneesPeriode` lit tout ce dont le
moteur a besoin avec **une requête par nature de donnée** (salariés, primes,
absences, prêts…) pour l'ensemble des contrats, puis `_ecrire` remplace les
lignes et variables en quelques `INSERT` groupés et un seul `COMMIT`. Mesure
sur PostgreSQL, 500 salariés : 17,8 s et 18 000 requêtes avant, **0,5 s et
28 requêtes** après ; 5 000 salariés : 6 s. Le nombre de requêtes ne dépend
plus du nombre de contrats (`test_calcul_lot`).

Les modules Python historiques (`app/services/payroll.py`,
`simulation_paie.py`, `avantages_nature.py`, `indemnites_rupture.py`,
`conges_gratification.py`) gardent leur interface : ils traduisent vers le
moteur. Restent en Python les utilitaires de dates servant à préparer les
saisies (`anciennete_en_mois`, `jours_service_annuels`…) et les agrégations de
reporting (cumuls, déclarations CNPS, DISA/DASC), qui lisent des bulletins déjà
calculés.

**Montants.** En base, les montants sont des `NUMERIC(14,2)` exacts au
centime (migration `0005_montants_exacts`) : plus de bruit binaire dans les
sommes (masse salariale, déclarations). Python les lit en `float`
(`asdecimal=False`) et le moteur calcule en `float64` arrondi au centime,
comme avant : la conversion n'a changé aucun résultat (recalcul de 400
bulletins identique au centime). En SQLite (développement, tests), ces
colonnes restent stockées en réel.

**Exactitude.** Les résultats sont identiques au centime à ceux de l'ancien
moteur Python : `round()` reproduit (égalité vers le pair), produits convertis
en `float64` pour empêcher la fusion FMA sur arm64, sommes naïves comme
`sum()` en Python 3.11. La parité a été vérifiée sur 1 000 scénarios aléatoires
par famille de calcul lors de la migration.

## Fichiers des cabinets (S3 externe)

Le stockage est le **RustFS mutualisé géré par la Console** : cette pile ne le
déploie plus. L'API utilise le bucket configuré par `S3_BUCKET` (défaut
`payohada-documents`), créé au premier usage s'il manque. Chaque fichier est
rangé sous le préfixe de son cabinet (l'identifiant du compte propriétaire) :

| Clé | Contenu |
|---|---|
| `cabinets/<cabinet>/salaries/<salarié>/<salarié>_<uuid>.<ext>` | Pièces jointes RH |
| `cabinets/<cabinet>/imports/<uuid>_<nom>` | Fichiers d'import, le temps de l'analyse et de l'exécution |

- Le bucket est **privé** et le stockage S3 n'est pas exposé par cette pile :
  l'API détient les clés et applique son contrôle de portée avant de servir un
  fichier (`GET /api/v1/salaries/documents/{nom}`). Le préfixe par cabinet sert
  à l'exploitation (volume, export ou purge d'un cabinet).
- Le préfixe `cabinets/<cabinet>` utilise l'identifiant **local** du cabinet :
  si plusieurs instances PayOHADA partagent le même RustFS, chacune doit avoir
  son **propre bucket** (recommandé), sinon deux bases pourraient écrire sous
  le même préfixe. Le service `sauvegardes` mire le bucket configuré par
  `S3_BUCKET` : un bucket par cabinet rend donc chaque sauvegarde indépendante.
- Les URL enregistrées en base ne contiennent pas la clé : changer de stockage
  ne demande aucune migration de données.
- Sans `S3_ENDPOINT` (développement, tests), les mêmes clés sont écrites sur
  disque dans `STOCKAGE_DOSSIER_LOCAL`.
- Les logos des entreprises restent en base (`dossiers.logo`, 1 Mo au plus).
- Reprise des fichiers écrits sur disque vers le stockage S3 :
  `python migrer_fichiers.py --dry-run`, puis sans `--dry-run`.

**Console.** Le RustFS est mutualisé au niveau de la Console pour tous les
cabinets. Renseigner dans l'environnement de l'instance :
`S3_ENDPOINT`, `S3_ACCESS_KEY`, `S3_SECRET_KEY`, `S3_BUCKET`
(et `S3_REGION` si nécessaire), fournis par la Console. Sauvegarder les
fichiers est la responsabilité du service `sauvegardes` (ou de la Console) ;
dans tous les cas, les sauvegardes doivent inclure ce bucket externe.

## Authentification

- **Jeton d'accès** : JWT HS256 signé par l'API (`JWT_SECRET`), 15 minutes, porte
  `sub`, `dom` (espace du cabinet), `jti`, `typ=access`. Gardé en mémoire par
  le frontend, jamais dans `localStorage`.
- **Jeton de rafraîchissement** : 256 bits aléatoires, cookie `httpOnly`,
  `Secure`, `SameSite=Strict`, limité à `/api/v1/auth`. Seule son empreinte
  SHA-256 est stockée dans Redis. Usage unique : `/auth/refresh` le remplace.
  Un jeton rejoué révoque toute la famille issue de la même connexion, sauf
  dans les 30 s qui suivent son échange (`REFRESH_REUSE_GRACE_SECONDS`) :
  plusieurs onglets se renouvellent souvent au même instant.
- `/auth/logout` révoque la famille et le `jti` du jeton d'accès en cours.
- Changement ou réinitialisation du mot de passe : toutes les sessions du
  compte sont fermées.
- Sans `REDIS_URL`, sessions et limiteurs sont tenus en mémoire (développement,
  tests). Si Redis tombe en production : les limiteurs laissent passer
  (journalisé), l'authentification répond 503.
- Redis étant mutualisé entre les cabinets, chaque instance isole ses clés par
  un préfixe (`REDIS_PREFIXE`, sinon `payohada:<nom de la base>`), afin que
  deux cabinets ne partagent ni sessions ni compteurs de débit.

## Tâches de fond (`worker`)

Les traitements longs ne s'exécutent plus dans la requête HTTP : la route
enregistre une `Tache` et répond **202** ; le navigateur suit
`GET /api/v1/taches/{id}` (statut, `progression` / `total`, puis `resultat`
ou `erreur`) — composable `useTaches`.

| Route | Tâche | Résultat |
|---|---|---|
| `POST /dossiers/{id}/bulletins/calculer-lot` | calcul de tout un dossier (cabinet propriétaire) | calculés, erreurs par salarié |
| `POST /bulletins/calculer-selection` | calcul d'une sélection de contrats | idem |
| `POST /bulletins/envoyer-lot` | envoi aux salariés ou au gestionnaire | envoyés, erreurs par bulletin |
| `POST /bulletins/pdf-lot` | PDF groupé (un bulletin par page) | `GET /taches/{id}/fichier` |
| `POST /imports/{id}/executer` | exécution d'un import analysé | créations, mises à jour, erreurs |

* **File dans PostgreSQL** (table `taches` de la base du cabinet) : la tâche
  est créée dans la transaction de la requête, elle ne peut pas être perdue. Le worker réserve
  la plus ancienne avec `FOR UPDATE SKIP LOCKED` : plusieurs fils
  (`TACHES_PARALLELISME`) ou plusieurs conteneurs se partagent la file sans
  doublon.
* **Droits** vérifiés par la route, avant la création de la tâche ; une tâche
  n'est visible que de son auteur.
* **Arrêt** (SIGTERM) : plus de réservation, les tâches en cours se terminent
  (`stop_grace_period: 5m`). Une tâche dont le worker a disparu (plus de
  battement depuis 2 min) passe en échec « interrompue » ; elle n'est pas
  rejouée d'office (un envoi d'e-mails ne doit pas partir en double).
* **Rétention** : tâches finies et fichiers produits purgés après
  `TACHES_RETENTION_JOURS` (7).
* **Sans PostgreSQL** (développement SQLite, tests) : `TACHES_EXECUTION`
  vaut `immediate`, la tâche s'exécute dans la requête et la réponse 202 porte
  déjà son résultat.

**Démarrage de l'API.** `docker-entrypoint.sh` applique les migrations, lance
`python -m app.initialisation` (référentiels de paie, sous-domaines) **une
fois**, puis démarre `WEB_CONCURRENCY` processus uvicorn (un seul sans Redis,
les sessions étant alors en mémoire). En développement, l'API fait cette
initialisation à son démarrage (`INITIALISATION_AU_DEMARRAGE`), plus à
l'import du module.

## Développement local

```bash
# Moteur de paie
cd moteur-paie && go run ./cmd/moteur-paie            # écoute sur :50051

# API (SQLite, sessions en mémoire ; tables créées depuis les modèles)
cd backend && JWT_SECRET=dev-$(openssl rand -hex 16) .venv/bin/uvicorn app.main:app --reload

# Worker des tâches de fond (PostgreSQL uniquement ; avec SQLite, les tâches
# s'exécutent dans la requête)
cd backend && .venv/bin/python -m app.taches.worker

# Frontend
cd frontend && bun dev
```

Le frontend tire ses types de l'API du schéma OpenAPI versionné
(`frontend/openapi.json`) : après une modification de l'API, lancer
`python backend/exporter_openapi.py` puis `bun run types:api` dans `frontend/`
(contrôlé en CI).

Les tests backend compilent et démarrent eux-mêmes le moteur :

```bash
cd backend && .venv/bin/python -m unittest discover -s tests -t .
# Sur PostgreSQL, schéma construit par Alembic (comme la CI) :
DATABASE_URL_TESTS=postgresql://… .venv/bin/python -m unittest discover -s tests -t .
# Contre un vrai Redis :
REDIS_URL_TESTS=redis://localhost:6379/15 .venv/bin/python -m unittest discover -s tests -t .
# Contre un stockage S3 de test (bucket payohada-tests) :
S3_ENDPOINT_TESTS=http://localhost:9000 S3_ACCESS_KEY_TESTS=… S3_SECRET_KEY_TESTS=… \
  .venv/bin/python -m unittest discover -s tests -t .
cd moteur-paie && go test ./...
```

Pile complète sur un poste, avec PostgreSQL, Redis et RustFS locaux à la place
des services mutualisés de la Console :
`docker compose -f docker-compose.yml -f docker-compose.services.yml up -d --build`
(variables à renseigner en tête de `docker-compose.services.yml`).
Elle exige un PostgreSQL mutualisé accessible par `DATABASE_URL` (une base par
cabinet), un Redis mutualisé par `REDIS_URL` et, pour les fichiers, le stockage
S3 de la Console (`S3_*`).
