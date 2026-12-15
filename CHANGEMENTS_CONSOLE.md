# Changements à apporter à PayOHADA Console

**Objet du document** : décrire les évolutions à porter dans le dépôt
[payohada-console](https://github.com/davidagoua/payohada-console) pour aligner
la Console sur la nouvelle architecture de PayOHADA Paie.

**Date** : 14 décembre 2026
**Référence côté application** : branche `refonte/postgres-redis-go-engine`
**Portée** : la Console devient le point de contrôle unique ; PostgreSQL, Redis
et RustFS deviennent des services mutualisés ; chaque cabinet conserve sa propre
instance applicative et sa propre base.

> Ce document liste les changements **côté Console**. Les prérequis qui doivent
> être livrés côté PayOHADA Paie sont regroupés dans la section 14 pour servir
> de contrat entre les deux dépôts. Tant qu'ils ne sont pas livrés, la Console
> ne doit pas considérer que la nouvelle architecture est disponible.

---

## 1. Résumé de la cible

```text
                         ┌──────────────────────────────┐
                         │       PayOHADA Console       │
                         │  registre, provisioning,     │
                         │  facturation, sauvegardes,   │
                         │  versions, supervision       │
                         └──────────────┬───────────────┘
                                        │
          ┌─────────────────────────────┼─────────────────────────────┐
          │                             │                             │
   ┌──────▼──────┐              ┌───────▼───────┐            ┌────────▼───────┐
   │ Instance     │              │ Instance      │            │ Instance       │
   │ cabinet A    │              │ cabinet B     │            │ cabinet C      │
   │ backend      │              │ backend       │            │ backend        │
   │ worker       │              │ worker        │            │ worker         │
   │ moteur Go    │              │ moteur Go     │            │ moteur Go      │
   │ caddy        │              │ caddy         │            │ caddy          │
   └──────┬───────┘              └───────┬───────┘            └────────┬───────┘
          │                              │                             │
          └──────────────────────────────┼─────────────────────────────┘
                                         │
                  ┌──────────────────────▼──────────────────────┐
                  │           Services mutualisés                 │
                  │  PostgreSQL 17 : une base par cabinet        │
                  │  Redis 7      : clés préfixées par cabinet    │
                  │  RustFS       : un bucket par cabinet         │
                  └───────────────────────────────────────────────┘
```

Principes à appliquer :

1. **La Console est seule à créer, supprimer et migrer les bases**. L'instance
   applicative n'a qu'un rôle PostgreSQL **DML** (lecture/écriture des données),
   sans DDL ni `CREATEDB`.
2. **La Console est seule à sauvegarder et restaurer**. Le service de sauvegarde
   embarqué dans PayOHADA Paie (`sauvegardes/`) disparaît.
3. **La Console est seule à migrer le schéma**. L'application ne lance plus
   `alembic upgrade head` à son démarrage.
4. **Les services stateful sont mutualisés** : un PostgreSQL, un Redis et un
   RustFS pour toute la flotte, avec une isolation logique par cabinet
   (base, rôle, préfixe Redis, bucket et clés S3 dédiés).
5. **Chaque cabinet garde son instance applicative** avec ses propres secrets
   (`JWT_SECRET`, `INTERNAL_SERVICE_KEY`, identifiants de sa base, de son bucket,
   etc.). Un secret ne doit jamais être partagé entre cabinets.

Ce modèle remplace le modèle actuel de la Console :

- plus de **Supabase allégé par cabinet** (`<prefixe>-db`, `<prefixe>-auth`,
  `<prefixe>-rest`, `<prefixe>-kong`) ;
- plus de Caddy qui relaie `/auth/v1` et sert `/env.json` ;
- plus de variables `SUPABASE_*`, `SERVICE_PASSWORD_*` ni de secrets Supabase
  par cabinet ;
- plus de conteneur PostgreSQL/Redis/RustFS par cabinet ;
- plus de service `sauvegardes` dans l'instance.

---

## 2. Ce qui est aujourd'hui dans la Console et devient obsolète

État constaté dans le dépôt Console (branche `main`, Console 0.1.9) :

| Élément actuel | Fichier / mécanisme | Décision |
|---|---|---|
| Supabase allégé par cabinet | `internal/jobs/supabase-lite.yml`, `internal/jobs/compose.go` | À supprimer / remplacer |
| Variables Supabase dans le compose | `SERVICE_PASSWORD_*`, `SERVICE_SUPABASEANON_KEY`, `SUPABASE_URL`, `SUPABASE_JWT_SECRET` | À supprimer |
| Caddy `/auth/v1` et `/env.json` | `caddyfile()` dans `internal/jobs/compose.go` | À supprimer ; ne garder que l'API, les fichiers statiques et les en-têtes de sécurité |
| Intégration « lot 0 » Supabase | `payohada-lot0/` | Obsolète : il cible l'ancienne application (GoTrue/PostgREST, authentification Supabase, `/env.json`) |
| Healthcheck sur `/api/v1/health` | `stepHealth` dans `internal/jobs/steps.go` | À aligner avec le contrat de santé de la refonte (voir §14) |
| Suspension par SQL applicatif | `hostctl set-suspended` → `UPDATE utilisateurs SET cabinet_suspendu` | À remplacer (voir §10) |
| Usage par SQL applicatif | `hostctl usage` → tables `utilisateurs`/`dossiers`/`salaries`/`bulletins_paies`, filtre `is_admin` (colonne supprimée par la migration `0006`) | À adapter (voir §11) |
| Sauvegarde par `docker exec` dans `<prefixe>-db` | `hostctl db-dump`, `db-dump-all` | À réécrire pour le PostgreSQL mutualisé (voir §12) |
| Dump avec l'utilisateur `supabase_admin` | `cmd/hostctl/main.go` | À supprimer |
| Job de mise à jour | non implémenté | À implémenter (voir §7) |
| Images backend + Caddy uniquement | `hostctl release-images` | Ajouter l'image du moteur Go |
| Création du propriétaire via `/api/v1/internal/*` | `stepOwner`, `stepAddAdmin`, `creerCompte` | À conserver comme principe, mais le contrat doit être porté sur la refonte (authentification locale, pas Supabase) |
| Deux administrateurs possibles | Console `admins` avec TOTP + application `is_admin` | **Fait** : la Console est la seule administration plateforme ; `is_admin` est supprimé de l'application (migration `0006`, qui supprime ces comptes) |

Les décisions d'architecture à remplacer ou compléter :

- ADR-005 (compose généré, noms uniques, image commune) est toujours valable
  pour les **instances applicatives** ; les noms uniques `<préfixe>-*` restent
  nécessaires sur le réseau partagé.
- ADR-006 (Supabase allégé par cabinet) est remplacée par la présente cible.
- Le modèle « base par cabinet dans un Supabase dédié » est remplacé par
  « base par cabinet dans un PostgreSQL mutualisé ». Un nouvel ADR est à écrire.

---

## 3. Modèle de données et secrets de la Console

### 3.1 Données à porter par cabinet

Le modèle `cabinets` / `instances` / `secrets` peut être conservé, avec les
informations suivantes (colonnes ou secrets, au choix, mais sans doublon de
source de vérité) :

| Information | Où la stocker | Remarque |
|---|---|---|
| Nom de la base PostgreSQL du cabinet | `instances.db_name` (déjà présent) ou secret | Doit être unique sur le serveur mutualisé |
| Rôle PostgreSQL runtime (DML) | `instances` / `secrets` | Ne doit pas avoir `CREATEDB`, `CREATEROLE`, ni `CREATE` sur le schéma |
| Rôle PostgreSQL de migration (DDL) | `secrets` uniquement | Jamais injecté dans l'instance runtime |
| Rôle / accès de sauvegarde | `secrets` uniquement | Peut être un rôle dédié ou le rôle admin de la Console |
| `DATABASE_URL` (runtime) | `secrets` | URL construite avec le rôle runtime |
| `DATABASE_URL_MIGRATION` | `secrets` | Utilisée uniquement par le job de migration |
| `REDIS_URL` / préfixe Redis | configuration partagée + `secrets` / `instances` | Le préfixe peut être dérivé du nom de la base |
| Bucket S3 du cabinet | `instances.s3_bucket` ou secret | Un bucket par cabinet |
| `S3_ENDPOINT`, `S3_ACCESS_KEY`, `S3_SECRET_KEY` | secrets / configuration | Clés S3 limitées au bucket du cabinet |
| `JWT_SECRET` | `secrets` | Unique par cabinet |
| `INTERNAL_SERVICE_KEY` | `secrets` | Clé déjà utilisée pour les appels Console → instance ; unique par cabinet |
| `SAUVEGARDE_*` | configuration Console | Les secrets de sauvegarde ne sont plus injectés dans les instances |

Les secrets restent chiffrés dans la Console (`secrets.valeur_enc`) et ne
doivent jamais être affichés dans les logs, les événements de job ou les
réponses HTTP.

**Contraintes de nommage.** PostgreSQL limite les identifiants à 63 octets et
S3 impose ses propres règles (minuscules, 3 à 63 caractères, pas de `_`). Ne pas
construire `db_name`, les rôles ou le bucket directement à partir du slug
complet, qui peut lui-même atteindre 63 caractères. Utiliser un identifiant
court et stable (par exemple le préfixe aléatoire de 12 caractères déjà généré
par `NewPrefix`) et le stocker dans `instances` ; le slug reste l'identifiant
d'affichage et de domaine. Dans les exemples SQL ci-dessous, `<slug>` désigne
cet identifiant court.

### 3.2 Paramètres à ajouter à la configuration de la Console

Noms indicatifs, à adapter aux conventions existantes de `internal/config` :

- `POSTGRES_ADMIN_URL` (ou hôte/port/base admin + utilisateur/mot de passe) pour
  créer bases et rôles ;
- `POSTGRES_BACKUP_URL` ou rôle de sauvegarde si distinct de l'admin ;
- `REDIS_URL` (ou hôte/port/mot de passe) pour la flotte ; préfixe par cabinet ;
- `RUSTFS_ENDPOINT`, clés d'administration pour créer les buckets et les clés
  par cabinet ;
- chemin/URL de destination des sauvegardes chiffrées et paramètres de
  rétention ;
- éventuellement `RELEASE_ENGINE_IMAGE` / convention de nommage des images
  moteur.

Ces secrets de service restent dans la Console. Ils ne doivent pas être écrits
dans le compose d'une instance.

### 3.3 Jobs

Le type `jobs.type` actuel n'accepte que `create`, `add_admin`, `suspend`,
`resume`. Il faut ajouter au minimum :

- `migrate` : appliquer les migrations d'une version (peut être une étape du
  job `create` et du job `update`) ;
