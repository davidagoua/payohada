/* eslint-disable @typescript-eslint/no-explicit-any */
import { destinationParDefaut } from '~/utils/authNavigation'

/**
 * Session de l'utilisateur, servie par l'API PayOHADA.
 *
 * - Le **jeton d'accès** (JWT, quelques minutes) vit uniquement en mémoire :
 *   il n'est jamais écrit dans `localStorage`, hors de portée d'un script
 *   injecté qui voudrait l'exfiltrer après coup.
 * - Le **jeton de rafraîchissement** est un cookie httpOnly posé par l'API sur
 *   `/api/v1/auth` : le code du navigateur ne le voit jamais. Au chargement de
 *   l'application, puis avant chaque expiration, `/auth/refresh` le consomme
 *   et en renvoie un nouveau avec un jeton d'accès neuf.
 * - Les renouvellements concurrents partagent une seule requête : deux appels
 *   simultanés consommeraient sinon deux fois le même jeton, ce que l'API
 *   traite comme un vol (toute la session serait révoquée).
 */

/** Promesse d'initialisation unique : `init()` ne s'exécute qu'une seule fois. */
let initialisation: Promise<void> | null = null
/** Renouvellement en cours, partagé par tous les appelants. */
let renouvellement: Promise<boolean> | null = null
/** Minuteur du renouvellement anticipé. */
let minuteur: ReturnType<typeof setTimeout> | null = null

/** Marge avant expiration à laquelle le jeton est renouvelé. */
const MARGE_RENOUVELLEMENT_MS = 60_000

/** Anciennes clés de session (Supabase / jeton en localStorage) à purger. */
const CLES_OBSOLETES = ['sb-token-cache', 'sb-user-cache']

/** Date d'expiration (ms) lue dans le jeton, sans en vérifier la signature. */
const expirationDuJeton = (jeton: string): number | null => {
  try {
    const charge = JSON.parse(atob(jeton.split('.')[1]!.replace(/-/g, '+').replace(/_/g, '/')))
    return typeof charge.exp === 'number' ? charge.exp * 1000 : null
  } catch {
    return null
  }
}

/** Profil applicatif à partir de la réponse de l'API. */
const profilDepuisApi = (u: any) => ({
  id: u.id,
  email: u.email,
  user_metadata: { first_name: u.prenom, last_name: u.nom },
  role: u.role || (u.salarie_id ? 'salarie' : 'cabinet'),
  dossier_id: u.dossier_id ?? null,
  nom_dossier: u.nom_dossier ?? null,
  salarie_id: u.salarie_id ?? null,
  is_admin: !!u.is_admin,
  is_active: u.is_active ?? true,
  cabinet_nom: u.cabinet_nom,
  cabinet_telephone: u.cabinet_telephone,
  cabinet_ville: u.cabinet_ville,
  type_cabinet: u.type_cabinet,
  accueil_dossier_id: u.accueil_dossier_id,
  accueil_etablissement_id: u.accueil_etablissement_id,
  is_default_password: !!u.is_default_password
})

