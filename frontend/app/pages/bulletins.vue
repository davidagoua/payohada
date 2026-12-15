<script setup>
const route = useRoute()
const router = useRouter()
const { get, post, put, delete: apiDelete } = useApi()
const toast = useToast()

// Global State for breadcrumbs / context
const currentDossier = useState('current-dossier')

// Period & Dossier state
const selectedDossierId = ref(null)
const selectedMois = ref(new Date().getMonth() + 1)
const selectedAnnee = ref(new Date().getFullYear())

// Data states
const dossiers = ref([])
const contracts = ref([])
const bulletinsMap = ref({})
const salariesMap = ref({})
const recherche = ref('')

const getSalarieName = (salarieId) => {
  const salarie = salariesMap.value[salarieId]
  if (!salarie) return ''
  return `${salarie.nom.toUpperCase()} ${salarie.prenom}`
}

const contractsFiltres = computed(() => {
  const terme = normaliserRecherche(recherche.value).trim()
  if (!terme) return contracts.value
  return contracts.value.filter((contrat) =>
    [getSalarieName(contrat.salarie_id), contrat.matricule_salarie, contrat.numero_contrat]
      .some((valeur) => normaliserRecherche(valeur).includes(terme))
  )
})
const loadingDossiers = ref(true)
const loadingData = ref(false)

// Bulk processing states
const bulkProcessing = ref(false)
const bulkProgress = ref(0)
const bulkTotal = ref(0)
const lots = useLotsBulletins({ enCours: bulkProcessing, progression: bulkProgress, total: bulkTotal })

const selectedBulletins = ref([])

const allBulletinsSelected = computed({
  get: () => contractsFiltres.value.length > 0
    && contractsFiltres.value.every((contrat) => selectedBulletins.value.includes(contrat.id)),
  set: (val) => {
    if (val) {
      selectedBulletins.value = [...new Set([...selectedBulletins.value, ...contractsFiltres.value.map(c => c.id)])]
    } else {
      const ids = new Set(contractsFiltres.value.map(c => c.id))
      selectedBulletins.value = selectedBulletins.value.filter(id => !ids.has(id))
    }
  }
})

const handleCalculateSelected = async () => {
  const pending = selectedBulletins.value.filter(cId => !bulletinsMap.value[cId])
  if (pending.length === 0) {
    toast.add({
      title: 'Info',
      description: 'Tous les bulletins de la sélection sont déjà générés.',
      color: 'warning'
    })
    return
  }

  if (!confirm(`Générer les bulletins de paie pour les ${pending.length} salarié(s) sélectionnés en attente ?`)) return

  await lots.calculer(pending, Number(selectedMois.value), Number(selectedAnnee.value), 'Calcul groupé de la sélection')
  selectedBulletins.value = []
  await fetchDossierData()
}

const handleValidateSelected = async () => {
  const drafts = selectedBulletins.value
    .map(cId => bulletinsMap.value[cId])
    .filter(b => b && b.statut !== 'valide')

  if (drafts.length === 0) {
    toast.add({
      title: 'Info',
      description: 'Aucun bulletin en brouillon sélectionné à valider.',
      color: 'warning'
    })
    return
  }

  if (!confirm(`Valider définitivement les ${drafts.length} bulletin(s) sélectionnés en brouillon ?`)) return

  bulkProcessing.value = true
  bulkProgress.value = 0
  bulkTotal.value = drafts.length

  let successCount = 0
  for (let i = 0; i < drafts.length; i++) {
    const b = drafts[i]
    try {
      await put(`/bulletins/${b.id}/valider`)
      successCount++
    } catch (e) {
      console.error(`Error validating bulletin ${b.id}:`, e)
    }
    bulkProgress.value = i + 1
  }

  bulkProcessing.value = false
  toast.add({
    title: 'Validation terminée',
    description: `${successCount} bulletin(s) validé(s) définitivement.`,
    color: 'success'
  })
  selectedBulletins.value = []
  await fetchDossierData()
}