- `update` : déployer une nouvelle version applicative avec migration ;
- `backup` : sauvegarde planifiée ou manuelle d'un cabinet ;
- `restore` : restauration d'une base ou des fichiers ;
- `archive` / `delete` : archivage et suppression contrôlée.

Les étapes de création/ mise à jour doivent être **idempotentes et
reprenables** : un job interrompu ne doit pas recréer une base, une clé ou un
bucket existant, ni laisser une instance dans un état incohérent.

Prévoir les statuts ou étapes nécessaires pour distinguer « instance en cours de
migration » d'une instance active, et exposer ces étapes dans l'interface
(`jobs` / `job_events`).

---

## 4. Création d'un cabinet : nouveau déroulé

Le job `create` ne doit plus créer de Supabase. Déroulé cible :

1. **Vérifier la capacité** : mémoire de l'hôte, nombre d'instances, espace
   disque, connexions PostgreSQL, espace des buckets. Les seuils actuels
   `MaxCabinets` / RAM ne suffisent plus : le coût des services stateful est
   mutualisé, mais chaque cabinet ajoute une base, un bucket et des connexions.
2. **Réserver les noms** : base PostgreSQL (`cabinet_<slug>`), rôles
   (`cab_<slug>_app`, `cab_<slug>_mig`), bucket S3 (`cabinet-<slug>`), préfixe
   Redis.
