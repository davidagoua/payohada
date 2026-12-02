# Migration depuis la pile Supabase

L'application n'utilise plus Supabase : la base devient un PostgreSQL 17
standard, l'authentification est entièrement gérée par l'API, et Redis porte
les sessions. Cette page décrit la bascule d'une installation existante.

## Ce qui change

| Avant | Après |
|---|---|
| `supabase/postgres` + studio, kong, gotrue, postgrest, realtime, storage, supavisor… | `postgres:17-alpine` |
| Connexion de repli via Supabase Auth (gotrue) | Connexion par l'API uniquement (`/auth/login`) |
| Jeton de 24 h en `localStorage` | Jeton d'accès de 15 min en mémoire + cookie httpOnly de rafraîchissement |
| `SUPABASE_JWT_SECRET`, `SUPABASE_URL`, `SUPABASE_ANON_KEY`, `NUXT_PUBLIC_SUPABASE_*` | `JWT_SECRET` (l'ancien nom reste lu le temps de la bascule), `REDIS_URL` |
| Limiteurs anti brute-force en mémoire | Limiteurs partagés dans Redis |
| Calcul de paie dans FastAPI | Sidecar Go `moteur-paie` (gRPC) |

## Étapes

1. **Sauvegarder** l'ancienne base (schéma applicatif `public` uniquement) :

   ```bash
   docker exec supabase-db pg_dump -U postgres -d postgres \
     --schema=public --no-owner --no-privileges --format=custom \
     -f /tmp/payohada.dump
   docker cp supabase-db:/tmp/payohada.dump ./payohada.dump
   ```

2. **Arrêter** l'ancienne pile (`docker compose -f coolify-compose.yaml down`,
   sans `-v` : on garde l'ancien volume tant que la bascule n'est pas validée).

3. **Renseigner** les nouvelles variables (`.env` de Coolify) : `POSTGRES_PASSWORD`,
   `REDIS_PASSWORD`, `JWT_SECRET` (`openssl rand -hex 32`). Retirer les
   variables `SUPABASE_*` et `NUXT_PUBLIC_SUPABASE_*` de `backend/.env`.

4. **Démarrer Postgres seul**, en **désactivant le schéma initial** : la
   restauration apporte déjà les tables. Le plus simple est de restaurer dans
   un volume neuf avant le premier démarrage complet :

   ```bash
   docker compose -f coolify-compose.yaml --profile production up -d postgres
   # Le volume neuf a reçu schema.sql : on repart d'un schéma vide avant restauration.
   docker compose -f coolify-compose.yaml exec postgres \
     psql -U payohada -d payohada -c 'DROP SCHEMA public CASCADE; CREATE SCHEMA public;'
   docker compose -f coolify-compose.yaml cp payohada.dump postgres:/tmp/payohada.dump
   docker compose -f coolify-compose.yaml exec postgres \
     pg_restore -U payohada -d payohada --no-owner --no-privileges /tmp/payohada.dump
   ```

5. **Démarrer le reste** : `docker compose -f coolify-compose.yaml --profile production up -d --build`.
   L'API applique les migrations incrémentales au démarrage (`apply_migrations.py`).

6. **Vérifier** : connexion d'un compte cabinet, calcul d'un bulletin, téléchargement
   d'un PDF. `docker compose logs moteur-paie` doit montrer les appels.

## Comptes à surveiller

- **Comptes sans mot de passe local** : un compte créé uniquement dans Supabase
  Auth (colonne `hashed_password` vide) ne peut plus se connecter. Le journal de
  l'API le signale à chaque tentative. L'utilisateur passe par « Mot de passe
  oublié », ou l'exploitant lance
  `python set_password.py --email … --password '…'`.
- **Sessions** : tous les utilisateurs doivent se reconnecter une fois (les
  anciens jetons n'ont pas le type `access`).
- La colonne `utilisateurs.supabase_uid` est conservée telle quelle : elle sert
  d'identifiant stable du compte (`sub` du jeton). Son renommage est un chantier
  séparé.