export const useAuth = () => {
  const config = useRuntimeConfig()

  const user = useState<any>('auth-user', () => null)
  const token = useState<string | null>('auth-token', () => null)
  const loading = useState<boolean>('auth-loading', () => false)
  const initialized = useState<boolean>('auth-initialized', () => false)

  const api = (chemin: string) => `${resoudreApiBase(config.public.apiBase)}${chemin}`

  /** Requête vers les routes d'authentification : le cookie doit voyager. */
  const appelAuth = <T = any>(chemin: string, options: any = {}) =>
    $fetch<T>(api(chemin), { credentials: 'include', ...options })

  const effacerSession = () => {
    user.value = null
    token.value = null
    if (minuteur) {
      clearTimeout(minuteur)
      minuteur = null
    }
  }

  /** Programme le renouvellement un peu avant l'expiration du jeton d'accès. */
  const programmerRenouvellement = (jeton: string) => {
    if (typeof window === 'undefined') return
    if (minuteur) clearTimeout(minuteur)
    const expiration = expirationDuJeton(jeton)
    if (!expiration) return
    const delai = Math.max(5_000, expiration - Date.now() - MARGE_RENOUVELLEMENT_MS)
    minuteur = setTimeout(() => {
      rafraichir()
    }, delai)
  }

  /** Applique une réponse de session de l'API (connexion, renouvellement…). */
  const appliquerSession = (reponse: any) => {
    token.value = reponse.access_token
    if (reponse.user) {
      user.value = profilDepuisApi(reponse.user)
    }
    programmerRenouvellement(reponse.access_token)
  }

  /**
   * Renouvelle la session à partir du cookie. Retourne `false` si la session
   * est terminée (cookie absent, expiré ou révoqué).
   */
  const rafraichir = (): Promise<boolean> => {
    if (!renouvellement) {
      renouvellement = appelAuth('/auth/refresh', { method: 'POST' })
        .then((reponse: any) => {
          appliquerSession(reponse)
          return true
        })
        .catch(() => {
          effacerSession()
          return false
        })
        .finally(() => {
          renouvellement = null
        })
    }
    return renouvellement
  }

  /** Jeton d'accès valable, renouvelé au besoin (téléchargements directs). */
  const jetonValide = async (): Promise<string | null> => {
    const expiration = token.value ? expirationDuJeton(token.value) : null
    if (!token.value || (expiration && expiration - Date.now() < 10_000)) {
      await rafraichir()
    }
    return token.value
  }

  const executerInit = async () => {
    if (typeof window === 'undefined') {
      initialized.value = true
      return
    }
    for (const cle of CLES_OBSOLETES) localStorage.removeItem(cle)

    // Au retour sur un onglet resté en arrière-plan (ou après une mise en
    // veille), le minuteur a pu être retardé : on vérifie le jeton.
    document.addEventListener('visibilitychange', () => {
      if (document.visibilityState === 'visible' && user.value) jetonValide()
    })

    loading.value = true
    try {
      await rafraichir()
    } finally {
      loading.value = false
      initialized.value = true
    }
  }

  /** Initialise la session. Idempotent : les appels concurrents partagent la même promesse. */
  const init = async () => {
    if (!initialisation) {
      initialisation = executerInit().catch((e) => {
        console.error('Échec de l\'initialisation de la session:', e)
        initialized.value = true
      })
    }
    return initialisation
  }

  /** Initialise la session si nécessaire (utilisé par le middleware de route). */
  const ensureInitialized = async () => {
    if (initialized.value) return
    await init()
  }

  const login = async (email: string, password: string) => {
    loading.value = true
    try {
      appliquerSession(await appelAuth('/auth/login', { method: 'POST', body: { email, password } }))
      return { error: null }
    } catch (e: any) {
      if (e.status === 401) return { error: 'Adresse email ou mot de passe incorrect.' }
      return { error: e.data?.detail || e.message || 'Erreur de connexion' }
    } finally {
      loading.value = false
    }
  }

  const signupCabinet = async (formData: {
    prenom: string
    nom: string
    email: string
    password: string
    cabinet_nom: string
    cabinet_telephone?: string
    cabinet_ville?: string
  }) => {
    loading.value = true
    try {
      const reponse = await appelAuth<any>('/auth/signup-cabinet', { method: 'POST', body: formData })
      appliquerSession(reponse)
      // Adresse de l'espace du nouveau cabinet (sous-domaine, si le
      // cloisonnement est actif) : la page de connexion y redirige.
      return { error: null, urlEspace: reponse.url_espace as string | undefined }
    } catch (e: any) {
      console.error('Erreur signup cabinet:', e)
      return { error: e.data?.detail || e.message || 'Erreur lors de la création du compte cabinet.' }
    } finally {
      loading.value = false
    }
  }

  const logout = async () => {
    loading.value = true
    try {
      await appelAuth('/auth/logout', {
        method: 'POST',
        headers: token.value ? { Authorization: `Bearer ${token.value}` } : {}
      })
    } catch (e) {
      console.error(e)
    } finally {
      effacerSession()
      loading.value = false
      navigateTo('/login')
    }
  }

  const changePassword = async (oldPassword: string, newPassword: string) => {
    loading.value = true
    try {
      const reponse = await appelAuth<any>('/auth/change-password', {
        method: 'POST',
        headers: token.value ? { Authorization: `Bearer ${token.value}` } : {},
        body: { old_password: oldPassword, new_password: newPassword }
      })
      // Les autres sessions sont fermées par l'API ; celle-ci repart sur des jetons neufs.
      if (reponse?.access_token) appliquerSession(reponse)
      if (user.value) user.value = { ...user.value, is_default_password: false }
      return { error: null, message: reponse?.message || 'Mot de passe mis à jour avec succès.' }
    } catch (e: any) {
      return { error: e.data?.detail || e.message || 'Erreur lors de la modification du mot de passe.' }
    } finally {
      loading.value = false
    }
  }

  const getDefaultRedirect = (targetUser?: any) => {
    const u = targetUser || user.value
    if (!u) return '/login'
    return destinationParDefaut(u)
  }

  return {
    user,
    token,
    loading,
    initialized,
    init,
    ensureInitialized,
    rafraichir,
    jetonValide,
    login,
    signupCabinet,
    logout,
    changePassword,
    getDefaultRedirect
  }
}