3. **Générer les secrets** : mots de passe des rôles DB, `JWT_SECRET`,
   `INTERNAL_SERVICE_KEY`, mot de passe initial du propriétaire, clés S3 du
   bucket. Les stocker chiffrés, avant toute action irréversible.
4. **Créer la base et les rôles** sur le PostgreSQL mutualisé :
   - base possédée par le rôle de migration ;
   - rôle runtime DML uniquement ;
   - `GRANT` sur les tables et séquences existantes + `ALTER DEFAULT PRIVILEGES`
     pour les tables/séquences futures (voir §5) ;
   - aucun accès de la Console au rôle runtime pour faire du DDL.
5. **Créer le bucket S3** et des clés limitées à ce bucket. Le bucket doit être
   privé.
6. **Créer le service Coolify** de l'instance avec les images de la release en
   cours :
   - `<préfixe>-moteur-paie` (ou nom retenu pour le moteur Go) ;
   - `<préfixe>-backend` ;
   - `<préfixe>-worker` (même image que le backend) ;
   - `<préfixe>-caddy`.
   Injecter les variables runtime (voir §8), **sans** `DATABASE_URL_MIGRATION`
   ni aucun identifiant admin PostgreSQL.
7. **Appliquer les migrations** avant de démarrer l'API : lancer un job
   one-shot avec l'image backend et `DATABASE_URL_MIGRATION`, commande
   `./migrer.sh` (voir §7). En cas d'échec, ne pas démarrer l'API et laisser le
   job en échec avec les logs utiles.
8. **Démarrer l'instance**, attendre le healthcheck applicatif, vérifier que la
   base est à jour.
