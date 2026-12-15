// @ts-check
import withNuxt from './.nuxt/eslint.config.mjs'

export default withNuxt(
  // Types générés depuis l'OpenAPI de l'API (bun run types:api).
  { ignores: ['app/types/api.d.ts'] }
)
