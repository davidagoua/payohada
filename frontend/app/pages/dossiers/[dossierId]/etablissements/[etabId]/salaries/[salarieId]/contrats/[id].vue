<script setup>
const route = useRoute()
const router = useRouter()
const { get, put, delete: apiDelete, extractFieldErrors } = useApi()
const toast = useToast()
const fieldErrors = ref({})

const dossierId = route.params.dossierId
const etabId = route.params.etabId
const salarieId = route.params.salarieId
const contratId = route.params.id

const contrat = ref(null)
const loading = ref(true)

// Global State for breadcrumbs
const currentDossier = useState('current-dossier')

// Editable fields (supported by ContratUpdate schema)
const editEmploi = ref('')
const editTypeContrat = ref(10)
const editSalaireMensuel = ref(0.0)
const editSalaireHoraire = ref(0.0)
const editTypeSalaire = ref('Mensuel')
const editModeCalcul = ref('brut')
const editStatut = ref('actif')
const editUniteTemps = ref('Heures')
const editTypeSalarieCnps = ref(null)
const editBranchesCnps = ref('123')
const editSursalaire = ref(0.0)
const editIndemniteTransport = ref(0.0)
const editDotationTelephonique = ref(0.0)

// Departure & STC State
const departSalarie = ref(null)
const soldeToutCompte = ref(null)
const showDepartModal = ref(false)

const departDateSortie = ref('')
const departMotifSortie = ref(10)
const departDernierJourTravaille = ref('')
const departMaintienAffiliation = ref(false)
const departCommentaire = ref('')

const editIndemniteLicenciement = ref(0.0)
const editIndemniteCongesPayes = ref(0.0)
const editIndemnitePreavis = ref(0.0)
const editIndemniteAutre = ref(0.0)
const editStcCommentaire = ref('')
const savingStc = ref(false)

const totalStc = computed(() => {
  return (Number(editIndemniteCongesPayes.value) || 0) +
         (Number(editIndemniteLicenciement.value) || 0) +
         (Number(editIndemnitePreavis.value) || 0) +
         (Number(editIndemniteAutre.value) || 0)
})

const currentEtab = ref(null)
const postes = ref([])
const editPosteSalaireId = ref(null)
const editDateDebutContrat = ref('')
const editDateAnciennete = ref('')

const fetchPostes = async () => {
  try {
    const etabData = await get(`/etablissements/${etabId}`)
    currentEtab.value = etabData
    if (etabData.secteur_id) {
      const sectorPostes = await get(`/secteurs/${etabData.secteur_id}/postes`)
      if (sectorPostes && sectorPostes.length > 0) {
        postes.value = sectorPostes
        return
      }
    }
    // Fallback if no sector or sector has no predefined postes in grid
    postes.value = await get('/postes-salaires') || []
  } catch (e) {
    console.error("Error loading postes:", e)
  }
}

watch(editPosteSalaireId, (newId) => {
  if (!newId) return
  const match = postes.value.find(p => p.id === Number(newId))
  if (match) {
    editEmploi.value = `${match.categorie_professionnelle} - ${match.echelon_categorie}`
    updateSursalaire()
  }
})

const updateSursalaire = () => {
  if (!editPosteSalaireId.value) return
  const match = postes.value.find(p => p.id === Number(editPosteSalaireId.value))
  if (match) {
    if (editTypeSalaire.value === 'Mensuel') {
      const baseSalary = match.salaire_mensuel_fcfa || 0
      editSursalaire.value = Math.max(0, Number(editSalaireMensuel.value || 0) - baseSalary)
    } else {
      const baseSalary = Number(match.taux_horaire_fcfa || 0)
      editSursalaire.value = Math.max(0, Number(editSalaireHoraire.value || 0) - baseSalary)
    }
  }
}

watch([editSalaireMensuel, editSalaireHoraire, editTypeSalaire], () => {
  updateSursalaire()
})

// Bulletins list & modal
const bulletins = ref([])
const showModal = ref(false)
const calcMois = ref(new Date().getMonth() + 1)
const calcAnnee = ref(new Date().getFullYear())
// Vide : l'acompte déjà saisi sur le bulletin est conservé.
const calcAcompte = ref(null)
const calcCommentaire = ref('')
const calcLoading = ref(false)

const fetchContratDetails = async () => {
  loading.value = true
  try {
    // Ensure parent dossier context is loaded
    if (!currentDossier.value) {
      const parentDossier = await get(`/dossiers/${dossierId}`)
      currentDossier.value = parentDossier
    }

    const data = await get(`/contrats/${contratId}`)
    contrat.value = data

    // Fetch postes first so that they are available when editPosteSalaireId is populated
    await fetchPostes()

    // Populate Editable Fields
    editEmploi.value = data.emploi || ''
    editTypeContrat.value = data.type_contrat_travail || 10
    editSalaireMensuel.value = data.salaire_mensuel || 0.0
    editSalaireHoraire.value = data.salaire_horaire || 0.0
    editTypeSalaire.value = data.type_salaire || 'Mensuel'
    editModeCalcul.value = data.mode_calcul || 'brut'
    editPosteSalaireId.value = data.poste_salaire_id || null
    editStatut.value = data.statut || 'actif'
    editUniteTemps.value = data.unite_temps || 'Heures'
    editTypeSalarieCnps.value = data.cnps_type_salarie || null
    editBranchesCnps.value = data.cnps_branches || '123'
    editDateDebutContrat.value = data.date_debut_contrat || ''
    editDateAnciennete.value = data.date_anciennete || ''
    editSursalaire.value = data.sursalaire || 0.0
    editIndemniteTransport.value = data.indemnite_transport || 0.0
    editDotationTelephonique.value = data.dotation_telephonique || 0.0

    // Fetch bulletins
    const bList = await get(`/dossiers/${dossierId}/bulletins`, { query: { contrat_id: contratId } })
    bulletins.value = bList || []

    // Fetch departure info
    await fetchDepartInfo()

  } catch (e) {
    console.error(e)
    router.push(`/dossiers/${dossierId}/etablissements/${etabId}/salaries/${salarieId}`)
  } finally {
    loading.value = false
  }
}

