# Architecture

```
                ┌──────────────────────────── réseau interne ─────────────────────────────┐
navigateur ──► Caddy :80 ──/api/*──► API FastAPI :8000 ──gRPC──► moteur-paie (Go) :50051
   │            (frontend Nuxt      │      │                       pur, sans état
   │             statique)          │      ├──SQL──► PostgreSQL 17
   │                                │      └──────► Redis 7 (sessions, limiteurs)
   └── cookie httpOnly payohada_refresh (Path=/api/v1/auth)
```

| Service | Rôle | Image |
|---|---|---|
| `caddy` | Sert le frontend Nuxt (SPA statique) et proxifie `/api/*` vers l'API | `frontend/Dockerfile` |
| `backend` | API FastAPI : authentification, règles d'accès, lecture/écriture de la base, éditions, déclarations | `backend/Dockerfile` |
| `moteur-paie` | Calcul de paie en Go, appelé en gRPC. Ne lit ni n'écrit la base | `moteur-paie/Dockerfile` |
| `postgres` | Base de données (schéma : `backend/schema.sql`) | `postgres:17-alpine` |
| `redis` | Jetons de rafraîchissement, révocations, compteurs anti brute-force | `redis:7-alpine` |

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
appel, puis enregistre les bulletins un par un. Sur 1 000 bulletins, le lot
passe de 6,9 ms (un cœur) à 3,2 ms (8 cœurs).

Les modules Python historiques (`app/services/payroll.py`,
`simulation_paie.py`, `avantages_nature.py`, `indemnites_rupture.py`,
`conges_gratification.py`) gardent leur interface : ils traduisent vers le
moteur. Restent en Python les utilitaires de dates servant à préparer les
saisies (`anciennete_en_mois`, `jours_service_annuels`…) et les agrégations de
reporting (cumuls, déclarations CNPS, DISA/DASC), qui lisent des bulletins déjà
calculés.

**Exactitude.** Les résultats sont identiques au centime à ceux de l'ancien
moteur Python : `round()` reproduit (égalité vers le pair), produits convertis
en `float64` pour empêcher la fusion FMA sur arm64, sommes naïves comme
`sum()` en Python 3.11. La parité a été vérifiée sur 1 000 scénarios aléatoires
par famille de calcul lors de la migration.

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

## Développement local

```bash
# Moteur de paie
cd moteur-paie && go run ./cmd/moteur-paie            # écoute sur :50051

# API (SQLite, sessions en mémoire)
cd backend && JWT_SECRET=dev-$(openssl rand -hex 16) .venv/bin/uvicorn app.main:app --reload

# Frontend
cd frontend && bun dev
```

Les tests backend compilent et démarrent eux-mêmes le moteur :

```bash
cd backend && .venv/bin/python -m unittest discover -s tests -t .
# Contre un vrai Redis :
REDIS_URL_TESTS=redis://localhost:6379/15 .venv/bin/python -m unittest discover -s tests -t .
cd moteur-paie && go test ./...
```

Pile complète : `docker compose up -d --build` (voir `docker-compose.yml`).