// Fetch all available dossiers
const fetchDossiers = async () => {
  loadingDossiers.value = true
  try {
    const data = await get('/dossiers')
    dossiers.value = data || []

    // Set initial selected dossier
    if (currentDossier.value) {
      selectedDossierId.value = currentDossier.value.id
    } else if (dossiers.value.length > 0) {
      // Default to first if none in state
      selectedDossierId.value = dossiers.value[0].id
      currentDossier.value = dossiers.value[0]
    }
  } catch (e) {
    console.error("Error loading dossiers:", e)
  } finally {
    loadingDossiers.value = false
  }
}

// Fetch contracts and bulletins for the selected dossier and period
const fetchDossierData = async () => {
  if (!selectedDossierId.value) return

  loadingData.value = true
  try {
    // Sync currentDossier state with selection
    const activeDossier = dossiers.value.find(d => d.id === Number(selectedDossierId.value))
    if (activeDossier) {
      currentDossier.value = activeDossier
    }

    // 1. Fetch contracts of this dossier
    const cts = await get(`/dossiers/${selectedDossierId.value}/contrats`)
    contracts.value = cts || []

    // Noms des salariés : nécessaires à l'affichage et à la recherche par nom.
    salariesMap.value = {}
    const etablissementIds = [...new Set(contracts.value.map(c => c.etablissement_id))]
    const listesSalaries = await Promise.all(
      etablissementIds.map(async (etablissementId) => {
        try {
          return await get(`/etablissements/${etablissementId}/salaries`)
        } catch (e) {
          console.error(`Salariés de l'établissement ${etablissementId} indisponibles :`, e)
          return []
        }
      })
    )
    const mapSalaries = {}
    listesSalaries.flat().forEach((salarie) => {
      mapSalaries[salarie.id] = salarie
    })
    salariesMap.value = mapSalaries

    // 2. Fetch all generated bulletins of this dossier for the selected period
    const bList = await get(`/dossiers/${selectedDossierId.value}/bulletins`, {
      query: {
        mois: selectedMois.value,
        annee: selectedAnnee.value
      }
    })

    // Map bulletins by contract_id
    const map = {}
    if (bList) {
      bList.forEach(b => {
        map[b.contrat_id] = b
      })
    }
    bulletinsMap.value = map
  } catch (e) {
    console.error("Error loading payroll data:", e)
  } finally {
    loadingData.value = false
  }
}

// Watch selected dossier or period to load data
watch([selectedDossierId, selectedMois, selectedAnnee], async () => {
  await fetchDossierData()
})

// Quick switcher to set dossier
const handleSelectDossier = (dId) => {
  selectedDossierId.value = dId
}

// Calculate single payslip (can also recalculate)
const handleCalculateSingle = async (contratId) => {
  try {
    const payload = {
      contrat_id: contratId,
      mois: Number(selectedMois.value),
      annee: Number(selectedAnnee.value),
      acompte: 0.0,
      commentaire: "Généré depuis la gestion globale des bulletins"
    }
    const res = await post('/bulletins/calculer', payload)
    if (res) {
      toast.add({
        title: 'Bulletin calculé',
        description: `Le bulletin a été généré avec succès.`,
        color: 'success'
      })
      await fetchDossierData()
    }
  } catch (e) {
    console.error(e)
  }
}

// Validate single draft payslip
const handleValidateSingle = async (bulletinId) => {
  if (!confirm('Êtes-vous sûr de vouloir valider définitivement ce bulletin ? Il ne pourra plus être modifié ni supprimé.')) return
  try {
    const res = await put(`/bulletins/${bulletinId}/valider`)
    if (res) {
      toast.add({
        title: 'Bulletin Validé',
        description: 'Le bulletin a été validé définitivement.',
        color: 'success'
      })
      await fetchDossierData()
    }
  } catch (e) {
    console.error(e)
  }
}