const handleUpdateContrat = async () => {
  fieldErrors.value = {}
  try {
    const payload = {
      emploi: editEmploi.value || null,
      poste_salaire_id: editPosteSalaireId.value ? Number(editPosteSalaireId.value) : null,
      type_contrat_travail: Number(editTypeContrat.value),
      salaire_mensuel: Number(editSalaireMensuel.value) || 0.0,
      salaire_horaire: Number(editSalaireHoraire.value) || 0.0,
      type_salaire: editTypeSalaire.value,
      mode_calcul: editModeCalcul.value,
      statut: editStatut.value,
      unite_temps: editUniteTemps.value,
      cnps_type_salarie: editTypeSalarieCnps.value,
      cnps_branches: editBranchesCnps.value,
      sursalaire: Number(editSursalaire.value) || 0.0,
      indemnite_transport: Number(editIndemniteTransport.value) || 0.0,
      dotation_telephonique: Number(editDotationTelephonique.value) || 0.0,
      date_debut_contrat: editDateDebutContrat.value || null,
      date_anciennete: editDateAnciennete.value || null
    }

    const res = await put(`/contrats/${contratId}`, payload)
    if (res) {
      toast.add({
        title: 'Mis à jour',
        description: 'Le contrat de travail a été mis à jour avec succès.',
        color: 'success'
      })
      await fetchContratDetails()
    }
  } catch (e) {
    console.error(e)
    if (e.status === 422) {
      fieldErrors.value = extractFieldErrors(e)
    }
  }
}

const handleCalculateBulletin = async () => {
  calcLoading.value = true
  try {
    const payload = {
      contrat_id: Number(contratId),
      mois: Number(calcMois.value),
      annee: Number(calcAnnee.value),
      acompte: calcAcompte.value === '' ? null : calcAcompte.value,
      commentaire: calcCommentaire.value || null
    }
    const res = await post('/bulletins/calculer', payload)
    if (res) {
      toast.add({
        title: 'Bulletin calculé',
        description: `Le bulletin pour la période ${calcMois.value}/${calcAnnee.value} a été généré avec succès.`,
        color: 'success'
      })
      showModal.value = false
      calcAcompte.value = null
      calcCommentaire.value = ''
      await fetchContratDetails()
    }
  } catch (e) {
    console.error(e)
  } finally {
    calcLoading.value = false
  }
}

const handleDeleteContrat = async () => {
  if (!confirm('Supprimer définitivement ce contrat de travail ?')) return
  try {
    await apiDelete(`/contrats/${contratId}`)
    toast.add({
      title: 'Contrat supprimé',
      description: 'Le contrat de travail a été supprimé.',
      color: 'success'
    })
    router.push(`/dossiers/${dossierId}/etablissements/${etabId}/salaries/${salarieId}`)
  } catch (e) {
    console.error(e)
  }
}

const fetchDepartInfo = async () => {
  try {
    const dep = await get(`/contrats/${contratId}/depart`)
    departSalarie.value = dep
    if (dep) {
      departDateSortie.value = dep.date_sortie || ''
      departMotifSortie.value = dep.motif_sortie || 10
      departDernierJourTravaille.value = dep.dernier_jour_travaille || ''
      departMaintienAffiliation.value = dep.maintien_affiliation || false
      departCommentaire.value = dep.commentaire || ''

      const stcData = await get(`/contrats/${contratId}/solde-tout-compte`)
      soldeToutCompte.value = stcData
      if (stcData) {
        editIndemniteLicenciement.value = stcData.indemnite_licenciement || 0.0
        editIndemniteCongesPayes.value = stcData.indemnite_conges_payes || 0.0
        editIndemnitePreavis.value = stcData.indemnite_preavis || 0.0
        editIndemniteAutre.value = stcData.indemnite_autre || 0.0
        editStcCommentaire.value = stcData.commentaire || ''
      }
    } else {
      soldeToutCompte.value = null
    }
  } catch (e) {
    console.error("Error fetching departure info:", e)
  }
}

const handleDeclareDepart = async () => {
  if (!departDateSortie.value) {
    toast.add({
      title: 'Validation',
      description: 'La date de sortie est obligatoire.',
      color: 'warning'
    })
    return
  }
  try {
    const payload = {
      date_sortie: departDateSortie.value,
      motif_sortie: Number(departMotifSortie.value),
      dernier_jour_travaille: departDernierJourTravaille.value || null,
      maintien_affiliation: departMaintienAffiliation.value,
      commentaire: departCommentaire.value || null
    }
    const res = await post(`/contrats/${contratId}/depart`, payload)
    if (res) {
      toast.add({
        title: 'Départ enregistré',
        description: 'Le départ du salarié a été enregistré avec succès.',
        color: 'success'
      })
      showDepartModal.value = false
      await fetchContratDetails()
    }
  } catch (e) {
    console.error("Error declaring departure:", e)
  }
}

const handleCancelDepart = async () => {
  if (!confirm('Êtes-vous sûr de vouloir annuler le départ de ce salarié ? Cela réactivera le contrat et supprimera le Solde de Tout Compte.')) return
  try {
    await apiDelete(`/contrats/${contratId}/depart`)
    toast.add({
      title: 'Départ annulé',
      description: 'Le départ a été annulé et le contrat est repassé à l\'état actif.',
      color: 'success'
    })
    departSalarie.value = null
    soldeToutCompte.value = null
    await fetchContratDetails()
  } catch (e) {
    console.error("Error cancelling departure:", e)
  }
}

