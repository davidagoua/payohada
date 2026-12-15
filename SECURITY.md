# Sécurité — PayOHADA Paie

## 1. Procédure d'urgence : rotation des secrets

> **À faire en priorité.** Les secrets de production (mot de passe PostgreSQL,
> clés Supabase et surtout `SUPABASE_JWT_SECRET`) ont été committés dans
> l'historique Git, qui est publié sur GitHub. **Toute personne ayant accès au
> dépôt peut forger un jeton d'authentification valide.**

L'ordre des étapes est important : révoquer d'abord, purger ensuite.

> **Avant de déployer le correctif** : appliquer la migration de schéma sur la
> base Supabase (section `MIGRATION INCREMENTALE` de l'ancien `backend/schema.sql`,
> aujourd'hui `backend/alembic/versions/sql/0001_reference.sql`, appliquée par `alembic upgrade head`), puis
> reprendre les comptes sans mot de passe (§1.2.1). Voir
> [`DOCUMENTATION.md`](DOCUMENTATION.md#-migrations-de-base-de-données).

### 1.1 Révoquer et régénérer

| Secret | Action |
|---|---|
| `SUPABASE_JWT_SECRET` | Régénérer le secret JWT Supabase (dashboard → Settings → API → JWT Secret). **Tous les jetons en circulation sont invalidés** : les utilisateurs devront se reconnecter. |
| Mot de passe PostgreSQL | `ALTER USER <user> WITH PASSWORD '<nouveau>';` puis mettre à jour `DATABASE_URL`. |
| `SUPABASE_ANON_KEY` / `SERVICE_ROLE_KEY` | Régénérer les clés API Supabase. |
| `SMTP_PASSWORD` | Régénérer le mot de passe du compte d'envoi. |
| `BUGSINK_DSN` / ancien `NUXT_PUBLIC_N8N_CHAT_WEBHOOK` | Recréer le projet / changer l'URL du webhook (il était public et sans authentification). Le webhook est désormais appelé par l'API seule (`ASSISTANT_WEBHOOK_URL`) : lui donner une nouvelle URL et un `ASSISTANT_WEBHOOK_SECRET`. |

Générer un secret solide :

```bash
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

### 1.2 Vérifier les accès non autorisés

```sql
-- Comptes créés hors procédure (l'auto-provisioning est désormais supprimé,
-- mais les comptes créés avant la correction subsistent)
SELECT id, email, role, is_admin, is_active, created_at
FROM utilisateurs
ORDER BY created_at DESC;

-- Comptes sans mot de passe (ancienne backdoor « Payohada@123 »)
SELECT id, email, role FROM utilisateurs WHERE hashed_password IS NULL;

-- Les comptes de démonstration éventuels
SELECT id, email, role FROM utilisateurs WHERE email LIKE '%liugong%';
```

Désactiver ou supprimer tout compte non reconnu :

```sql
UPDATE utilisateurs SET is_active = false WHERE email = '<suspect>';
```

### 1.2.1 Reprendre la main sur un compte sans mot de passe

L'ancienne backdoor acceptait `Payohada@123` dès que `hashed_password` était
`NULL`. Ce n'est plus le cas : **ces comptes sont désormais inaccessibles et
doivent être repris explicitement.** Le cas est réel — la base actuelle contient
notamment un compte `cabinet` **administrateur** sans mot de passe, qui était
donc entièrement compromis.

**Symptôme** : `POST /api/v1/auth/login` répond `401` alors que le mot de passe
semble correct — c'était l'ancien mot de passe par défaut. La cause exacte est
désormais écrite dans les logs du serveur, par exemple :

```
WARNING app.routers.auth: Connexion refusée : le compte x@y.ci n'a aucun mot de
passe défini (ancien compte créé avec la backdoor « Payohada@123 »).
Définissez-en un : python set_password.py --email x@y.ci --password '<secret>'
```

**Diagnostic** (lecture seule, aucune modification) :

```bash
cd backend
python set_password.py --lister
```

**Reprise** — définir un mot de passe sans changer le rôle ni recréer le compte
(donc sans perdre l'historique rattaché) :

```bash
# Compte client ou salarié (8 caractères minimum)
python set_password.py --email <email> --password '<secret-solide>'

# Compte administrateur : 12 caractères minimum exigés
python set_password.py --email <email> --password '<secret-solide>' --promouvoir
```

`create_admin.py` reste disponible pour créer un administrateur **supplémentaire**
(et non pour reprendre un compte existant).

### 1.3 Purger l'historique Git

Le script `scripts/purge_git_secrets.sh` prépare la purge avec `git-filter-repo`.
Il est volontairement **non exécuté automatiquement** : réécrire l'historique
casse tous les clones existants et nécessite un `git push --force`.

```bash
./scripts/purge_git_secrets.sh            # simulation (dry-run)
./scripts/purge_git_secrets.sh --apply    # réécriture réelle + instructions de push
```

Après la purge : demander à tous les contributeurs de re-cloner le dépôt, puis
activer la protection de branche et l'analyse `gitleaks` (déjà câblée dans
`.github/workflows/ci.yml`).

## 2. Modèle d'authentification et d'autorisation

- **Jetons** : jeton d'accès JWT HS256 signé avec `JWT_SECRET`, durée 15 min, révocable (`jti`) ; jeton de rafraîchissement opaque à usage unique, en cookie `httpOnly` `Secure` `SameSite=Strict`, stocké (empreinte SHA-256) dans Redis. Un jeton rejoué révoque toute la session ; un changement de mot de passe ferme toutes les sessions.
- **Aucune création implicite de compte** : un `sub` inconnu est rejeté
  (`app/services/security.py`). C'était auparavant une voie d'escalade.
- **Mots de passe** : PBKDF2-SHA256, 100 000 itérations, comparaison en temps
  constant. Minimum 8 caractères, mix lettres/chiffres.
- **Aucun mot de passe partagé** : les comptes créés par le cabinet reçoivent un
  mot de passe aléatoire, retourné **une seule fois** dans
  `mot_de_passe_initial`, avec obligation de le changer
  (`must_change_password`).
- **Anti brute-force** : 10 tentatives / 5 minutes par IP et par compte
  (`app/services/rate_limit.py`).
- **Mot de passe oublié** : jeton aléatoire de 256 bits transmis par email,
  stocké **uniquement sous forme de condensat SHA-256**, à usage unique et valable
  30 minutes (`PASSWORD_RESET_EXPIRE_MINUTES`). La réponse est identique que
  l'adresse existe ou non (pas d'énumération), un échec d'envoi n'est pas révélé
  au client, une nouvelle demande invalide le lien précédent, et tout changement
  de mot de passe invalide les jetons en attente. Quotas dédiés : 5 demandes /
  15 min par compte, 20 / 15 min par IP, 20 / 15 min sur la consommation du jeton.

### Matrice des rôles

| Action | cabinet | client | salarié | admin plateforme |
|---|:--:|:--:|:--:|:--:|
| Voir les bulletins de son périmètre | ✅ | ✅ (son dossier) | ✅ (les siens) | ❌ |
| Saisir une variable (prime, absence, heures sup) | ✅ | ✅ (son dossier, tant que la période n'est pas transmise) | ❌ | ❌ |
| Calculer / recalculer un bulletin | ✅ | ❌ | ❌ | ❌ |
| Calculer la paie en lot | ✅ (son dossier) | ❌ | ❌ | ❌ |
| Valider / invalider / supprimer un bulletin | ✅ | ❌ | ❌ | ❌ |
| Créer un dossier, un compte client | ✅ | ❌ | ❌ | ❌ |
| Consulter les constantes / le plan de paie | ✅ (lecture) | ❌ | ❌ | ✅ |
| Modifier les constantes / le plan de paie | ❌ | ❌ | ❌ | ✅ |
| Voir les membres du cabinet | ✅ (son cabinet) | ❌ | ❌ | ❌ |
| Inviter / changer le rôle d'un membre du cabinet | ✅ (son cabinet) | ❌ | ❌ | ❌ |
| Voir les réclamations de ses dossiers | ✅ | ✅ (son dossier) | ✅ (les siennes) | ❌ |
| Traiter une réclamation | ✅ (ses dossiers) | ❌ | ❌ | ❌ |
| Téléverser une pièce jointe | ✅ | ✅ (son dossier) | ✅ (la sienne) | ❌ |
| Créer, suspendre, réactiver un cabinet | ❌ | ❌ | ❌ | ✅ |
| Tableau de bord SaaS (effectifs agrégés par cabinet) | ❌ | ❌ | ❌ | ✅ |

L'**administrateur plateforme** (`is_admin`) gère le SaaS et n'a accès à aucune
donnée de paie des cabinets (sociétés, salariés, contrats, bulletins,
demandes, réclamations), même si son compte porte le rôle `cabinet`. Le
tableau de bord `/api/v1/platform/tableau-de-bord` ne lui renvoie que des
effectifs (sociétés, salariés, bulletins), sans nom ni montant.

Ces règles sont appliquées **côté API**. Le middleware Nuxt
(`frontend/app/middleware/auth.global.ts`) n'est qu'un confort d'interface.

Le **propriétaire du cabinet** (rôle `cabinet`, `cabinet_owner_id = NULL`) et ses
co-administrateurs (`cabinet_owner_id` renseigné) administrent les membres de
leur cabinet via `/api/v1/admin/utilisateurs`. Un `cabinet` rattaché accède aux
sociétés du propriétaire ; un `gestionnaire_paie` reste limité aux sociétés qui
lui sont affectées. Le propriétaire ne peut être ni rétrogradé ni désactivé.

### Règle d'intégrité : bulletins validés

Un bulletin au statut `valide` ne peut plus être recalculé. Pour corriger une
période clôturée, il faut d'abord l'**invalider** : cette opération restaure les
remboursements de prêts appliqués lors de la validation, ce qui rend le cycle
`invalider → recalculer → valider` idempotent.

## 3. Durcissement en place

| Sujet | Mesure |
|---|---|
| CORS | Origines explicites via `CORS_ORIGINS` (plus de `*` avec credentials). |
| Pièces jointes | Extensions en liste blanche, taille maximale (10 Mo), nom généré côté serveur, téléchargement via `GET /api/v1/salaries/documents/{fichier}` avec contrôle de portée. Le montage statique public `/uploads` a été supprimé. Les fichiers sont dans le stockage S3 mutualisé géré par la Console (RustFS, bucket privé, clés détenues par l'API seule), rangés par cabinet. |
| Erreurs | Message générique côté client, trace complète côté serveur. |
| Journalisation | La chaîne `DATABASE_URL` n'est plus imprimée (identifiants masqués). |
| En-têtes HTTP | CSP de `nuxt-security` construite à partir des seules variables configurées. |
| Dépendances externes | Aucun DSN ni webhook codé en dur : la fonctionnalité est désactivée si la variable est absente. |

## 4. Points de vigilance restants

1. ~~**Jeton en `localStorage`**~~ : résolu. Le jeton d'accès vit en mémoire
   (`frontend/app/composables/useAuth.ts`) et le jeton de rafraîchissement dans
   un cookie `httpOnly`. Une XSS peut encore agir pendant la session, mais ne
   peut plus exfiltrer de jeton durable.
2. **`ssr: false`** : la SPA ne rend rien côté serveur ; tout le contrôle d'accès
   d'interface est client. L'API reste la seule autorité.
3. ~~**Limiteur de débit en mémoire**~~ : résolu. Les compteurs sont dans Redis
   (`REDIS_URL`) et partagés entre instances. Si Redis tombe, ils laissent passer
   les requêtes (journalisé).
4. **Artefacts versionnés** : `paie.db`, `backend/test.db` et `backend/dist/`
   sont encore suivis par Git alors qu'ils sont désormais ignorés. Les retirer
   de l'index quand c'est possible :
   ```bash
   git rm -r --cached paie.db backend/test.db backend/dist
   ```
5. **Montants en `Float`** : à migrer vers `Numeric(14, 2)` pour éviter les
   dérives d'arrondi sur les cumuls annuels.