9. **Créer le propriétaire** via l'endpoint interne
   `POST /api/v1/internal/proprietaire` avec `X-Service-Key`. Un `409` signifie
   que le compte existe déjà (reprise d'un job) et doit être traité comme un
   succès. Le mot de passe initial est affiché une seule fois puis supprimé.
10. **Activer le cabinet** (`statut = actif`) et enregistrer la version déployée.

Le job `add_admin` peut rester, mais il doit appeler le nouvel endpoint interne
et non plus dépendre de Supabase.

### Cas de l'instance « entreprise »

Le type `entreprise` (une seule société, arrivée directe sur l'établissement)
reste porté par la Console. La base et le bucket sont créés de la même façon ;
seul le parcours d'accueil diffère. Aucune adaptation « Supabase » ne doit être
conservée pour ce type.

---

## 5. Rôles PostgreSQL et privilèges

Chaque cabinet doit avoir au minimum :

- un **rôle de migration** propriétaire de la base et des objets (DDL) ;
- un **rôle runtime** avec uniquement les droits DML nécessaires ;
- un **accès de sauvegarde** gardé par la Console (rôle dédié ou admin).

Exemple de principes à appliquer, à adapter aux noms retenus (à exécuter par
le rôle admin de la Console) :

```sql
-- Création (base + rôles)
CREATE ROLE cab_<slug>_mig LOGIN PASSWORD '<secret>';
CREATE ROLE cab_<slug>_app LOGIN PASSWORD '<secret>';
CREATE DATABASE cabinet_<slug> OWNER cab_<slug>_mig;
REVOKE ALL ON DATABASE cabinet_<slug> FROM PUBLIC;
GRANT CONNECT ON DATABASE cabinet_<slug> TO cab_<slug>_app, cab_<slug>_mig;

-- Dans la base cabinet_<slug>
GRANT USAGE ON SCHEMA public TO cab_<slug>_app;

-- Droits sur l'existant
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO cab_<slug>_app;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO cab_<slug>_app;

-- Droits sur les tables/séquences créées plus tard par les migrations
ALTER DEFAULT PRIVILEGES FOR ROLE cab_<slug>_mig IN SCHEMA public
  GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO cab_<slug>_app;
ALTER DEFAULT PRIVILEGES FOR ROLE cab_<slug>_mig IN SCHEMA public
  GRANT USAGE, SELECT ON SEQUENCES TO cab_<slug>_app;

-- La table de version Alembic n'a pas à être modifiable par le runtime
REVOKE ALL ON TABLE alembic_version FROM cab_<slug>_app;
-- Le journal d'audit ne se modifie pas (à rejouer après la migration 0004)
REVOKE UPDATE, DELETE ON TABLE journal_audit FROM cab_<slug>_app;
```

Points d'attention :

- Le rôle runtime ne doit pas avoir `CREATEDB`, `CREATEROLE`, `SUPERUSER`, ni
  `CREATE` sur le schéma ou la base.
- Les `ALTER DEFAULT PRIVILEGES` doivent être posés **avant** les migrations
  ou rejoués après, pour couvrir les tables créées par une nouvelle migration.
- La Console ne doit pas réutiliser le rôle runtime pour faire du DDL ou des
  sauvegardes.
- Le rôle de migration n'a pas besoin d'être injecté dans l'instance runtime.
  Il n'est utilisé que par le job one-shot de migration.
- Si les migrations créent des extensions, des types ou des schémas
  supplémentaires, les privilèges doivent être revus en conséquence.

---

## 6. Contrat de configuration d'une instance

Le compose généré par la Console doit injecter les variables suivantes dans
`<préfixe>-backend` et `<préfixe>-worker`. Les valeurs sont propres au cabinet,
sauf mention contraire.

| Variable | Source | Obligatoire | Remarque |
|---|---|---:|---|
| `DATABASE_URL` | secret Console, rôle runtime | oui | Base du cabinet sur le PostgreSQL mutualisé ; rôle DML uniquement |
| `REDIS_URL` | configuration Console | oui | Redis mutualisé |
| `REDIS_PREFIXE` | secret/instance | non | Vide = dérivé du nom de la base par l'application |
| `DB_POOL_SIZE` | configuration | non | Défaut conteneur : 2 |
| `DB_MAX_OVERFLOW` | configuration | non | Défaut conteneur : 3 |
| `S3_ENDPOINT` | configuration Console | oui | Endpoint du RustFS mutualisé |
| `S3_ACCESS_KEY` / `S3_SECRET_KEY` | secret Console | oui | Clés limitées au bucket du cabinet |
| `S3_BUCKET` | instance | oui | Bucket dédié au cabinet |
| `S3_REGION` | configuration | non | Défaut `us-east-1` |
| `JWT_SECRET` | secret Console | oui | Unique par cabinet |
| `INTERNAL_SERVICE_KEY` | secret Console | oui | Protège les endpoints internes de l'instance |
| `MOTEUR_PAIE_ADDR` | instance | oui | Adresse unique du moteur de l'instance, ex. `<préfixe>-moteur-paie:50051` |
| `TACHES_EXECUTION` | instance | oui | `file` |
| `TACHES_PARALLELISME` | configuration | non | Défaut 2 |
| `WEB_CONCURRENCY` | configuration | non | Défaut 2 |
| `CORS_ORIGINS` | instance | oui | URL publique du cabinet |
| `FRONTEND_BASE_URL` | instance | oui | URL publique du cabinet |
| `SMTP_*`, `EMAIL_FROM*` | configuration Console | non | SMTP mutualisé ; à ne pas dupliquer par cabinet sauf besoin |
| `DEBUG` | instance | oui | `false` |
| `MOTEUR_PAIE_PARALLELISME` | configuration | non | Éventuellement par instance |
| `BUGSINK_DSN` | configuration Console | non | DSN commun à la flotte ; les erreurs sont étiquetées par cabinet |
| `INSTANCE_NOM` | instance | non | Nom du cabinet dans Bugsink ; vide = nom de la base |
| `VERSION_DEPLOYEE` | release | non | Version déployée (sha/tag), `release` des erreurs ; aussi `NUXT_PUBLIC_VERSION_DEPLOYEE` côté frontend |
| `METRIQUES_PORT_WORKER` | configuration | non | Port interne des métriques du worker (ex. 9102), jamais publié |

Variables à **ne plus injecter** dans une instance :

- `POSTGRES_*` (hôte, base, utilisateur, mot de passe du serveur mutualisé) ;
- `DATABASE_URL_MIGRATION` (réservée au job de migration) ;
- `RUSTFS_*` (les variables applicatives sont `S3_*`) ;
- `SUPABASE_*`, `NUXT_PUBLIC_SUPABASE_*`, `SERVICE_PASSWORD_*`,
  `SERVICE_SUPABASEANON_KEY` ;
- `CABINET_URL` / `CABINET_SLUG` : la refonte actuelle ne les utilise pas pour
  l'isolation ; ne pas en dépendre (elles peuvent rester si l'application les
  utilise plus tard comme métadonnées, mais le bucket est la frontière de
  stockage).

Le frontend est une image commune par release, construite avec
`NUXT_PUBLIC_API_BASE=/api/v1` (ou l'URL publique de l'instance si le build
l'exige). **Aucun `/env.json` ni build par cabinet n'est nécessaire.**

Le secret `owner_initial_password` reste géré par la Console comme
aujourd'hui : il est transmis une fois à l'endpoint de création du propriétaire
et jamais écrit dans les logs.

---

## 7. Migrations et mises à jour

### 7.1 Ce qui change par rapport à l'application actuelle

L'application actuelle exécute `alembic upgrade head` dans
`backend/docker-entrypoint.sh`, avec le rôle de `DATABASE_URL`. C'est
incompatible avec un rôle runtime DML uniquement et avec des migrations
pilotées par la Console.

Côté PayOHADA, l'entrypoint doit être modifié pour ne plus faire que :

1. l'initialisation applicative (données de référence, DML) ;
2. le démarrage de l'API.

Les migrations doivent être lançables par un job one-shot, avec un rôle DDL,
via un script fourni par l'image backend, par exemple `./migrer.sh` :

```sh
DATABASE_URL_MIGRATION='postgresql://cab_<slug>_mig:...@postgres/cabinet_<slug>'
docker run --rm \
  --network <réseau-coolify> \
  -e DATABASE_URL_MIGRATION="$DATABASE_URL_MIGRATION" \
  <image-backend-de-la-release> ./migrer.sh
```

Le script applique les migrations avec `DATABASE_URL_MIGRATION` et n'est pas
utilisé par l'instance runtime. Le rôle de migration doit être fourni
uniquement à ce job.

### 7.2 Job de mise à jour

Le job « mettre à jour un cabinet » n'est pas implémenté dans la Console. Il
devient nécessaire, car chaque cabinet a sa propre base et sa propre version
d'Alembic. Déroulé recommandé :

1. vérifier la version cible et les migrations applicables ;
2. sauvegarder la base du cabinet avant migration (selon la politique définie) ;
3. lancer le job one-shot de migration avec la nouvelle image et le rôle de
   migration, avant de basculer le trafic ;
4. en cas de succès, mettre à jour les images de l'instance (backend, worker,
   Caddy, moteur) et redémarrer les services applicatifs ; mettre à jour
   `version_deployee` ;
5. en cas d'échec, conserver l'ancienne version et restaurer la base depuis la
   sauvegarde si nécessaire ;
6. journaliser les étapes et les logs de migration dans `job_events`.

Les migrations Alembic utilisent un verrou consultatif PostgreSQL par base ;
elles sont donc sûres si deux jobs visent la même base, mais la Console doit
tout de même sérialiser les jobs par cabinet. Les mises à jour doivent être
testées sur une instance de recette avant la généralisation.

L'application doit exposer dans son journal et/ou son healthcheck la version de
schéma attendue, afin que la Console puisse diagnostiquer une base non migrée.

---

## 8. Compose, images et Caddy

### 8.1 Images

La Console doit construire et référencer **trois images** par release :

- `backend` (API et worker partagent la même image) ;
- `caddy` (frontend statique + Caddy) ;
- `moteur-paie` (moteur de calcul Go).

`hostctl release-images` doit être étendu pour renvoyer ces trois images, et le
compose généré doit utiliser :

- `<préfixe>-backend` ;
- `<préfixe>-worker` ;
- `<préfixe>-moteur-paie` ;
- `<préfixe>-caddy`.

Les noms uniques restent obligatoires sur le réseau `coolify` partagé. Les
services ne doivent pas réutiliser les noms fixes du compose de développement
de PayOHADA (`backend`, `caddy`, `payohada-backend`…).

### 8.2 Services à retirer du compose généré

Retirer de chaque instance :

- les services Supabase (`<préfixe>-db`, `<préfixe>-auth`, `<préfixe>-rest`,
  `<préfixe>-kong`) ;
- tout service `postgres`, `redis`, `rustfs` ou `sauvegardes` local à
  l'instance ;
- les volumes correspondants.

Les services mutualisés sont configurés une fois au niveau de la Console (ou
de l'infrastructure) et ne figurent pas dans le compose de chaque cabinet.

### 8.3 Caddyfile généré

Le Caddyfile de l'instance doit :

- servir le frontend statique ;
- proxifier `/api/*` vers `<préfixe>-backend:8000` ;
- conserver les en-têtes de sécurité déjà générés (HSTS, nosniff, X-Frame-Options,
  Referrer-Policy) ;
- **ne plus** relayer `/auth/v1` et ne plus servir `/env.json` ;
- restreindre autant que possible l'accès public aux endpoints
  `/api/v1/internal/*` : ces endpoints sont destinés à la Console et ne
  devraient pas être ouverts à tout Internet. Prévoir une filtrage par IP de la
  Console, un réseau privé ou mTLS.

Le healthcheck de l'instance doit appeler le contrat de santé retenu (voir
§14) et non plus `/api/v1/health` par défaut si l'application expose seulement
`/api/v1/sante`.

### 8.4 Réseau

Les conseils de l'ADR-005 restent valables : le réseau `coolify` est partagé et
peut exposer les conteneurs entre eux. Pour des données de paie, envisager un
réseau par cabinet et des règles d'accès vers les services mutualisés. Au
minimum, les identifiants par cabinet et les buckets doivent empêcher un accès
logique aux données des autres cabinets ; l'isolation réseau est une défense
supplémentaire.

---

## 9. Application des migrations et initialisation

L'application initialise ses données de référence (constantes, plan de paie,
secteurs, grilles, modes de paiement) au démarrage avec des opérations **DML**
(idempotentes). Cela reste compatible avec le rôle runtime DML.