const handleSaveStc = async () => {
  savingStc.value = true
  try {
    const payload = {
      indemnite_licenciement: Number(editIndemniteLicenciement.value) || 0.0,
      indemnite_conges_payes: Number(editIndemniteCongesPayes.value) || 0.0,
      indemnite_preavis: Number(editIndemnitePreavis.value) || 0.0,
      indemnite_autre: Number(editIndemniteAutre.value) || 0.0,
      commentaire: editStcCommentaire.value || null,
      statut: soldeToutCompte.value ? soldeToutCompte.value.statut : 'genere'
    }
    const res = await put(`/contrats/${contratId}/solde-tout-compte`, payload)
    if (res) {
      toast.add({
        title: 'Solde Tout Compte mis à jour',
        description: 'Les montants du Solde de Tout Compte ont été enregistrés.',
        color: 'success'
      })
      await fetchContratDetails()
    }
  } catch (e) {
    console.error("Error saving STC:", e)
  } finally {
    savingStc.value = false
  }
}

const getMotifLabel = (code) => {
  const motifs = {
    10: 'Démission',
    20: 'Licenciement',
    30: 'Rupture conventionnelle',
    40: 'Fin de CDD',
    50: 'Retraite',
    60: 'Décès',
    70: 'Force majeure',
    99: 'Autre motif'
  }
  return motifs[code] || 'Non spécifié'
}

onMounted(() => {
  fetchContratDetails()
})
</script>

