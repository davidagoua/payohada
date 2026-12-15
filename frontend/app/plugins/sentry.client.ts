import { defineNuxtPlugin } from '#app'
import * as Sentry from '@sentry/vue'

export default defineNuxtPlugin((nuxtApp) => {
  const config = useRuntimeConfig()
  const dsn = config.public.bugsinkDsn

  if (dsn) {
    Sentry.init({
      app: nuxtApp.vueApp,
      dsn,
      environment: config.public.bugsinkEnvironment || 'production',
      release: (config.public.versionDeployee as string) || undefined,
      integrations: [],
      // Bugsink ne collecte que les erreurs : il limite les transactions de
      // performance (en-tête x-sentry-rate-limits) et celles-ci consomment le
      // quota au détriment des erreurs. Désactivées.
      tracesSampleRate: 0,
      sendDefaultPii: false,
      // Les messages de console peuvent contenir des données de paie (réponses
      // d'API journalisées) : jamais joints aux événements.
      beforeBreadcrumb: miette => (miette.category === 'console' ? null : miette),
      beforeSend: (evenement) => {
        if (evenement.request) {
          delete evenement.request.cookies
          delete evenement.request.data
          delete evenement.request.query_string
          if (evenement.request.url) evenement.request.url = evenement.request.url.split('?')[0]
        }
        delete evenement.user
        return evenement
      }
    })
    // Instance (cabinet) : un même Bugsink reçoit les erreurs de tous les cabinets.
    Sentry.setTag('instance', window.location.host)
    Sentry.setTag('composant', 'navigateur')
  }

  return {
    provide: {
      sentry: Sentry
    }
  }
})