En revanche, la création des tables, index, contraintes et évolutions de schéma
doit être faite avant le premier démarrage par le job de migration (rôle de
migration). La Console doit donc :

- refuser de démarrer l'API si la migration initiale n'a pas réussi ;
- vérifier après démarrage que l'initialisation s'est bien terminée (healthcheck
  et logs) ;
- ne pas exécuter `alembic upgrade head` avec `DATABASE_URL` runtime.

Le peuplement des référentiels n'a pas besoin d'être fait par la Console avec
le rôle de migration : l'application le fait au démarrage avec le rôle runtime,
ce qui reste du DML. Si la Console préfère garantir un état initialisé avant
d'ouvrir le service, elle peut appeler le job d'initialisation avec le rôle de
migration, mais ce n'est pas obligatoire.

---

## 10. Suspension et réactivation

La suspension ne doit plus écrire dans `utilisateurs.cabinet_suspendu` par SQL :
ce champ appartient au modèle multi-cabinets de l'application et n'est pas un
mécanisme d'exploitation pour la Console. Il est appelé à disparaître avec la
couche plateforme applicative.

Mécanisme cible à choisir et à implémenter côté Console :

- **Option recommandée** : page/response de maintenance gérée par Caddy ou par
  la Console à l'entrée de l'instance, et arrêt du worker. Les données restent
  accessibles à la Console pour sauvegarde/usage ; les utilisateurs ne peuvent
  plus travailler. La réactivation rétablit le service sans redéployer.
- **Option simple** : arrêt des services applicatifs (backend, worker, moteur)
  via Coolify ; Caddy peut renvoyer une réponse de maintenance ou être arrêté
  aussi. Les sauvegardes de la base restent possibles côté Console.
- **Option à éviter** : ajouter un nouveau champ de suspension dans la base
  applicative et le piloter par SQL ; cela recrée une dépendance au schéma pour
  une opération d'exploitation.

Le job de suspension doit aussi :

- empêcher le worker de traiter de nouvelles tâches ;
- rester idempotent ;
- enregistrer le motif (`impaye` ou `manuel`) comme aujourd'hui ;
- ne pas supprimer la base, le bucket ni les secrets ;
- être appelé par la facturation et l'administration comme actuellement.

La réactivation doit rétablir l'accès à l'API et au worker, sans migration
inutile. La suspension doit être levée automatiquement au paiement uniquement
pour le motif `impaye`, comme le fait déjà le cycle de facturation.

---

## 11. Usage et facturation

La collecte d'usage actuelle (`hostctl usage`) interroge la base du cabinet en
SQL :

- elle recherche un conteneur `<préfixe>-db` ;
- elle filtre `utilisateurs.is_admin` ;
- elle lit `dossiers`, `salaries`, `bulletins_paies`.

Avec la nouvelle architecture :

- le conteneur `<préfixe>-db` n'existe plus ; interroger le PostgreSQL
  mutualisé par le nom de la base du cabinet ;
- `is_admin` n'existe plus (migration `0006`) : un SQL qui la filtre échoue ;
- ne pas utiliser le rôle runtime pour la collecte : créer un rôle
  **lecture seule** dédié à l'usage, ou exposer un endpoint applicatif
  interne d'agrégats ;
