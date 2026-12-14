# Migration depuis la pile Supabase

L'application n'utilise plus Supabase : la base devient un PostgreSQL 17
mutualisé géré par la Console (une base par cabinet), l'authentification est
entièrement gérée par l'API, et le Redis mutualisé porte les sessions. Cette
page décrit la bascule d'une installation existante.

## Ce qui change

| Avant | Après |
|---|---|
| `supabase/postgres` + studio, kong, gotrue, postgrest, realtime, storage, supavisor… | PostgreSQL 17 mutualisé (Console), une base par cabinet |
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

3. **Renseigner** les nouvelles variables de l'instance : `DATABASE_URL` (URL
   libpq de la base du cabinet sur le PostgreSQL mutualisé), `REDIS_URL`
   (`REDIS_PREFIXE` est dérivé du nom de la base s'il est vide), `JWT_SECRET`
   (`openssl rand -hex 32`) et les variables `S3_*`. Retirer les variables
   `SUPABASE_*` et `NUXT_PUBLIC_SUPABASE_*` de `backend/.env`. La base du
   cabinet doit exister sur le PostgreSQL mutualisé (créée par la Console).

4. **Restaurer la sauvegarde** dans la base du cabinet, avant le premier
   démarrage de l'API, avec un client `pg_restore` (par exemple depuis le
   conteneur `sauvegardes`, en y copiant `payohada.dump`) :

   ```bash
   pg_restore --no-owner --no-privileges --dbname="$DATABASE_URL" payohada.dump
   ```

5. **Démarrer l'instance** : `docker compose -f coolify-compose.yaml --profile production up -d --build`.
   L'API applique les migrations au démarrage (`alembic upgrade head`) : la base
   restaurée, sans table `alembic_version`, est reconnue et mise à niveau.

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