<template>
  <div v-if="loading" class="flex flex-col items-center justify-center py-20 space-y-4">
    <Icon name="i-lucide-loader-2" class="w-8 h-8 animate-spin text-green-600" />
    <span class="text-sm text-slate-500 font-medium">Chargement du contrat de travail...</span>
  </div>

  <div v-else-if="contrat" class="space-y-6">
    <!-- Header Object page -->
    <div class="bg-white border border-slate-200 rounded-xl p-6 shadow-sm flex flex-col md:flex-row justify-between items-start md:items-center gap-4">
      <div class="flex items-center space-x-4">
        <div class="w-12 h-12 bg-navy-50 text-navy-700 rounded-lg flex items-center justify-center font-bold text-lg border border-navy-200">
          CT
        </div>
        <div>
          <h1 class="text-2xl font-bold text-navy-900 leading-tight">
            Contrat N° {{ contrat.numero_contrat }}
          </h1>
          <p class="text-xs text-slate-500 font-mono mt-1">Poste : {{ contrat.emploi || 'Non spécifié' }}</p>
        </div>
      </div>
      
      <div class="flex flex-wrap gap-3">
        <NuxtLink
          :to="`/dossiers/${dossierId}/etablissements/${etabId}/salaries/${salarieId}/contrats/${contratId}/avantages-nature`"
          class="px-4 py-2 border border-navy-200 text-sm font-semibold rounded-lg hover:bg-navy-50 text-navy-700 transition-colors flex items-center gap-1.5"
        >
          <Icon name="i-lucide-house-plus" class="w-4 h-4" />
          Avantages en nature
        </NuxtLink>
        <button 
          @click="handleDeleteContrat"
          class="px-4 py-2 border border-red-200 text-sm font-semibold rounded-lg hover:bg-red-50 text-red-600 transition-colors flex items-center gap-1.5"
        >
          <Icon name="i-lucide-trash-2" class="w-4 h-4" />
          Rupture / Supprimer
        </button>
      </div>
    </div>

    <div class="grid grid-cols-1 lg:grid-cols-3 gap-6">
      
      <!-- Left 2 Cols: Edit Form -->
      <div class="lg:col-span-2 space-y-6">
        <div class="bg-white border border-slate-200 rounded-xl p-6 shadow-sm">
          <form @submit.prevent="handleUpdateContrat" class="space-y-6">
            <h3 class="text-lg font-bold text-navy-900 border-b border-slate-100 pb-2">Paramètres du Contrat</h3>
            
            <div class="grid grid-cols-1 md:grid-cols-2 gap-6">
              <div>
                <label class="block text-xs font-semibold uppercase tracking-wider text-slate-500">Poste (Grille Salariale)</label>
                <Select
                  v-model="editPosteSalaireId"
                  class="mt-1 block w-full text-sm w-full"
                  :options="[
                    { label: `-- Aucun poste (saisie libre) --`, value: null },
                    ...postes.map(p => ({ label: `${p.categorie_professionnelle} - ${p.echelon_categorie} ${p.salaire_mensuel_fcfa ? `(${p.salaire_mensuel_fcfa} FCFA)` : `(${p.taux_horaire_fcfa} FCFA/h)`}`, value: p.id }))
                  ]"
                  option-label="label"
                  option-value="value"
                />
              </div>
              <div>
                <label class="block text-xs font-semibold uppercase tracking-wider text-slate-500">Intitulé de l'emploi (Poste)</label>
                <InputText
                  v-model="editEmploi"
                  placeholder="Ex: Développeur Senior"
                  :class="[
                    'mt-1 block w-full px-3 py-2 border rounded-lg text-sm transition-colors',
                    fieldErrors.emploi ? 'border-red-300 focus:ring-2 focus:ring-red-500 focus:border-red-500 bg-red-50/30' : 'border-slate-300 focus:ring-2 focus:ring-green-500 focus:border-green-500'
                  ]"
                />
                <p v-if="fieldErrors.emploi" class="mt-1 text-xs text-red-650 font-medium">{{ fieldErrors.emploi }}</p>
              </div>
              <div>
                <label class="block text-xs font-semibold uppercase tracking-wider text-slate-500">Statut du contrat</label>
                <Select
                  v-model="editStatut"
                  class="mt-1 block w-full text-sm"
                  :options="[
                    { label: `Actif`, value: 'actif' },
                    { label: `Suspendu (ex: congé sabbatique)`, value: 'suspendu' },
                    { label: `Terminé (sortie de grille)`, value: 'termine' }
                  ]"
                  option-label="label"
                  option-value="value"
                />
              </div>
            </div>

            <!-- Dates de référence : elles déterminent l'ancienneté, donc
                 l'acquisition des congés payés. -->
            <div class="grid grid-cols-1 md:grid-cols-2 gap-6 border-t border-slate-100 pt-4">
              <div>
                <label class="block text-xs font-semibold uppercase tracking-wider text-slate-500">Date d'embauche</label>
                <InputText
                  v-model="editDateDebutContrat"
                  type="date"
                  class="mt-1 block w-full px-3 py-2 border border-slate-300 rounded-lg text-sm focus:ring-2 focus:ring-green-500 focus:border-green-500"
                />
                <p class="mt-1 text-xs text-slate-500">Début du contrat de travail.</p>
              </div>
              <div>
                <label class="block text-xs font-semibold uppercase tracking-wider text-slate-500">Date d'ancienneté</label>
                <InputText
                  v-model="editDateAnciennete"
                  type="date"
                  class="mt-1 block w-full px-3 py-2 border border-slate-300 rounded-lg text-sm focus:ring-2 focus:ring-green-500 focus:border-green-500"
                />
                <p class="mt-1 text-xs text-slate-500">
                  Facultative. Si elle est renseignée, elle prime sur la date
                  d'embauche pour le calcul des congés payés.
                </p>
              </div>
            </div>

            <div class="grid grid-cols-1 md:grid-cols-2 gap-6">
              <div>
                <label class="block text-xs font-semibold uppercase tracking-wider text-slate-500">Type de Contrat</label>
                <Select
                  v-model="editTypeContrat"
                  class="mt-1 block w-full text-sm"
                  :options="[
                    { label: `CDI - Contrat à durée indéterminée (10)`, value: 10 },
                    { label: `CDD - Contrat à durée déterminée (29)`, value: 29 },
                    { label: `Contrat Apprentissage (18)`, value: 18 },
                    { label: `Contrat de professionnalisation (28)`, value: 28 }
                  ]"
                  option-label="label"
                  option-value="value"
                />
              </div>
              <div>
                <label class="block text-xs font-semibold uppercase tracking-wider text-slate-500">Mode de Rémunération</label>
                <Select
                  v-model="editTypeSalaire"
                  class="mt-1 block w-full text-sm"
                  :options="[
                    { label: `Salaire Mensuel Fixe`, value: 'Mensuel' },
                    { label: `Taux Horaire`, value: 'Horaire' }
                  ]"
                  option-label="label"
                  option-value="value"
                />
              </div>
            </div>

            <div class="grid grid-cols-1 md:grid-cols-3 gap-6 border-t border-slate-100 pt-4">
              <div>
                <label class="block text-xs font-semibold uppercase tracking-wider text-slate-500">
                  Salaire Mensuel {{ editModeCalcul === 'net' ? 'Net' : 'Brut' }} (FCFA)
                </label>
                <InputText
                  v-model.number="editSalaireMensuel"
                  type="number"
                  step="0.01"
                  :class="[
                    'mt-1 block w-full px-3 py-2 border rounded-lg text-sm font-mono transition-colors',
                    fieldErrors.salaire_mensuel ? 'border-red-300 focus:ring-2 focus:ring-red-500 focus:border-red-500 bg-red-50/30' : 'border-slate-300'
                  ]"
                />
                <p v-if="fieldErrors.salaire_mensuel" class="mt-1 text-xs text-red-650 font-medium">{{ fieldErrors.salaire_mensuel }}</p>
              </div>
              <div>
                <label class="block text-xs font-semibold uppercase tracking-wider text-slate-500">
                  Taux Horaire {{ editModeCalcul === 'net' ? 'Net' : 'Brut' }} (FCFA)
                </label>
                <InputText
                  v-model.number="editSalaireHoraire"
                  type="number"
                  step="0.01"
                  :class="[
                    'mt-1 block w-full px-3 py-2 border rounded-lg text-sm font-mono transition-colors',
                    fieldErrors.salaire_horaire ? 'border-red-300 focus:ring-2 focus:ring-red-500 focus:border-red-500 bg-red-50/30' : 'border-slate-300'
                  ]"
                />
                <p v-if="fieldErrors.salaire_horaire" class="mt-1 text-xs text-red-650 font-medium">{{ fieldErrors.salaire_horaire }}</p>
              </div>
              <div>
                <label class="block text-xs font-semibold uppercase tracking-wider text-slate-500">Nature du salaire</label>
                <Select
                  v-model="editModeCalcul"
                  class="mt-1 block w-full text-sm"
                  :options="[
                    { label: `Brut`, value: 'brut' },
                    { label: `Net`, value: 'net' }
                  ]"
                  option-label="label"
                  option-value="value"
                />
              </div>
            </div>

            <ContratCnps v-model:type-salarie="editTypeSalarieCnps" v-model:branches="editBranchesCnps" :type-salaire="editTypeSalaire" />
            <div class="grid grid-cols-1 md:grid-cols-2 gap-6 border-t border-slate-100 pt-4">
              <div>
                <label class="block text-xs font-semibold uppercase tracking-wider text-slate-500">Unité de Temps</label>
                <Select
                  v-model="editUniteTemps"
                  class="mt-1 block w-full text-sm"
                  :options="[
                    { label: `Heures`, value: 'Heures' },
                    { label: `Jours`, value: 'Jours' }
                  ]"
                  option-label="label"
                  option-value="value"
                />
              </div>
              <div>
                <label class="block text-xs font-semibold uppercase tracking-wider text-slate-500">Sursalaire (FCFA)</label>
                <InputText
                  v-model.number="editSursalaire"
                  type="number"
                  step="0.01"
                  :class="[
                    'mt-1 block w-full px-3 py-2 border rounded-lg text-sm font-mono transition-colors',
                    fieldErrors.sursalaire ? 'border-red-300 focus:ring-2 focus:ring-red-500 focus:border-red-500 bg-red-50/30' : 'border-slate-300'
                  ]"
                />
                <p v-if="fieldErrors.sursalaire" class="mt-1 text-xs text-red-650 font-medium">{{ fieldErrors.sursalaire }}</p>
                <p class="mt-1 text-[10px] text-slate-400">
                  Complément par rapport à la grille. Il est <strong>déjà compris</strong> dans le salaire mensuel brut.
                </p>
              </div>
            </div>

            <div class="grid grid-cols-1 md:grid-cols-2 gap-6">
              <div>
                <label class="block text-xs font-semibold uppercase tracking-wider text-slate-500">Indemnité de Transport (FCFA)</label>
                <InputText
                  v-model.number="editIndemniteTransport"
                  type="number"
                  step="0.01"
                  :class="[
                    'mt-1 block w-full px-3 py-2 border rounded-lg text-sm font-mono transition-colors',
                    fieldErrors.indemnite_transport ? 'border-red-300 focus:ring-2 focus:ring-red-500 focus:border-red-500 bg-red-50/30' : 'border-slate-300'
                  ]"
                />
                <p class="mt-1 text-xs text-slate-500">Montant pour un mois complet (26 jours), versé selon les jours travaillés.</p>
                <p v-if="fieldErrors.indemnite_transport" class="mt-1 text-xs text-red-650 font-medium">{{ fieldErrors.indemnite_transport }}</p>
              </div>
              <div>
                <label class="block text-xs font-semibold uppercase tracking-wider text-slate-500">Dotation Téléphonique (FCFA)</label>
                <InputText
                  v-model.number="editDotationTelephonique"
                  type="number"
                  step="0.01"
                  :class="[
                    'mt-1 block w-full px-3 py-2 border rounded-lg text-sm font-mono transition-colors',
                    fieldErrors.dotation_telephonique ? 'border-red-300 focus:ring-2 focus:ring-red-500 focus:border-red-500 bg-red-50/30' : 'border-slate-300'
                  ]"
                />
                <p class="mt-1 text-xs text-slate-500">Hors base imposable : s'ajoute au net, au bas du bulletin.</p>
                <p v-if="fieldErrors.dotation_telephonique" class="mt-1 text-xs text-red-650 font-medium">{{ fieldErrors.dotation_telephonique }}</p>
              </div>
            </div>

            <div class="flex justify-end pt-4 border-t border-slate-100">
              <button type="submit" class="px-6 py-2.5 bg-green-600 hover:bg-green-700 text-white font-semibold rounded-lg shadow transition-colors">
                Mettre à jour le contrat
              </button>
            </div>
          </form>
        </div>

        <!-- Bulletins de paie list -->
        <div class="bg-white border border-slate-200 rounded-xl p-6 shadow-sm">
          <div class="flex justify-between items-center border-b border-slate-100 pb-4 mb-4">
            <div>
              <h3 class="text-lg font-bold text-navy-900">Bulletins de Paie</h3>
              <p class="text-xs text-slate-500">Bulletins calculés pour ce contrat.</p>
            </div>
            <button 
              @click="showModal = true"
              class="px-3 py-1.5 bg-green-600 hover:bg-green-700 text-white font-semibold rounded-lg text-xs transition-colors flex items-center gap-1.5 shadow-sm"
            >
              <Icon name="i-lucide-calculator" class="w-3.5 h-3.5" />
              Calculer un bulletin
            </button>
          </div>

          <div v-if="bulletins.length === 0" class="text-center py-8 text-slate-500 italic text-sm">
            Aucun bulletin généré pour ce contrat.
          </div>
          <div v-else class="overflow-x-auto">
            <DataTable
              :pt="{ thead: { class: 'bg-slate-50 text-slate-500 font-semibold uppercase tracking-wider text-[11px]' }, tbody: { class: 'bg-white' } }"
              class="min-w-full divide-y divide-slate-200 text-sm"
              :value="bulletins"
              data-key="id"
              @row-click="({ data: b }) => router.push(`/dossiers/${dossierId}/etablissements/${etabId}/salaries/${salarieId}/contrats/${contratId}/bulletins/${b.id}`)"
              :row-class="() => 'cursor-pointer group'"
              row-hover
            >
              <Column header="Période" header-class="px-4 py-3 text-left" body-class="px-4 py-3 font-semibold text-slate-800">
                <template #body="{ data: b }">
                  {{ String(b.mois).padStart(2, '0') }}/{{ b.annee }}
                </template>
              </Column>
              <Column header="Statut" header-class="px-4 py-3 text-left" body-class="px-4 py-3">
                <template #body="{ data: b }">
                  <span
                    :class="[
                      b.statut === 'valide' ? 'bg-green-50 text-green-700 border-green-200' : 'bg-yellow-50 text-yellow-700 border-yellow-200',
                      'px-2 py-0.5 rounded text-[10px] uppercase font-bold border'
                    ]"
                  >
                    {{ b.statut }}
                  </span>
                </template>
              </Column>
              <Column header="Brut (FCFA)" header-class="px-4 py-3 text-right" body-class="px-4 py-3 text-right font-mono text-slate-600">
                <template #body="{ data: b }">
                  {{ b.salaire_brut?.toLocaleString('fr-FR', { minimumFractionDigits: 2 }) }}
                </template>
              </Column>
              <Column header="Retenues (FCFA)" header-class="px-4 py-3 text-right" body-class="px-4 py-3 text-right font-mono text-slate-600">
                <template #body="{ data: b }">
                  {{ b.cotisations_salariales?.toLocaleString('fr-FR', { minimumFractionDigits: 2 }) }}
                </template>
              </Column>
              <Column header="Net à Payer (FCFA)" header-class="px-4 py-3 text-right" body-class="px-4 py-3 text-right font-mono font-bold text-slate-900">
                <template #body="{ data: b }">
                  {{ b.net_a_payer?.toLocaleString('fr-FR', { minimumFractionDigits: 2 }) }}
                </template>
              </Column>
              <Column header-class="relative px-4 py-3" body-class="px-4 py-3 text-right">
                <template #header>
                  <span class="sr-only">Actions</span>
                </template>
                <template #body>
                  <span class="text-navy-700 group-hover:underline text-xs font-semibold flex items-center justify-end gap-1">
                    Visualiser
                    <Icon name="i-lucide-eye" class="w-4 h-4" />
                  </span>
                </template>
              </Column>
            </DataTable>
          </div>
        </div>
      </div>

      <!-- Right Col: Read-only Metadata Details -->
      <div class="space-y-6">
        <div class="bg-white border border-slate-200 rounded-xl p-6 shadow-sm space-y-4">
          <h3 class="text-sm font-bold text-navy-900 border-b border-slate-100 pb-2">Informations Administratives</h3>
          
          <div class="space-y-3 text-xs">
            <div>
              <span class="block font-semibold text-slate-400 uppercase tracking-wider">Identifiant Contrat</span>
              <span class="text-sm font-mono font-bold text-slate-700">{{ contrat.numero_contrat }}</span>
            </div>
            <div>
              <span class="block font-semibold text-slate-400 uppercase tracking-wider">Date d'embauche</span>
              <span class="text-sm font-bold text-slate-700">{{ contrat.date_debut_contrat || 'Non renseignée' }}</span>
            </div>
            <div v-if="contrat.date_fin_previsionnelle_contrat">
              <span class="block font-semibold text-slate-400 uppercase tracking-wider">Fin de contrat prévue</span>
              <span class="text-sm font-bold text-slate-700">{{ contrat.date_fin_previsionnelle_contrat }}</span>
            </div>
            <div>
              <span class="block font-semibold text-slate-400 uppercase tracking-wider">Ancienneté retenue</span>
              <span class="text-sm font-bold text-slate-700">{{ contrat.date_anciennete || contrat.date_debut_contrat || 'Non renseignée' }}</span>
            </div>
            <div>
              <span class="block font-semibold text-slate-400 uppercase tracking-wider">IDCC (CCN)</span>
              <span class="text-sm font-mono font-bold text-slate-700">{{ contrat.idcc || 'Non renseigné' }}</span>
            </div>
            <div>
              <span class="block font-semibold text-slate-400 uppercase tracking-wider">Matricule Salarié</span>
              <span class="text-sm font-mono text-slate-700">{{ contrat.matricule_salarie }}</span>
            </div>
            <div>
              <span class="block font-semibold text-slate-400 uppercase tracking-wider">Code Établissement</span>
              <span class="text-sm font-mono text-slate-700">{{ contrat.code_etablissement }}</span>
            </div>
          </div>
        </div>

        <ContratRepriseConges :contrat-id="contratId" />

        <!-- Départ Salarié & Solde Tout Compte -->
        <div class="bg-white border border-slate-200 rounded-xl p-6 shadow-sm space-y-4">
          <h3 class="text-sm font-bold text-navy-900 border-b border-slate-100 pb-2">Départ & Solde Tout Compte</h3>
          
          <div v-if="!departSalarie" class="space-y-4">
            <p class="text-xs text-slate-500 italic">
              Aucun départ n'a été enregistré pour ce salarié.
            </p>
            <NuxtLink
              :to="`/dossiers/${dossierId}/etablissements/${etabId}/salaries/${salarieId}/contrats/${contratId}/depart`"
              class="w-full px-4 py-2.5 bg-green-600 hover:bg-green-700 text-white font-semibold rounded-lg text-xs transition-colors flex items-center justify-center gap-1.5 shadow-sm"
            >
              <Icon name="i-lucide-calculator" class="w-4 h-4" />
              Départ &amp; solde de tout compte (calcul réglementaire)
            </NuxtLink>
            <button
              type="button"
              @click="showDepartModal = true"
              class="w-full px-4 py-2 border border-slate-300 hover:bg-slate-50 text-slate-600 font-semibold rounded-lg text-xs transition-colors flex items-center justify-center gap-1.5"
            >
              <Icon name="i-lucide-log-out" class="w-4 h-4" />
              Déclaration rapide (sans calcul)
            </button>
          </div>

          <div v-else class="space-y-6">
            <!-- Summary -->
            <div class="bg-red-50/50 border border-red-200 rounded-lg p-3 space-y-2 text-xs text-slate-700">
              <div class="flex justify-between items-center">
                <span class="font-bold uppercase tracking-wider text-[10px] text-red-700">Sortie enregistrée</span>
                <span class="bg-red-100 text-red-800 text-[9px] font-bold px-1.5 py-0.5 rounded uppercase">
                  {{ getMotifLabel(departSalarie.motif_sortie) }}
                </span>
              </div>
              <div class="space-y-1">
                <p><strong>Date de sortie :</strong> {{ departSalarie.date_sortie }}</p>
                <p v-if="departSalarie.dernier_jour_travaille"><strong>Dernier jour travaillé :</strong> {{ departSalarie.dernier_jour_travaille }}</p>
                <p><strong>Maintien affiliation prévoyance :</strong> {{ departSalarie.maintien_affiliation ? 'Oui' : 'Non' }}</p>
              </div>
            </div>

            <div class="flex flex-col sm:flex-row gap-2">
              <NuxtLink
                :to="`/dossiers/${dossierId}/etablissements/${etabId}/salaries/${salarieId}/contrats/${contratId}/depart`"
                class="flex-1 px-3 py-2 bg-green-600 hover:bg-green-700 text-white font-semibold rounded-lg text-xs text-center inline-flex items-center justify-center gap-1.5"
              >
                <Icon name="i-lucide-calculator" class="w-3.5 h-3.5" />
                Recalculer le solde de tout compte
              </NuxtLink>
              <NuxtLink
                :to="`/dossiers/${dossierId}/etablissements/${etabId}/salaries/${salarieId}/contrats/${contratId}/depart/print-stc`"
                class="flex-1 px-3 py-2 border border-slate-300 hover:bg-slate-50 text-slate-700 font-semibold rounded-lg text-xs text-center inline-flex items-center justify-center gap-1.5"
              >
                <Icon name="i-lucide-receipt" class="w-3.5 h-3.5" />
                Reçu détaillé
              </NuxtLink>
            </div>

            <!-- STC Form -->
            <div v-if="soldeToutCompte" class="space-y-3 pt-2 border-t border-slate-100">
              <h4 class="text-xs font-bold text-navy-900 uppercase tracking-wide">Indemnités de rupture (FCFA)</h4>
              
              <div class="space-y-2">
                <div>
                  <label class="block text-[10px] font-semibold text-slate-500 uppercase">Indemnité Congés Payés (brute)</label>
                  <InputText v-model.number="editIndemniteCongesPayes" type="number" step="0.01" class="mt-1 block w-full px-2 py-1 border border-slate-350 rounded-lg text-xs font-mono bg-white focus:outline-none focus:ring-1 focus:ring-green-500" />
                </div>
                <div>
                  <label class="block text-[10px] font-semibold text-slate-500 uppercase">Indemnité Licenciement / Rupture</label>
                  <InputText v-model.number="editIndemniteLicenciement" type="number" step="0.01" class="mt-1 block w-full px-2 py-1 border border-slate-350 rounded-lg text-xs font-mono bg-white focus:outline-none focus:ring-1 focus:ring-green-500" />
                </div>
                <div>
                  <label class="block text-[10px] font-semibold text-slate-500 uppercase">Indemnité de Préavis</label>
                  <InputText v-model.number="editIndemnitePreavis" type="number" step="0.01" class="mt-1 block w-full px-2 py-1 border border-slate-350 rounded-lg text-xs font-mono bg-white focus:outline-none focus:ring-1 focus:ring-green-500" />
                </div>
                <div>
                  <label class="block text-[10px] font-semibold text-slate-500 uppercase">Autre Indemnité</label>
                  <InputText v-model.number="editIndemniteAutre" type="number" step="0.01" class="mt-1 block w-full px-2 py-1 border border-slate-350 rounded-lg text-xs font-mono bg-white focus:outline-none focus:ring-1 focus:ring-green-500" />
                </div>
                <div class="bg-slate-50 border border-slate-200 rounded-lg p-2 flex justify-between items-center text-xs font-bold text-navy-900 font-mono">
                  <span>TOTAL STC :</span>
                  <span class="text-green-700 text-sm">{{ totalStc.toLocaleString('fr-FR') }} FCFA</span>
                </div>
                <div>
                  <label class="block text-[10px] font-semibold text-slate-500 uppercase">Notes / Commentaires</label>
                  <Textarea v-model="editStcCommentaire" rows="2" class="mt-1 block w-full px-2 py-1 border border-slate-350 rounded-lg text-xs bg-white focus:outline-none focus:ring-1 focus:ring-green-500" />
                </div>
              </div>

              <button 
                type="button"
                @click="handleSaveStc"
                :disabled="savingStc"
                class="w-full px-3 py-2 bg-green-600 hover:bg-green-700 text-white font-semibold rounded-lg text-xs transition-colors flex items-center justify-center gap-1.5 shadow-sm"
              >
                <Icon name="i-lucide-save" class="w-4 h-4" />
                Mettre à jour le STC
              </button>
            </div>

            <!-- Exit Documents print links -->
            <div class="space-y-2 pt-4 border-t border-slate-100">
              <h4 class="text-xs font-bold text-navy-900 uppercase tracking-wide">Documents de sortie</h4>
              
              <div class="grid grid-cols-1 gap-2">
                <a 
                  :href="`/dossiers/${dossierId}/etablissements/${etabId}/salaries/${salarieId}/contrats/${contratId}/depart/print-stc`" 
                  target="_blank"
                  class="px-3 py-2 border border-slate-250 hover:bg-slate-50 text-slate-700 font-semibold rounded-lg text-xs transition-colors flex items-center justify-between"
                >
                  <span class="flex items-center gap-1.5">
                    <Icon name="i-lucide-printer" class="w-4 h-4 text-navy-700" />
                    Reçu pour Solde de Tout Compte
                  </span>
                  <Icon name="i-lucide-external-link" class="w-3.5 h-3.5 text-slate-400" />
                </a>

                <a 
                  :href="`/dossiers/${dossierId}/etablissements/${etabId}/salaries/${salarieId}/contrats/${contratId}/depart/print-certificat`" 
                  target="_blank"
                  class="px-3 py-2 border border-slate-250 hover:bg-slate-50 text-slate-700 font-semibold rounded-lg text-xs transition-colors flex items-center justify-between"
                >
                  <span class="flex items-center gap-1.5">
                    <Icon name="i-lucide-file-text" class="w-4 h-4 text-navy-700" />
                    Certificat de travail
                  </span>
                  <Icon name="i-lucide-external-link" class="w-3.5 h-3.5 text-slate-400" />
                </a>

                <a 
                  :href="`/dossiers/${dossierId}/etablissements/${etabId}/salaries/${salarieId}/contrats/${contratId}/depart/print-attestation`" 
                  target="_blank"
                  class="px-3 py-2 border border-slate-250 hover:bg-slate-50 text-slate-700 font-semibold rounded-lg text-xs transition-colors flex items-center justify-between"
                >
                  <span class="flex items-center gap-1.5">
                    <Icon name="i-lucide-file-signature" class="w-4 h-4 text-navy-700" />
                    Attestation de travail
                  </span>
                  <Icon name="i-lucide-external-link" class="w-3.5 h-3.5 text-slate-400" />
                </a>
              </div>
            </div>

            <!-- Cancel -->
            <button 
              type="button"
              @click="handleCancelDepart"
              class="w-full px-3 py-1.5 border border-red-200 text-red-650 hover:bg-red-50 font-semibold rounded-lg text-xs transition-colors flex items-center justify-center gap-1"
            >
              <Icon name="i-lucide-x-circle" class="w-4 h-4" />
              Annuler la déclaration de sortie
            </button>
          </div>
        </div>
      </div>

    </div>

    <!-- Modal Calculer Bulletin -->
    <div v-if="showModal" class="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/50 backdrop-blur-sm">
      <div class="bg-white border border-slate-200 rounded-xl p-6 shadow-xl w-full max-w-md space-y-4">
        <div class="flex justify-between items-center border-b border-slate-100 pb-3">
          <h3 class="text-lg font-bold text-navy-900">Calculer un Bulletin</h3>
          <button @click="showModal = false" class="text-slate-400 hover:text-slate-600">
            <Icon name="i-lucide-x" class="w-5 h-5" />
          </button>
        </div>

        <form @submit.prevent="handleCalculateBulletin" class="space-y-4">
          <div class="grid grid-cols-2 gap-4">
            <div>
              <label class="block text-xs font-semibold uppercase tracking-wider text-slate-500">Mois</label>
              <Select
                v-model="calcMois"
                class="mt-1 block w-full text-sm"
                :options="[
                  ...Array.from({ length: 12 }, (_, i) => i + 1).map(m => ({ label: `${String(m).padStart(2, '0')}`, value: m }))
                ]"
                option-label="label"
                option-value="value"
              />
            </div>
            <div>
              <label class="block text-xs font-semibold uppercase tracking-wider text-slate-500">Année</label>
              <InputText v-model.number="calcAnnee" type="number" required class="mt-1 block w-full px-3 py-2 border border-slate-300 rounded-lg text-sm font-mono" />
            </div>
          </div>

          <div>
            <label class="block text-xs font-semibold uppercase tracking-wider text-slate-500">Acompte à déduire (FCFA)</label>
            <InputText v-model.number="calcAcompte" type="number" step="0.01" class="mt-1 block w-full px-3 py-2 border border-slate-300 rounded-lg text-sm font-mono" />
            <p class="text-[10px] text-slate-500 mt-1">Laissez vide pour garder l'acompte déjà saisi ; 0 l'efface. Les demandes d'acompte validées s'ajoutent automatiquement.</p>
          </div>

          <div>
            <label class="block text-xs font-semibold uppercase tracking-wider text-slate-500">Commentaire (Optionnel)</label>
            <Textarea v-model="calcCommentaire" rows="2" class="mt-1 block w-full px-3 py-2 border border-slate-300 rounded-lg text-sm" />
          </div>

          <div class="flex justify-end space-x-3 pt-3 border-t border-slate-100">
            <button type="button" @click="showModal = false" class="px-4 py-2 border border-slate-200 text-sm font-semibold rounded-lg hover:bg-slate-50 text-slate-700 transition-colors">
              Annuler
            </button>
            <button type="submit" :disabled="calcLoading" class="px-4 py-2 text-sm font-semibold bg-green-600 hover:bg-green-700 text-white rounded-lg shadow transition-colors flex items-center gap-1.5">
              <Icon v-if="calcLoading" name="i-lucide-loader-2" class="w-4 h-4 animate-spin" />
              Lancer le calcul
            </button>
          </div>
        </form>
      </div>
    </div>
    <!-- Modal Déclarer Départ Salarié -->
    <div v-if="showDepartModal" class="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/50 backdrop-blur-sm">
      <div class="bg-white border border-slate-200 rounded-xl p-6 shadow-xl w-full max-w-md space-y-4">
        <div class="flex justify-between items-center border-b border-slate-100 pb-3">
          <h3 class="text-lg font-bold text-navy-900">Déclarer le départ du salarié</h3>
          <button @click="showDepartModal = false" class="text-slate-400 hover:text-slate-600">
            <Icon name="i-lucide-x" class="w-5 h-5" />
          </button>
        </div>

        <form @submit.prevent="handleDeclareDepart" class="space-y-4">
          <div>
            <label class="block text-xs font-semibold uppercase tracking-wider text-slate-500">Date de sortie</label>
            <InputText v-model="departDateSortie" type="date" required class="mt-1 block w-full px-3 py-2 border border-slate-300 rounded-lg text-sm" />
          </div>

          <div>
            <label class="block text-xs font-semibold uppercase tracking-wider text-slate-500">Motif de la sortie</label>
            <Select
              v-model="departMotifSortie"
              class="mt-1 block w-full text-sm"
              :options="[
                { label: `Démission`, value: 10 },
                { label: `Licenciement`, value: 20 },
                { label: `Rupture conventionnelle`, value: 30 },
                { label: `Fin de CDD`, value: 40 },
                { label: `Retraite`, value: 50 },
                { label: `Décès`, value: 60 },
                { label: `Force majeure`, value: 70 },
                { label: `Autre motif`, value: 99 }
              ]"
              option-label="label"
              option-value="value"
            />
          </div>

          <div>
            <label class="block text-xs font-semibold uppercase tracking-wider text-slate-500">Dernier jour travaillé (Optionnel)</label>
            <InputText v-model="departDernierJourTravaille" type="date" class="mt-1 block w-full px-3 py-2 border border-slate-300 rounded-lg text-sm" />
          </div>

          <div class="flex items-center space-x-2 pt-1">
            <Checkbox v-model="departMaintienAffiliation" id="maintien_aff" binary />
            <label for="maintien_aff" class="text-xs text-slate-650">Maintien de l'affiliation prévoyance / santé</label>
          </div>

          <div>
            <label class="block text-xs font-semibold uppercase tracking-wider text-slate-500">Commentaire / Motif détaillé</label>
            <Textarea v-model="departCommentaire" rows="2" class="mt-1 block w-full px-3 py-2 border border-slate-300 rounded-lg text-sm" placeholder="Ex: rupture d'un commun accord..." />
          </div>

          <div class="flex justify-end space-x-3 pt-3 border-t border-slate-100">
            <button type="button" @click="showDepartModal = false" class="px-4 py-2 border border-slate-200 text-sm font-semibold rounded-lg hover:bg-slate-50 text-slate-700 transition-colors">
              Annuler
            </button>
            <button type="submit" class="px-4 py-2 text-sm font-semibold bg-red-600 hover:bg-red-700 text-white rounded-lg shadow transition-colors flex items-center gap-1.5">
              Déclarer le départ
            </button>
          </div>
        </form>
      </div>
    </div>
  </div>
</template>