- conserver uniquement des compteurs agrégés (utilisateurs, sociétés, salariés
  actifs, bulletins du mois, dernière activité) : aucun nom ni montant de paie
  ne doit remonter dans la Console ;
- conserver `usage_snapshots` et les calculs de facturation.

La collecte doit être tolérante aux pannes d'une instance (ne pas bloquer les
autres cabinets) et planifiée avec un décalage pour éviter que toutes les
instances interrogent la base au même moment.

La suspension automatique pour impayé passe par le nouveau mécanisme de
suspension (§10) ; le cycle de facturation n'a pas besoin de connaître le
schéma de l'application.

---

## 12. Sauvegardes et restauration (désormais portées par la Console)

Le service `sauvegardes` de PayOHADA ainsi que ses scripts et son image ont
vocation à être retirés du dépôt applicatif. La Console reprend :

- la sauvegarde de **chaque base de cabinet** ;
- la sauvegarde des **fichiers de chaque cabinet** (bucket RustFS) ;
- la sauvegarde de la **base de la Console** et des configurations/secrets
  nécessaires ;
- la restauration et les exercices de restauration.

### 12.1 Base de données

Le rôle de sauvegarde de la Console doit pouvoir se connecter au PostgreSQL
mutualisé et exécuter `pg_dump` sur la base du cabinet. Il ne doit pas être
injecté dans l'instance applicative. Le job de sauvegarde doit :

- dumper la base du cabinet par son nom (pas par un conteneur) ;
- vérifier le dump (`pg_restore --list` ou équivalent) ;
- chiffrer avant envoi vers un stockage externe ;
- appliquer la rétention et alerter en cas d'échec ;
- gérer une sauvegarde planifiée avec décalage/jitter entre cabinets.

