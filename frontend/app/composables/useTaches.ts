/**
 * Tâches de fond : calcul de paie en lot, envois d'e-mails, PDF groupés, imports.
 *
 * La route appelée répond aussitôt (202) avec la tâche ; on suit ensuite son
 * avancement sur `/taches/{id}` jusqu'à ce qu'elle soit terminée ou en échec.
 */

export type StatutTache = 'en_attente' | 'en_cours' | 'terminee' | 'echouee'

export interface Tache {
  id: string
  type: string
  libelle: string
  statut: StatutTache
  dossier_id: number | null
  progression: number
  total: number
  message: string | null
  resultat: Record<string, unknown> | null
  erreur: string | null
  fichier_nom: string | null
}

/** Erreur d'une tâche qui s'est terminée en échec (message destiné à l'utilisateur). */
export class TacheEchouee extends Error {
  constructor(public tache: Tache) {
    super(tache.erreur || 'Le traitement a échoué.')
  }
}

const FINIS: StatutTache[] = ['terminee', 'echouee']
const INTERVALLE_MS = 1000

const attendre = (ms: number) => new Promise(resolve => setTimeout(resolve, ms))

export const useTaches = () => {
  // Résolus pendant le setup du composant : après un `await`, le contexte
  // d'injection n'est plus disponible.
  const { get, post } = useApi()
  const config = useRuntimeConfig()
  const { jetonValide } = useAuth()

  /** Suit une tâche jusqu'à sa fin ; `surAvancement` reçoit chaque état lu. */
  const suivre = async (tache: Tache, surAvancement?: (t: Tache) => void): Promise<Tache> => {
    let courante = tache
    surAvancement?.(courante)
    while (!FINIS.includes(courante.statut)) {
      await attendre(INTERVALLE_MS)
      courante = (await get(`/taches/${courante.id}`)) as Tache
      surAvancement?.(courante)
    }
    if (courante.statut === 'echouee') throw new TacheEchouee(courante)
    return courante
  }

  /** Lance une tâche (POST) puis la suit ; renvoie la tâche terminée. */
  const lancer = async (
    chemin: string,
    corps?: unknown,
    surAvancement?: (t: Tache) => void,
    options: Record<string, unknown> = {}
  ): Promise<Tache> => {
    const tache = (await post(chemin, corps, options)) as Tache
    return suivre(tache, surAvancement)
  }

  /** Télécharge le fichier produit par une tâche (PDF groupé…). */
  const telechargerFichier = async (tache: Tache, nom?: string) => {
    const reponse = await fetch(`${resoudreApiBase(config.public.apiBase)}/taches/${tache.id}/fichier`, {
      headers: { Authorization: `Bearer ${await jetonValide()}` }
    })
    if (!reponse.ok) throw new Error(`HTTP ${reponse.status}`)
    const lien = document.createElement('a')
    lien.href = URL.createObjectURL(await reponse.blob())
    lien.download = nom || tache.fichier_nom || 'fichier'
    lien.click()
    URL.revokeObjectURL(lien.href)
  }

  return { lancer, suivre, telechargerFichier }
}
