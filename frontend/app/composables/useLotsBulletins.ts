import type { Ref } from 'vue'

/** Échec par élément rapporté dans le résultat d'une tâche en lot. */
interface ErreurLot {
  contrat_id?: number
  bulletin_id?: number
  matricule?: string | null
  nom_complet?: string | null
  message: string
}

interface ResultatCalcul {
  total_calcules: number
  total_erreurs: number
  erreurs: ErreurLot[]
}

interface ResultatEnvoi {
  envoyes: number
  total_erreurs: number
  erreurs: ErreurLot[]
}

/**
 * Traitements en lot des écrans de bulletins (calcul, envoi par e-mail) :
 * une seule tâche de fond côté serveur, dont l'avancement alimente la barre
 * de progression de l'écran.
 */
export const useLotsBulletins = (etat: { enCours: Ref<boolean>, progression: Ref<number>, total: Ref<number> }) => {
  const { lancer } = useTaches()
  const toast = useToast()

  /** Lance la tâche et la suit ; `null` si elle a échoué (erreur affichée). */
  const executerEnLot = async (chemin: string, corps: unknown, total: number): Promise<Tache | null> => {
    etat.enCours.value = true
    etat.progression.value = 0
    etat.total.value = total
    try {
      return await lancer(chemin, corps, (tache) => {
        etat.progression.value = tache.progression
        etat.total.value = tache.total || total
      })
    } catch (e) {
      if (e instanceof TacheEchouee) {
        toast.add({ title: 'Traitement interrompu', description: e.message, color: 'danger' })
      }
      return null
    } finally {
      etat.enCours.value = false
    }
  }

  /** Calcule les bulletins des contrats donnés pour la période. */
  const calculer = async (contratIds: number[], mois: number, annee: number, commentaire: string) => {
    const tache = await executerEnLot('/bulletins/calculer-selection', {
      contrat_ids: contratIds, mois, annee, commentaire
    }, contratIds.length)
    if (!tache) return
    const r = tache.resultat as unknown as ResultatCalcul
    toast.add({
      title: 'Génération terminée',
      description: `${r.total_calcules} bulletin(s) de salaire calculé(s) avec succès.`,
      color: r.total_erreurs ? 'warning' : 'success'
    })
    if (r.total_erreurs) {
      toast.add({
        title: `${r.total_erreurs} bulletin(s) non calculé(s)`,
        description: r.erreurs.slice(0, 3)
          .map(e => `${e.nom_complet || e.matricule || e.contrat_id} : ${e.message}`).join('\n'),
        color: 'danger'
      })
    }
  }

  /** Envoie les bulletins par e-mail aux salariés ou au gestionnaire du dossier. */
  const envoyer = async (bulletinIds: number[], destinataire: 'employe' | 'gestionnaire') => {
    const tache = await executerEnLot('/bulletins/envoyer-lot', {
      bulletin_ids: bulletinIds, destinataire
    }, bulletinIds.length)
    if (!tache) return
    const r = tache.resultat as unknown as ResultatEnvoi
    toast.add({
      title: destinataire === 'employe' ? 'Envoi d\'emails aux employés terminé' : 'Envoi au gestionnaire terminé',
      description: `${r.envoyes} email(s) envoyé(s) avec succès.`,
      color: r.total_erreurs ? 'warning' : 'success'
    })
    if (r.total_erreurs) {
      toast.add({
        title: 'Certains emails n\'ont pas pu être envoyés',
        description: r.erreurs.slice(0, 3).map(e => `${e.nom_complet || e.bulletin_id} : ${e.message}`).join('\n'),
        color: 'danger'
      })
    }
  }

  return { calculer, envoyer }
}