L'exercice de restauration doit créer une base temporaire **sur le serveur
mutualisé**, avec un nom incluant le cabinet (ou un identifiant unique), puis la
supprimer. Il nécessite un rôle autorisé à créer/supprimer des bases ; ce rôle
reste dans la Console. La restauration d'une base de production doit être une
opération explicite (garde-fou, double confirmation, arrêt de l'instance),
comme aujourd'hui.

En complément des dumps logiques par cabinet, prévoir une sauvegarde de
l'instance PostgreSQL mutualisée (PITR/base backup) pour la reprise après
sinistre : une base unique tombée ne doit pas faire perdre les autres.

### 12.2 Fichiers

Sauvegarder chaque bucket (ou via réplication/versioning RustFS) vers un
stockage externe. Les clés de sauvegarde restent dans la Console. La
restauration des fichiers doit cibler le bucket du cabinet uniquement.

### 12.3 Redis et services

Redis ne contient que sessions, révocations et compteurs de débit : une
sauvegarde n'est pas nécessaire pour les données métier. Prévoir toutefois un
AOF ou une stratégie de disponibilité, et documenter qu'une perte de Redis
provoque une reconnexion des utilisateurs. Les configurations et secrets de la
Console doivent être sauvegardés chiffrés.

### 12.4 Anciens scripts

Les scripts actuellement dans `sauvegardes/` côté PayOHADA (pg_dump, rclone,
chiffrement, exercice de restauration) peuvent servir de base fonctionnelle,
mais **ils ne doivent plus être exécutés ni déployés dans chaque instance**.
Ils sont à porter dans la Console/le hostctl du modèle mutualisé, en remplaçant
les accès par conteneur (`docker exec <préfixe>-db`, `supabase_admin`) par des
connexions PostgreSQL au serveur mutualisé.

---

## 13. Suppression, archivage et sécurité

### 13.1 Archivage et suppression

Ajouter un cycle de vie explicite :

- mettre l'instance en maintenance / retirer le trafic ;
- conserver la base et le bucket selon la durée légale/commerciale ;
- supprimer les rôles, la base, le bucket, les secrets et l'instance Coolify
  après la période de rétention ;
- journaliser l'action dans l'audit de la Console ;
- prévoir l'export des données du cabinet avant suppression si le contrat le
  demande.

### 13.2 Sécurité

- La Console est un composant critique : garder TOTP, rôles `owner/operator/
  viewer`, chiffrement des secrets au repos, journal d'audit ;
- ne jamais journaliser les URL de connexion complètes (mots de passe), les
  clés S3, les `JWT_SECRET`, ni le mot de passe initial du propriétaire ;
- limiter les endpoints internes des instances à la Console (filtrage réseau,
  mTLS, clé de service par cabinet) ;
- ne pas donner au rôle runtime de droits DDL ou `CREATEDB` ;
- ne pas partager les clés S3 ou les rôles PostgreSQL entre cabinets ;
- limiter l'accès réseau aux services mutualisés (PostgreSQL, Redis, RustFS)
  aux instances autorisées et à la Console ;
- prévoir la rotation des secrets (au minimum `JWT_SECRET`,
  `INTERNAL_SERVICE_KEY`, rôles DB, clés S3) et la révocation des sessions si
  nécessaire.

---

## 14. Prérequis et contrat attendus côté PayOHADA Paie

Ces points ne relèvent pas du dépôt Console mais conditionnent la mise en
œuvre. La Console doit les traiter comme un contrat à valider avec l'équipe
applicative.

| Sujet | État actuel côté PayOHADA | Attendu pour la Console |
|---|---|---|
| Authentification | Locale (JWT + refresh Redis), sans Supabase | La Console ne doit plus provisionner GoTrue/PostgREST/Kong ni `/env.json` |
| Base | Une base par instance via `DATABASE_URL` | Rôle runtime DML uniquement ; migrations avec rôle dédié |
| Migrations | **Livré** : `backend/migrer.sh` (utilise `DATABASE_URL_MIGRATION`) ; `MIGRATIONS_AU_DEMARRAGE=non` retire l'étape du démarrage | La Console lance `./migrer.sh` en tâche ponctuelle, puis démarre l'instance avec `MIGRATIONS_AU_DEMARRAGE=non` |
| Sauvegardes | Service `sauvegardes/` encore présent ; accès dédié `SAUVEGARDE_DATABASE_URL` (le rôle DML ne peut pas faire `pg_dump`) | Le retirer de la pile applicative ; la Console le remplace |
| Healthcheck | **Livré** : `GET /api/v1/health`, alias de `/api/v1/sante` | La Console garde `/api/v1/health` |
| Création du propriétaire | **Livré** : `POST /api/v1/internal/proprietaire` et `POST /api/v1/internal/administrateurs`, `X-Service-Key` = `INTERNAL_SERVICE_KEY` ; `409` si ce compte existe déjà, `400` si l'adresse appartient à un autre compte ou si un autre propriétaire existe | Traiter `409` comme un succès, **pas** `400` ; mot de passe initial choisi par la Console, aucun e-mail envoyé par l'application |
| Payload de création | **Confirmé** : `email`, `prenom`, `nom`, `mot_de_passe_initial` (≥ 8 caractères), `cabinet_nom`, `cabinet_telephone`, `cabinet_ville`, `type_cabinet` (un `sous_domaine` envoyé est ignoré) ; administrateurs : `email`, `prenom`, `nom`, `mot_de_passe_initial` | Réponse : `id`, `email`, `proprietaire_id`, `cabinet_nom`, `type_cabinet`, `must_change_password` |
| Endpoints internes | **Livré** sous `/api/v1/internal/*` ; 404 si `INTERNAL_SERVICE_KEY` est vide, 401 si la clé est absente ou fausse | Injecter `INTERNAL_SERVICE_KEY` (unique par cabinet) |
| Isolation multi-cabinets | **Livré** : couche plateforme supprimée (`is_admin`, sous-domaines, `/api/v1/platform`, inscription publique `/auth/signup-cabinet`) ; migration `0006_sans_plateforme` | La Console est la seule administration du SaaS ; ne plus injecter `DOMAINES_PLATEFORME` ni envoyer `sous_domaine` |
| Référentiels (constantes, plan de paie, modes de paiement) | **Livré** : lecture seule dans l'application ; écriture par la Console via `POST`/`PUT`/`DELETE` `/api/v1/internal/constantes[/{id}]`, `/internal/plan-paie[/{id}]`, `/internal/modes-paiement[/{id}]` (+ `GET /internal/modes-paiement` pour la liste complète), clé de service ; journalisé avec l'acteur `console` | Versionner les référentiels côté Console et les pousser par cabinet ; le seeder n'insère que les valeurs absentes et n'écrase jamais une valeur poussée |
| Stockage fichiers | S3 mutualisé (`S3_*`), bucket par cabinet | Ne plus injecter `RUSTFS_*` ; fournir les variables `S3_*` du bucket du cabinet |
| Redis | `REDIS_URL` mutualisé, préfixe par cabinet | La Console fournit l'URL et éventuellement `REDIS_PREFIXE` |
| Initialisation données | Seeds idempotents au démarrage (DML) | Compatible avec un rôle runtime DML ; pas de DDL |
| Usage | **Livré** : `GET /api/v1/internal/usage?mois=&annee=` (utilisateurs actifs par rôle, sociétés, établissements, salariés actifs, bulletins du mois, dernière activité ; aucun nom ni montant) | Remplacer le SQL de `hostctl usage` par cet appel |
| Supervision | **Livré** : `GET /api/v1/internal/metriques` (format Prometheus, `Authorization: Bearer <INTERNAL_SERVICE_KEY>`), tableau de bord et alertes dans `observabilite/`, erreurs Bugsink étiquetées `instance` / `composant` / `release` | Ajouter chaque cabinet comme cible Prometheus (étiquette `cabinet`) à sa création, la retirer à sa suppression ; voir `docs/exploitation/observabilite.md` |
| Suspension | Champ `utilisateurs.cabinet_suspendu` encore présent | Ne plus l'utiliser ; la Console gère la suspension à l'entrée/aux services |

**Décisions à prendre avec l'équipe applicative avant développement :**

1. **Santé** : `/api/v1/health` (alias à ajouter) ou `/api/v1/sante` (Console à
   adapter).
2. **Endpoints internes** : les conserver sous `/api/v1/internal/*` avec
   `X-Service-Key` (contrat le plus proche de l'existant) ou passer par un canal
   séparé/mTLS.
3. **Initialisation** : la Console laisse l'application semer les référentiels au
   démarrage (simple) ou lance l'initialisation dans le job de migration.
4. **Usage** : rôle PostgreSQL lecture seule dédié, ou endpoint interne
   `GET /api/v1/internal/usage` (plus stable vis-à-vis du schéma).
5. **Suspension** : maintenance Caddy/Console + arrêt du worker, ou arrêt des
   services applicatifs.
6. **Bucket** : un bucket par cabinet avec clés dédiées (recommandé) ou bucket
   partagé avec préfixe et règles IAM ; ne pas se contenter du préfixe
   applicatif `cabinets/<id>` comme frontière de sécurité.
7. **Migration des cabinets existants** : voir §16.

---

## 15. Tests et critères d'acceptation

### 15.1 Tests Console à ajouter

- **Provisionnement** : création d'une base, des rôles, du bucket et des clés ;
  une reprise de job ne crée pas de doublon ; les secrets sont chiffrés.
- **Privilèges** : le rôle runtime peut faire `SELECT/INSERT/UPDATE/DELETE`
  sur les tables de sa base, mais échoue sur `CREATE TABLE`, `DROP TABLE`,
  `CREATE DATABASE`, et ne peut pas se connecter aux autres bases.
- **Migrations** : le job `create` exécute la migration avant de démarrer
  l'API ; un échec de migration laisse l'instance non active ; le job `update`
  migre avant de basculer les images.
- **Healthcheck** : l'instance n'est déclarée saine qu'après le healthcheck
  applicatif ; le contrat `/api/v1/health` ou `/api/v1/sante` est couvert.
- **Comptes** : création du propriétaire et des administrateurs via endpoints
  internes ; `409` traité comme succès ; mot de passe initial affiché une fois.
- **Suspension/réactivation** : aucune écriture SQL dans `cabinet_suspendu` ;
  le worker est bien arrêté ; la reprise rétablit le service.
- **Usage** : les compteurs sont corrects sur un cabinet avec des données ; pas
  de fuite de noms ou de montants ; `is_admin` n'est plus requis.
- **Sauvegardes** : dump d'une base du serveur mutualisé, chiffrement,
  rétention, restauration dans une base temporaire avec un nom unique par
  cabinet, restauration des fichiers du bucket.
- **Suppression** : suppression de la base, des rôles, du bucket, des secrets
  et du service ; audit.
- **Non-régression** : facturation, plans, abonnements, rôles Console, TOTP et
  audit fonctionnent comme avant.

### 15.2 Test de bout en bout

Créer un cabinet réel sur une instance de recette avec les images de la
refonte :

1. créer le cabinet depuis la Console ;
2. vérifier les rôles et les droits dans PostgreSQL ;
3. vérifier que l'API démarre, que l'initialisation s'exécute et que le
   propriétaire peut se connecter avec le mot de passe initial ;
4. créer un dossier, un salarié, un contrat, calculer un bulletin, déposer un
   fichier, vérifier l'isolation d'un second cabinet ;
5. sauvegarder, restaurer dans une base temporaire, vérifier les données ;
6. suspendre, vérifier l'indisponibilité, réactiver ;
7. mettre à jour avec une nouvelle release et une migration, vérifier la
   version ;
8. archiver/supprimer et vérifier le nettoyage.

### 15.3 CI

- Supprimer les tests/artefacts liés à Supabase-lite.
- Ajouter les tests des nouveaux jobs, des privilèges, des sauvegardes et de la
  migration.
- Valider le compose généré avec `docker compose config` (sans service local
  PostgreSQL/Redis/RustFS).
- Tester avec l'image de la refonte et non avec l'ancienne application.

---

## 16. Migration des cabinets existants

Si des cabinets existent déjà sur l'ancienne pile Supabase allégée :

1. **Préparer** les services mutualisés (PostgreSQL, Redis, RustFS) et la
   nouvelle version de la Console.
2. **Créer** pour chaque cabinet la nouvelle base, les rôles et le bucket.
3. **Migrer les données** :
   - dump de la base Supabase de l'ancien cabinet (schéma applicatif) ;
   - restauration dans la base du cabinet sur le PostgreSQL mutualisé ;
   - copie des fichiers vers le bucket du cabinet ;
   - vérification des compteurs et des fichiers ;
   - les comptes : l'authentification passe de GoTrue à l'authentification locale
     de la refonte ; prévoir une réinitialisation des mots de passe ou une
     procédure de reprise (les comptes sans mot de passe local ne peuvent plus
     se connecter).
4. **Basculer** l'instance vers les images de la refonte, migrer, démarrer,
   vérifier ; mettre à jour le DNS si nécessaire.
5. **Vérifier** sauvegarde/restauration et facturation.
6. **Décommissionner** Supabase par cabinet et les volumes associés après la
   période de rétention.

Prévoir une procédure de retour arrière par cabinet (ancienne instance conservée
jusqu'à validation). Les secrets et les UUID de services Coolify peuvent être
réutilisés ou remplacés ; les identifiants de facturation et l'historique
`usage_snapshots` doivent être conservés.

---

## 17. Fichiers du dépôt Console concernés

Indicatif, pour faciliter le découpage :

- `internal/jobs/compose.go` : génération du compose et du Caddyfile ;
- `internal/jobs/supabase-lite.yml` : à supprimer ;
- `internal/jobs/steps.go` : étapes de création, secrets, variables, santé,
  propriétaire/administrateurs, suspension ;
- `cmd/hostctl/main.go` : suppression des accès par conteneur, sauvegardes,
  usage, suspension, release images ;
- `internal/config/config.go` : paramètres des services mutualisés et des
  sauvegardes ;
- `internal/store/migrations/` : types de jobs, champs d'instance, secrets ;
- `internal/store/cabinets.go`, `internal/web/cabinets.go` et vues associées :
  nouveaux états/étapes, affichage des versions, actions de maintenance ;
- `internal/billing/` : branchement du cycle de suspension sur le nouveau
  mécanisme ;
- `.10x/adrs/006-supabase-allege-par-cabinet.md` : à remplacer par un ADR
  « services mutualisés » ;
- `payohada-lot0/` : lot obsolete (ancienne application Supabase) ;
- tests `internal/web`, `internal/jobs`, `internal/coolify`, `cmd/hostctl`.

---

## 18. Ordre de mise en œuvre suggéré

1. **Valider le contrat** avec l'équipe PayOHADA (§14) : santé, endpoints
   internes, `migrer.sh`, suspension, usage, rôles.
2. **Préparer l'infrastructure mutualisée** : PostgreSQL, Redis, RustFS et
   leurs accès/réseaux ; sauvegardes de la Console.
3. **Modifier le modèle de données Console** : types de jobs, champs
   d'instance, secrets.
4. **Réécrire le provisioning** : base, rôles, bucket, compose sans Supabase,
   images backend/Caddy/moteur, migration initiale, healthcheck, propriétaire.
5. **Implémenter les sauvegardes/restaurations** et l'usage sur le modèle
   mutualisé.
6. **Implémenter le job de mise à jour** et la suspension sans SQL applicatif.
7. **Tester sur un cabinet de recette** de bout en bout.
8. **Migrer les cabinets existants** un par un.
9. **Retirer les anciens chemins** (Supabase-lite, hostctl par conteneur,
   lot 0) et mettre à jour les ADR, le runbook et les tests.

---

## 19. Hors périmètre de ce document

- La refonte du frontend et les correctifs de calcul de paie relèvent du dépôt
  PayOHADA.
- Les scripts de sauvegarde actuels peuvent être réutilisés comme base
  fonctionnelle dans la Console, mais ils ne doivent plus être déployés dans les
  instances.