// Delete single draft payslip
const handleDeleteSingle = async (bulletinId) => {
  if (!confirm('Supprimer définitivement ce bulletin de paie ?')) return
  try {
    await apiDelete(`/bulletins/${bulletinId}`)
    toast.add({
      title: 'Bulletin Supprimé',
      description: 'Le bulletin de salaire a été supprimé.',
      color: 'success'
    })
    await fetchDossierData()
  } catch (e) {
    console.error(e)
  }
}

// Calculate all missing bulletins in bulk
const handleCalculateAll = async () => {
  const pending = contracts.value.filter(c => !bulletinsMap.value[c.id])
  if (pending.length === 0) {
    toast.add({
      title: 'Info',
      description: 'Tous les bulletins sont déjà générés pour cette période.',
      color: 'warning'
    })
    return
  }

  if (!confirm(`Générer les bulletins de paie pour les ${pending.length} salarié(s) en attente ?`)) return

  await lots.calculer(pending.map(c => c.id), Number(selectedMois.value), Number(selectedAnnee.value), 'Calcul groupé automatique')
  await fetchDossierData()
}

// Validate all draft bulletins in bulk
const handleValidateAll = async () => {
  const drafts = Object.values(bulletinsMap.value).filter(b => b.statut !== 'valide')
  if (drafts.length === 0) {
    toast.add({
      title: 'Info',
      description: 'Aucun bulletin en brouillon à valider.',
      color: 'warning'
    })
    return
  }

  if (!confirm(`Valider définitivement les ${drafts.length} bulletin(s) en brouillon pour la période ?`)) return

  bulkProcessing.value = true
  bulkProgress.value = 0
  bulkTotal.value = drafts.length

  let successCount = 0
  for (let i = 0; i < drafts.length; i++) {
    const b = drafts[i]
    try {
      await put(`/bulletins/${b.id}/valider`)
      successCount++
    } catch (e) {
      console.error(`Error validating bulletin ${b.id}:`, e)
    }
    bulkProgress.value = i + 1
  }

  bulkProcessing.value = false
  toast.add({
    title: 'Validation terminée',
    description: `${successCount} bulletin(s) validé(s) définitivement.`,
    color: 'success'
  })
  await fetchDossierData()
}

// Total Stats Calculators
const stats = computed(() => {
  const generatedBulletins = Object.values(bulletinsMap.value)
  let masseBrut = 0
  let masseNet = 0

  generatedBulletins.forEach(b => {
    masseBrut += b.salaire_brut || 0
    masseNet += b.net_a_payer || 0
  })

  return {
    totalEmployees: contracts.value.length,
    generatedCount: generatedBulletins.length,
    pendingCount: contracts.value.length - generatedBulletins.length,
    masseBrut,
    masseNet
  }
})

// Saisie des variables (heures sup., absences, primes, acompte)
const modalesVariables = ref(null)



onMounted(async () => {
  await fetchDossiers()
  if (selectedDossierId.value) {
    await fetchDossierData()
  }
})
</script>

