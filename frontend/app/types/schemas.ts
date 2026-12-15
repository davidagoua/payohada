/**
 * Types de l'API, générés depuis son schéma OpenAPI (`openapi.json`).
 *
 * Ne pas modifier `api.d.ts` à la main. Après un changement de l'API :
 *
 *     python backend/exporter_openapi.py   # met à jour frontend/openapi.json
 *     bun run types:api                    # régénère app/types/api.d.ts
 *
 * La CI échoue si l'un des deux fichiers n'est pas à jour.
 */
import type { components, paths } from './api'

/** Schéma nommé de l'API, ex. `Schema<'TacheOut'>`. */
export type Schema<Nom extends keyof components['schemas']> = components['schemas'][Nom]

export type { components, paths }
