<script setup>
const route = useRoute()
const router = useRouter()
const { get, post, put, delete: apiDelete, extractFieldErrors } = useApi()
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

    // Départ et solde de tout compte : chargés par ContratDepart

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
        <ContratDepart
          :contrat="contrat"
          :contrat-id="contratId"
          :dossier-id="dossierId"
          :etab-id="etabId"
          :salarie-id="salarieId"
          @modifie="fetchContratDetails"
        />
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
  </div>
</template>