<template>
  <div class="space-y-6">

    <!-- Top Action / Title Header -->
    <div class="bg-white border-2 border-slate-200 p-6 shadow-flat flex flex-col md:flex-row justify-between items-start md:items-center gap-4 border-t-4 border-t-navy-900">
      <div class="flex items-center space-x-4">
        <div class="w-12 h-12 bg-navy-50 text-navy-700 flex items-center justify-center font-bold text-xl border border-navy-200">
          <Icon name="i-lucide-files" class="w-6 h-6" />
        </div>
        <div>
          <h1 class="text-2xl font-bold text-navy-900 leading-tight">Gestion Administrative des Bulletins</h1>
          <p class="text-xs text-slate-500 mt-1">
            Gérez la paie, calculez et validez les bulletins de vos salariés par période.
          </p>
        </div>
      </div>

      <!-- Action buttons for selected dossier -->
      <div v-if="selectedDossierId && contracts.length > 0" class="flex flex-wrap gap-3 w-full md:w-auto justify-end">
        <button
          @click="handleValidateAll"
          :disabled="loadingData || bulkProcessing || stats.generatedCount === 0"
          class="px-4 py-2 border-2 border-slate-200 text-xs font-bold uppercase tracking-wider hover:bg-slate-50 text-slate-700 transition-all flex items-center gap-1.5 disabled:opacity-50 cursor-pointer shadow-flat-hover shadow-flat-active"
        >
          <Icon name="i-lucide-check-circle-2" class="w-4 h-4 text-green-600" />
          Valider la période
        </button>
        <button
          @click="handleCalculateAll"
          :disabled="loadingData || bulkProcessing || stats.pendingCount === 0"
          class="px-4 py-2 bg-green-600 hover:bg-green-700 text-white text-xs font-bold uppercase tracking-wider shadow-flat transition-all flex items-center gap-1.5 disabled:opacity-50 cursor-pointer shadow-flat-hover shadow-flat-active"
        >
          <Icon name="i-lucide-calculator" class="w-4 h-4" />
          Calculer les bulletins
        </button>
      </div>
    </div>

    <!-- Main Filter Bar -->
    <div class="bg-white border-2 border-slate-200 p-4 shadow-flat flex flex-col md:flex-row items-center gap-4">
      <div class="flex flex-col sm:flex-row items-center gap-3 w-full md:w-auto">
        <span class="text-xs font-bold uppercase tracking-wider text-slate-400 shrink-0">Entreprise :</span>
        <Select
          v-model="selectedDossierId"
          :disabled="loadingDossiers"
          class="block w-full sm:w-64 text-sm"
          :options="dossiers.length === 0
            ? [{ label: 'Aucune entreprise disponible', value: '' }]
            : dossiers.map(d => ({ label: `${d.nom_dossier} (${d.code})`, value: d.id }))"
          option-label="label"
          option-value="value"
        />
      </div>

      <div class="flex flex-col sm:flex-row items-center gap-3 w-full md:w-auto md:ml-4">
        <span class="text-xs font-bold uppercase tracking-wider text-slate-400 shrink-0">Période :</span>
        <div class="flex space-x-3 w-full sm:w-auto">
          <Select
            v-model="selectedMois"
            class="block w-full sm:w-40 text-sm"
            :options="[
              ...Array.from({ length: 12 }, (_, i) => i + 1).map(m => ({ label: `${getPeriodLabel(m, 2026).split(' ')[0]}`, value: m }))
            ]"
            option-label="label"
            option-value="value"
          />
          <InputText
            v-model.number="selectedAnnee"
            type="number"
            placeholder="Année"
            class="block w-full sm:w-28 px-3 py-2 border border-slate-300 rounded-lg text-sm font-mono"
          />
        </div>
      </div>

    </div>


    <!-- ═══ Import/Export Excel QPXL1501 ═══ -->
    <BulletinVariablesExcel
      v-if="selectedDossierId"
      :dossier-id="selectedDossierId"
      :dossier-code="dossiers.find(d => d.id === Number(selectedDossierId))?.code || ''"
      :mois="selectedMois"
      :annee="selectedAnnee"
      @importe="fetchDossierData"
    />

    <!-- Progress bar for bulk actions -->
    <div v-if="bulkProcessing" class="bg-white border border-slate-200 rounded-xl p-4 shadow-sm space-y-2">
      <div class="flex justify-between text-xs font-semibold text-slate-700">
        <span>Traitement groupé des fiches de paye...</span>
        <span>{{ bulkProgress }} / {{ bulkTotal }} ({{ Math.round((bulkProgress / bulkTotal) * 100) }}%)</span>
      </div>
      <div class="w-full bg-slate-100 h-2 rounded-full overflow-hidden">
        <div class="bg-green-600 h-full transition-all duration-300" :style="{ width: `${(bulkProgress / bulkTotal) * 100}%` }"></div>
      </div>
    </div>

    <!-- LOADING / INITIAL STATES -->
    <div v-if="loadingDossiers" class="flex flex-col items-center justify-center py-20 space-y-4">
      <Icon name="i-lucide-loader-2" class="w-8 h-8 animate-spin text-green-600" />
      <span class="text-sm text-slate-500 font-medium">Chargement des dossiers d'entreprises...</span>
    </div>

    <!-- NO DOSSIER STATE -->
    <div v-else-if="dossiers.length === 0" class="bg-white border border-dashed border-slate-300 rounded-xl p-12 text-center max-w-xl mx-auto space-y-4 shadow-sm">
      <div class="w-12 h-12 bg-navy-50 rounded-lg flex items-center justify-center text-navy-700 mx-auto">
        <Icon name="i-lucide-folder-open" class="w-6 h-6" />
      </div>
      <h3 class="font-bold text-navy-900 text-lg">Aucune entreprise trouvée</h3>
      <p class="text-sm text-slate-500">
        Vous devez d'abord créer un dossier d'entreprise avant de pouvoir gérer et générer des bulletins de paie.
      </p>
      <NuxtLink
        to="/dossiers"
        class="px-4 py-2 bg-green-600 hover:bg-green-700 text-white font-semibold rounded-lg text-sm transition-colors inline-flex items-center space-x-2 shadow"
      >
        <Icon name="i-lucide-folder-plus" class="w-4 h-4" />
        <span>Créer un dossier</span>
      </NuxtLink>
    </div>

    <!-- ENTERPRISE DETAILS DASHBOARD -->
    <div v-else-if="selectedDossierId" class="space-y-6">

      <!-- Statistics Cards Row -->
      <BulletinStatistiques :contracts="contracts" :bulletins-map="bulletinsMap" />

      <!-- Bulk Actions Bar -->
      <div v-if="selectedBulletins.length > 0" class="bg-white border border-slate-200 rounded-xl p-4 shadow-sm flex flex-col sm:flex-row justify-between items-center gap-3 text-xs transition-all mb-4">
        <div class="font-bold text-slate-700">
          {{ selectedBulletins.length }} bulletin(s) sélectionné(s)
        </div>
        <div class="flex flex-wrap gap-2 justify-end w-full sm:w-auto">
          <button
            @click="handleCalculateSelected"
            class="px-3 py-1.5 bg-green-600 hover:bg-green-700 text-white font-semibold rounded-lg transition-colors flex items-center gap-1 cursor-pointer"
          >
            <Icon name="i-lucide-calculator" class="w-3.5 h-3.5" />
            Calculer la sélection
          </button>
          <button
            @click="handleValidateSelected"
            class="px-3 py-1.5 bg-yellow-500 hover:bg-yellow-650 text-slate-900 font-semibold rounded-lg transition-colors flex items-center gap-1 cursor-pointer"
          >
            <Icon name="i-lucide-check-circle-2" class="w-3.5 h-3.5" />
            Valider la sélection
          </button>
          <AppMenu :items="modalesVariables?.menuSaisieGroupee(selectedBulletins) ?? []">
            <button
              class="px-3 py-1.5 bg-navy-800 hover:bg-navy-700 text-white font-semibold rounded-lg transition-colors flex items-center gap-1 cursor-pointer"
            >
              <Icon name="i-lucide-list-plus" class="w-3.5 h-3.5" />
              Saisies
              <Icon name="i-lucide-chevron-down" class="w-3.5 h-3.5" />
            </button>
          </AppMenu>
        </div>
      </div>

      <!-- Employees & Bulletins List Table Card -->
      <div class="bg-white border-2 border-slate-200 shadow-flat overflow-hidden border-t-4 border-t-navy-900">
        <!-- Recherche : sous les statistiques, juste au-dessus de l'en-tête du tableau -->
        <div v-if="!loadingData && contracts.length > 0" class="px-5 py-4 border-b border-slate-200 flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3">
          <div class="relative w-full sm:w-96">
            <Icon name="i-lucide-search" class="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-slate-400 pointer-events-none" />
            <InputText
              v-model="recherche"
              type="search"
              placeholder="Rechercher par nom ou matricule…"
              class="w-full pl-9 pr-3 py-2 border border-slate-300 rounded-lg text-sm bg-white focus:outline-none focus:ring-2 focus:ring-green-500"
            />
          </div>
          <span class="text-xs text-slate-500 whitespace-nowrap">
            {{ contractsFiltres.length }} / {{ contracts.length }} salarié(s)
          </span>
        </div>

        <div v-if="loadingData" class="flex flex-col items-center justify-center py-20 space-y-4">
          <Icon name="i-lucide-loader-2" class="w-8 h-8 animate-spin text-green-600" />
          <span class="text-sm text-slate-500 font-medium">Chargement des fiches de paye...</span>
        </div>

        <div v-else-if="contracts.length === 0" class="text-center py-16 px-4 bg-white space-y-3">
          <div class="w-10 h-10 bg-slate-100 text-slate-400 rounded-full flex items-center justify-center mx-auto">
            <Icon name="i-lucide-user-x" class="w-5 h-5" />
          </div>
          <h4 class="font-bold text-navy-900">Aucun salarié avec contrat actif</h4>
          <p class="text-xs text-slate-500 max-w-sm mx-auto">
            Afin de calculer la paie, vous devez d'abord ajouter des salariés et créer des contrats de travail actifs dans cette entreprise.
          </p>
          <NuxtLink
            :to="`/dossiers/${selectedDossierId}`"
            class="px-3.5 py-1.5 border border-slate-200 hover:bg-slate-50 text-slate-700 text-xs font-semibold rounded-lg transition-colors inline-flex items-center gap-1.5"
          >
            Aller au Dossier Client
          </NuxtLink>
        </div>

        <div v-else-if="contractsFiltres.length === 0" class="text-center py-16 px-4 bg-white space-y-2">
          <Icon name="i-lucide-search-x" class="w-6 h-6 text-slate-400 mx-auto" />
          <h4 class="font-bold text-navy-900">Aucun salarié ne correspond à la recherche</h4>
          <p class="text-xs text-slate-500">Recherche : « {{ recherche }} »</p>
        </div>

        <div v-else class="overflow-x-auto">
          <DataTable
            :pt="{ thead: { class: 'bg-slate-50 text-slate-500 font-semibold uppercase tracking-wider text-[11px]' }, tbody: { class: 'bg-white' } }"
            class="min-w-full divide-y divide-slate-200 text-sm"
            :value="contractsFiltres"
            data-key="id"
            row-hover
          >
            <Column header-class="px-4 py-3 text-left w-10" body-class="px-4 py-4">
              <template #header>
                <Checkbox v-model="allBulletinsSelected" binary />
              </template>
              <template #body="{ data: c }">
                <div @click.stop>
                  <Checkbox :value="c.id" v-model="selectedBulletins" />
                </div>
              </template>
            </Column>
            <Column header="Employé" header-class="px-6 py-3 text-left" body-class="px-6 py-4">
              <template #body="{ data: c }">
                <div class="flex items-center space-x-3">
                  <div class="w-8 h-8 bg-navy-50 text-navy-700 rounded-full flex items-center justify-center font-bold text-xs border border-navy-200">
                    {{ c.matricule_salarie.substring(c.matricule_salarie.lastIndexOf('-') + 1) || 'EMP' }}
                  </div>
                  <div>
                    <span class="block font-bold text-slate-900 leading-tight">
                      {{ getSalarieName(c.salarie_id) || c.matricule_salarie }}
                    </span>
                    <span class="text-xs text-slate-500 font-mono">
                      {{ c.matricule_salarie }}
                      <span class="font-sans"> · {{ c.unite_temps === 'Jours' ? 'Journalier (Jours)' : 'Horaire (Heures)' }}</span>
                    </span>
                  </div>
                </div>
              </template>
            </Column>
            <Column header="Poste / Contrat" header-class="px-6 py-3 text-left" body-class="px-6 py-4">
              <template #body="{ data: c }">
                <span class="block font-medium text-slate-800 leading-tight">
                  {{ c.emploi || 'Poste non renseigné' }}
                </span>
                <span class="text-[10px] font-mono text-slate-450">
                  Contrat N° {{ c.numero_contrat }}
                </span>
              </template>
            </Column>
            <Column header="Établissement" header-class="px-6 py-3 text-left" body-class="px-6 py-4">
              <template #body="{ data: c }">
                <div class="flex items-center space-x-1.5">
                  <Icon name="i-lucide-building" class="w-3.5 h-3.5 text-slate-400" />
                  <span class="font-mono text-xs font-semibold text-slate-650 bg-slate-100 px-1.5 py-0.5 rounded">
                    {{ c.code_etablissement || 'NA' }}
                  </span>
                </div>
              </template>
            </Column>
            <Column header="Statut Bulletin" header-class="px-6 py-3 text-left" body-class="px-6 py-4">
              <template #body="{ data: c }">
                <span
                  v-if="bulletinsMap[c.id]"
                  :class="[
                    bulletinsMap[c.id].statut === 'valide'
                      ? 'bg-green-50 text-green-700 border-green-200'
                      : 'bg-yellow-50 text-yellow-700 border-yellow-200',
                    'px-2.5 py-0.5 rounded text-[10px] uppercase font-bold border inline-block tracking-wider'
                  ]"
                >
                  {{ bulletinsMap[c.id].statut }}
                </span>
                <span
                  v-else
                  class="bg-navy-50 text-navy-700 border-navy-200 px-2.5 py-0.5 rounded text-[10px] uppercase font-bold border inline-block tracking-wider"
                >
                  Non calculé
                </span>
              </template>
            </Column>
            <Column header="Salaire Brut" header-class="px-6 py-3 text-right" body-class="px-6 py-4 text-right font-mono text-slate-600">
              <template #body="{ data: c }">
                {{ bulletinsMap[c.id] ? formatXOF(bulletinsMap[c.id].salaire_brut) : '-' }}
              </template>
            </Column>
            <Column header="Net à Payer" header-class="px-6 py-3 text-right" body-class="px-6 py-4 text-right font-mono font-bold text-slate-900">
              <template #body="{ data: c }">
                {{ bulletinsMap[c.id] ? formatXOF(bulletinsMap[c.id].net_a_payer) : '-' }}
              </template>
            </Column>
            <Column header-class="relative px-6 py-3" body-class="px-6 py-4 text-right">
              <template #header>
                <span class="sr-only">Actions</span>
              </template>
              <template #body="{ data: c }">
                <div class="flex justify-end items-center space-x-2">

                  <!-- If payslip is generated -->
                  <template v-if="bulletinsMap[c.id]">

                    <!-- View Link -->
                    <NuxtLink
                      :to="`/dossiers/${selectedDossierId}/etablissements/${c.etablissement_id}/salaries/${c.salarie_id}/contrats/${c.id}/bulletins/${bulletinsMap[c.id].id}`"
                      class="px-2.5 py-1.5 border border-slate-200 hover:bg-slate-50 text-slate-700 rounded-lg text-xs font-bold transition-colors flex items-center gap-1 uppercase tracking-wider"
                    >
                      <Icon name="i-lucide-eye" class="w-3.5 h-3.5" />
                      Voir
                    </NuxtLink>

                    <!-- Recalculate (recalculate is just running compute again) -->
                    <button
                      v-if="bulletinsMap[c.id].statut !== 'valide'"
                      @click="handleCalculateSingle(c.id)"
                      class="px-2.5 py-1.5 border border-slate-200 hover:bg-slate-50 text-slate-750 transition-colors rounded-lg text-xs font-bold flex items-center gap-1 uppercase tracking-wider cursor-pointer"
                      title="Recalculer le bulletin"
                    >
                      <Icon name="i-lucide-refresh-cw" class="w-3.5 h-3.5 text-green-600" />
                      Recalculer
                    </button>

                    <!-- Validate (if draft) -->
                    <button
                      v-if="bulletinsMap[c.id].statut !== 'valide'"
                      @click="handleValidateSingle(bulletinsMap[c.id].id)"
                      class="px-2.5 py-1.5 border border-yellow-250 bg-yellow-50 hover:bg-yellow-100 text-yellow-750 transition-colors rounded-lg text-xs font-bold flex items-center gap-1 uppercase tracking-wider cursor-pointer"
                      title="Valider définitivement"
                    >
                      <Icon name="i-lucide-check-circle" class="w-3.5 h-3.5 text-yellow-600" />
                      Valider
                    </button>

                    <!-- Dropdown quick entries -->
                    <AppMenu
                      v-if="bulletinsMap[c.id].statut !== 'valide'"
                      :items="[[
                        {
                          label: 'Ajouter une prime',
                          icon: 'i-lucide-gift',
                          onSelect: () => modalesVariables?.openPrimeModal(c.id)
                        },
                        {
                          label: 'Déclarer une absence',
                          icon: 'i-lucide-calendar-x',
                          onSelect: () => modalesVariables?.openAbsModal(c.id)
                        },
                        {
                          label: 'Ajouter des heures sup',
                          icon: 'i-lucide-clock',
                          onSelect: () => modalesVariables?.openHsModal(c.id)
                        },
                        {
                          label: 'Saisir un acompte',
                          icon: 'i-lucide-banknote',
                          onSelect: () => modalesVariables?.openAcompteModal(c.id)
                        }
                      ]]"
                    >
                      <button
                        class="px-2.5 py-1.5 border border-slate-200 hover:bg-slate-50 text-slate-700 rounded-lg text-xs font-bold transition-colors flex items-center gap-1 uppercase tracking-wider cursor-pointer"
                      >
                        Saisies
                        <Icon name="i-lucide-chevron-down" class="w-3.5 h-3.5" />
                      </button>
                    </AppMenu>

                    <!-- Delete (if draft) -->
                    <button
                      v-if="bulletinsMap[c.id].statut !== 'valide'"
                      @click="handleDeleteSingle(bulletinsMap[c.id].id)"
                      class="px-2.5 py-1.5 border border-red-200 bg-red-50 hover:bg-red-100 text-red-650 transition-colors rounded-lg cursor-pointer flex items-center justify-center"
                      title="Supprimer"
                    >
                      <Icon name="i-lucide-trash-2" class="w-4 h-4" />
                    </button>

                  </template>

                  <!-- If not generated yet -->
                  <button
                    v-else
                    @click="handleCalculateSingle(c.id)"
                    class="px-2.5 py-1.5 bg-green-600 hover:bg-green-700 text-white rounded-lg text-xs font-bold transition-colors flex items-center gap-1 shadow-flat uppercase tracking-wider cursor-pointer"
                  >
                    <Icon name="i-lucide-calculator" class="w-3.5 h-3.5" />
                    Calculer
                  </button>

                </div>
              </template>
            </Column>
          </DataTable>
        </div>
      </div>

    </div>

    <BulletinVariablesModales
      ref="modalesVariables"
      :bulletins-map="bulletinsMap"
      :mois="selectedMois"
      :annee="selectedAnnee"
      @recalcule="fetchDossierData"
    />


  </div>
</template>

<style scoped>
.select {
  appearance: none;
  background-image: url("data:image/svg+xml;charset=utf-8,%3Csvg xmlns='http://www.w3.org/2000/svg' fill='none' viewBox='0 0 20 20'%3E%3Cpath stroke='%236B7280' stroke-linecap='round' stroke-linejoin='round' stroke-width='1.5' d='m6 8 4 4 4-4'/%3E%3C/svg%3E");
  background-position: right 0.5rem center;
  background-repeat: no-repeat;
  background-size: 1.25em 1.25em;
  padding-right: 2.5rem;
}
</style>
