<script setup>
const { get, post, put, delete: apiDelete } = useApi()
const toast = useToast()
const { user } = useSupabase()

// Les référentiels globaux sont consultables par le cabinet ; leur écriture
// reste réservée à l'administrateur plateforme (l'API le vérifie aussi).
const estAdminPlateforme = computed(() => !!user.value?.is_admin)

definePageMeta({
  layout: 'default'
})

const planItems = ref([])
const loading = ref(false)
const countryFilter = ref('CI')

const showModal = ref(false)
const isEditing = ref(false)
const currentId = ref(null)

const form = ref({
  type: 'B',
  code: '',
  libelle: '',
  mode_calcul: 'Sémi-auto',
  sens: 'Gain',
  masque_si_nul: false,
  imprimable: true,
  compte_debit: '',
  compte_credit: '',
  regime_its: 'IMPOSABLE',
  regime_cnps: 'SOUMIS',
  franchise_cnps_heures: null,
  franchise_cnps_par_unite: false,
  pays: 'CI',
  est_actif: true
})

const fetchPlanItems = async () => {
  loading.value = true
  try {
    const res = await get(`/plan-paie?pays=${countryFilter.value}`)
    planItems.value = res || []
  } catch (e) {
    console.error('Error fetching plan items:', e)
  } finally {
    loading.value = false
  }
}

const openCreateModal = () => {
  isEditing.value = false
  currentId.value = null
  form.value = {
    type: 'B',
    code: '',
    libelle: '',
    mode_calcul: 'Sémi-auto',
    sens: 'Gain',
    masque_si_nul: false,
    imprimable: true,
    compte_debit: '',
    compte_credit: '',
    regime_its: 'IMPOSABLE',
    regime_cnps: 'SOUMIS',
    franchise_cnps_heures: null,
    franchise_cnps_par_unite: false,
    pays: countryFilter.value || 'CI',
    est_actif: true
  }
  showModal.value = true
}

const openEditModal = (item) => {
  isEditing.value = true
  currentId.value = item.id
  form.value = {
    ...item,
    regime_its: item.regime_its || 'IMPOSABLE',
    regime_cnps: item.regime_cnps || 'SOUMIS'
  }
  showModal.value = true
}

const handleSubmit = async () => {
  const avecFranchise = form.value.type === 'B' && form.value.regime_cnps === 'FRANCHISE'
  if (avecFranchise && !(Number(form.value.franchise_cnps_heures) > 0)) {
    toast.add({ title: 'Validation', description: 'Indiquez la franchise CNPS en nombre de SMIG horaires.', color: 'warning' })
    return
  }
  form.value.franchise_cnps_heures = avecFranchise ? Number(form.value.franchise_cnps_heures) : null
  if (!avecFranchise) form.value.franchise_cnps_par_unite = false
  try {
    if (isEditing.value) {
      await put(`/plan-paie/${currentId.value}`, form.value)
      toast.add({ title: 'Succès', description: 'Poste de paie mis à jour avec succès.', color: 'success' })
    } else {
      await post('/plan-paie', form.value)
      toast.add({ title: 'Succès', description: 'Poste de paie créé avec succès.', color: 'success' })
    }
    showModal.value = false
    fetchPlanItems()
  } catch (e) {
    console.error('Error submitting form:', e)
  }
}

const handleDelete = async (id) => {
  if (!confirm('Êtes-vous sûr de vouloir supprimer ce poste de paie ?')) return
  try {
    await apiDelete(`/plan-paie/${id}`)
    toast.add({ title: 'Succès', description: 'Poste de paie supprimé avec succès.', color: 'success' })
    fetchPlanItems()
  } catch (e) {
    console.error('Error deleting plan item:', e)
  }
}

const getPosteTypeLabel = (type) => {
  const types = {
    'B': 'Brut',
    'I': 'Impôt/Cotisation',
    'NS': 'Non-Salarial',
    'C': 'Patronal',
    'A': 'Avantage'
  }
  return types[type] || type
}

onMounted(() => {
  fetchPlanItems()
})
</script>

<template>
  <div class="space-y-6">
    <!-- Header Page -->
    <div class="bg-white border border-slate-200 rounded-xl p-6 shadow-sm flex flex-col md:flex-row justify-between items-start md:items-center gap-4">
      <div class="flex items-center space-x-4">
        <div class="w-12 h-12 bg-navy-50 text-navy-700 rounded-lg flex items-center justify-center font-bold text-xl border border-navy-200">
          <Icon name="i-lucide-book-open" class="w-6 h-6" />
        </div>
        <div>
          <h1 class="text-2xl font-bold text-navy-900 leading-tight">Plan Comptable de Paie</h1>
          <p class="text-xs text-slate-500 mt-1">Gérez le plan des rubriques, leurs règles et leur imputation comptable.</p>
        </div>
      </div>
      
      <button
        v-if="estAdminPlateforme"
        @click="openCreateModal"
        class="w-full md:w-auto px-4 py-2 bg-green-600 hover:bg-green-700 text-white font-semibold rounded-lg shadow-sm transition-colors flex items-center justify-center gap-2"
      >
        <Icon name="i-lucide-plus" class="w-4 h-4" />
        <span>Nouveau Poste de Paie</span>
      </button>
    </div>

    <AdminNav />

    <!-- Lecture seule pour le cabinet : l'écriture est réservée à la plateforme -->
    <div
      v-if="!estAdminPlateforme"
      class="bg-slate-50 border border-slate-200 rounded-xl p-4 text-xs text-slate-600 flex items-start gap-2"
    >
      <Icon name="i-lucide-eye" class="w-4 h-4 mt-0.5 text-slate-500 shrink-0" />
      <p>
        <span class="font-bold text-navy-900">Consultation seule.</span>
        Le plan comptable de paie est commun à la plateforme ; sa modification est
        réservée à l'administrateur plateforme.
      </p>
    </div>

    <!-- Filters Section -->
    <div class="bg-white border border-slate-200 rounded-xl p-4 shadow-sm flex flex-col sm:flex-row justify-between items-start sm:items-center gap-4">
      <div class="flex items-center space-x-2">
        <label class="text-xs font-bold text-slate-500 uppercase tracking-wider">Filtrer par Pays :</label>
        <Select
          v-model="countryFilter"
          @change="fetchPlanItems"
          class="block w-40 text-sm"
          :options="[
            { label: `Côte d'Ivoire (CI)`, value: 'CI' },
            { label: `Sénégal (SN)`, value: 'SN' },
            { label: `Burkina Faso (BF)`, value: 'BF' },
            { label: `Mali (ML)`, value: 'ML' }
          ]"
          option-label="label"
          option-value="value"
        />
      </div>
      
      <div class="text-xs text-slate-450 italic">
        Le paramétrage du plan de paie détermine l'ordre, l'imprimabilité et la comptabilisation des bulletins de salaire.
      </div>
    </div>

    <!-- Content Table -->
    <div class="bg-white border border-slate-200 rounded-xl shadow-sm overflow-hidden">
      <div v-if="loading" class="p-16 text-center space-y-4 flex flex-col items-center justify-center">
        <Icon name="i-lucide-loader-2" class="w-8 h-8 animate-spin text-green-600" />
        <span class="text-sm font-semibold text-slate-650">Chargement du plan de paie...</span>
      </div>
      
      <div v-else-if="planItems.length === 0" class="p-16 text-center text-slate-500 italic text-sm">
        Aucun poste de paie configuré pour ce pays.<template v-if="estAdminPlateforme"> Cliquez sur "Nouveau Poste" pour commencer.</template>
      </div>

      <div v-else class="overflow-x-auto">
        <DataTable
          :pt="{ thead: { class: 'bg-slate-50 text-slate-600 font-bold text-xs uppercase tracking-wider' }, tbody: { class: 'text-slate-700' } }"
          class="min-w-full divide-y divide-slate-200 text-sm"
          :value="planItems"
          data-key="id"
          row-hover
        >
          <Column header="Code" header-class="px-6 py-3.5 text-left" body-class="px-6 py-4 font-mono font-bold text-slate-900 text-xs">
            <template #body="{ data: item }">
              {{ item.code }}
            </template>
          </Column>
          <Column header="Type" header-class="px-6 py-3.5 text-left" body-class="px-6 py-4">
            <template #body="{ data: item }">
              <span class="px-2 py-0.5 rounded bg-slate-100 border border-slate-200 text-slate-650 text-[10px] font-semibold">
                {{ getPosteTypeLabel(item.type) }}
              </span>
            </template>
          </Column>
          <Column header="Libellé" header-class="px-6 py-3.5 text-left" body-class="px-6 py-4 text-xs font-semibold">
            <template #body="{ data: item }">
              {{ item.libelle }}
            </template>
          </Column>
          <Column header="Régime" header-class="px-6 py-3.5 text-left" body-class="px-6 py-4 text-xs text-slate-500 whitespace-nowrap">
            <template #body="{ data: item }">
              {{ item.type === 'B' && item.regime_its ? resumeRegime(item) : '—' }}
            </template>
          </Column>
          <Column header="Calcul" header-class="px-6 py-3.5 text-left" body-class="px-6 py-4 text-xs text-slate-500">
            <template #body="{ data: item }">
              {{ item.mode_calcul }}
            </template>
          </Column>
          <Column header="Sens" header-class="px-6 py-3.5 text-center" body-class="px-6 py-4 text-center">
            <template #body="{ data: item }">
              <span
                :class="item.sens === 'Gain' ? 'text-green-700 font-semibold' : 'text-red-600 font-semibold'"
                class="text-xs"
              >
                {{ item.sens }}
              </span>
            </template>
          </Column>
          <Column header="Débit / Crédit" header-class="px-6 py-3.5 text-center" body-class="px-6 py-4 text-center font-mono text-xs text-slate-500">
            <template #body="{ data: item }">
              {{ item.compte_debit || '-' }} / {{ item.compte_credit || '-' }}
            </template>
          </Column>
          <Column header="Statut" header-class="px-6 py-3.5 text-center" body-class="px-6 py-4 text-center">
            <template #body="{ data: item }">
              <span
                :class="item.est_actif ? 'bg-green-50 text-green-700 border-green-200' : 'bg-red-50 text-red-700 border-red-200'"
                class="px-2 py-0.5 rounded-full text-[10px] font-bold border"
              >
                {{ item.est_actif ? 'Actif' : 'Inactif' }}
              </span>
            </template>
          </Column>
          <Column v-if="estAdminPlateforme" header="Actions" header-class="px-6 py-3.5 text-right" body-class="px-6 py-4 text-right text-xs font-medium space-x-2">
            <template #body="{ data: item }">
              <button
                @click="openEditModal(item)"
                class="text-navy-700 hover:text-navy-900 hover:bg-navy-50 p-1.5 rounded transition-colors"
              >
                <Icon name="i-lucide-pencil" class="w-4 h-4" />
              </button>
              <button
                @click="handleDelete(item.id)"
                class="text-red-500 hover:text-red-750 hover:bg-red-50 p-1.5 rounded transition-colors"
              >
                <Icon name="i-lucide-trash" class="w-4 h-4" />
              </button>
            </template>
          </Column>
          <Column v-else body-class="px-6 py-4 text-right text-xs text-slate-400">
            <template #body>
              —
            </template>
          </Column>
        </DataTable>
      </div>
    </div>

    <!-- Modal Form (Tailwind UI Custom Modal) -->
    <div v-if="showModal" class="fixed inset-0 z-50 overflow-y-auto bg-slate-900/40 backdrop-blur-sm flex items-center justify-center p-4">
      <div class="bg-white rounded-xl shadow-xl border border-slate-200 max-w-lg w-full overflow-hidden animate-fade-in-up">
        
        <!-- Modal Header -->
        <div class="px-6 py-4 bg-slate-50 border-b border-slate-150 flex justify-between items-center">
          <h3 class="text-sm font-bold text-navy-900 uppercase tracking-wider">
            {{ isEditing ? 'Modifier le Poste de Paie' : 'Créer un Poste de Paie' }}
          </h3>
          <button @click="showModal = false" class="text-slate-400 hover:text-slate-600">
            <Icon name="i-lucide-x" class="w-5 h-5" />
          </button>
        </div>

        <!-- Form fields -->
        <form @submit.prevent="handleSubmit" class="p-6 space-y-4">
          <div class="grid grid-cols-2 gap-4">
            <div>
              <label class="block text-xs font-semibold uppercase tracking-wider text-slate-500">Code Unique</label>
              <InputText
                v-model="form.code"
                required
                placeholder="ex: 1001"
                class="mt-1 block w-full px-3 py-2 border border-slate-300 rounded-lg text-sm font-mono focus:outline-none focus:ring-2 focus:ring-green-500"
              />
            </div>
            <div>
              <label class="block text-xs font-semibold uppercase tracking-wider text-slate-500">Pays de référence</label>
              <Select
                v-model="form.pays"
                required=""
                class="mt-1 block w-full text-sm"
                :options="[
                  { label: `Côte d'Ivoire (CI)`, value: 'CI' },
                  { label: `Sénégal (SN)`, value: 'SN' },
                  { label: `Burkina Faso (BF)`, value: 'BF' },
                  { label: `Mali (ML)`, value: 'ML' }
                ]"
                option-label="label"
                option-value="value"
              />
            </div>
          </div>

          <div class="grid grid-cols-2 gap-4">
            <div>
              <label class="block text-xs font-semibold uppercase tracking-wider text-slate-500">Type de Poste</label>
              <Select
                v-model="form.type"
                required=""
                class="mt-1 block w-full text-sm"
                :options="[
                  { label: `Brut (B)`, value: 'B' },
                  { label: `Impôt/Cotisation (I)`, value: 'I' },
                  { label: `Non-Salarial (NS)`, value: 'NS' },
                  { label: `Patronal (C)`, value: 'C' },
                  { label: `Avantage (A)`, value: 'A' }
                ]"
                option-label="label"
                option-value="value"
              />
            </div>
            <div>
              <label class="block text-xs font-semibold uppercase tracking-wider text-slate-500">Sens</label>
              <Select
                v-model="form.sens"
                required=""
                class="mt-1 block w-full text-sm"
                :options="[
                  { label: `Gain`, value: 'Gain' },
                  { label: `Retenue`, value: 'Retenue' }
                ]"
                option-label="label"
                option-value="value"
              />
            </div>
          </div>

          <div>
            <label class="block text-xs font-semibold uppercase tracking-wider text-slate-500">Libellé</label>
            <InputText
              v-model="form.libelle"
              required
              placeholder="ex: Salaire de base"
              class="mt-1 block w-full px-3 py-2 border border-slate-300 rounded-lg text-sm focus:outline-none focus:ring-2 focus:ring-green-500"
            />
          </div>

          <div class="grid grid-cols-2 gap-4">
            <div>
              <label class="block text-xs font-semibold uppercase tracking-wider text-slate-500">Mode de Calcul</label>
              <Select
                v-model="form.mode_calcul"
                required=""
                class="mt-1 block w-full text-sm"
                :options="[
                  { label: `Auto`, value: 'Auto' },
                  { label: `Sémi-auto`, value: 'Sémi-auto' },
                  { label: `Manuel`, value: 'Manuel' }
                ]"
                option-label="label"
                option-value="value"
              />
            </div>
            <div class="flex items-center space-x-4 mt-6">
              <label class="flex items-center space-x-1.5 text-xs font-semibold text-slate-700 select-none">
                <Checkbox v-model="form.masque_si_nul" binary />
                <span>Masquer si nul</span>
              </label>
              <label class="flex items-center space-x-1.5 text-xs font-semibold text-slate-700 select-none">
                <Checkbox v-model="form.imprimable" binary />
                <span>Imprimable</span>
              </label>
            </div>
          </div>

          <div class="grid grid-cols-2 gap-4">
            <div>
              <label class="block text-xs font-semibold uppercase tracking-wider text-slate-500">Compte Débit</label>
              <InputText
                v-model="form.compte_debit"
                placeholder="ex: 661200"
                class="mt-1 block w-full px-3 py-2 border border-slate-300 rounded-lg text-sm font-mono focus:outline-none focus:ring-2 focus:ring-green-500"
              />
            </div>
            <div>
              <label class="block text-xs font-semibold uppercase tracking-wider text-slate-500">Compte Crédit</label>
              <InputText
                v-model="form.compte_credit"
                placeholder="ex: 447210"
                class="mt-1 block w-full px-3 py-2 border border-slate-300 rounded-lg text-sm font-mono focus:outline-none focus:ring-2 focus:ring-green-500"
              />
            </div>
          </div>

          <div v-if="form.type === 'B'" class="space-y-3 rounded-lg border border-slate-200 bg-slate-50 p-3">
            <div class="grid grid-cols-2 gap-4">
              <div>
                <label class="block text-xs font-semibold uppercase tracking-wider text-slate-500">Régime ITS</label>
                <Select v-model="form.regime_its" class="mt-1 block w-full text-sm" :options="REGIMES_ITS" option-label="label" option-value="value" />
              </div>
              <div>
                <label class="block text-xs font-semibold uppercase tracking-wider text-slate-500">Régime CNPS</label>
                <Select v-model="form.regime_cnps" class="mt-1 block w-full text-sm" :options="REGIMES_CNPS" option-label="label" option-value="value" />
              </div>
            </div>
            <div v-if="form.regime_cnps === 'FRANCHISE'" class="grid grid-cols-2 gap-4 items-end">
              <div>
                <label class="block text-xs font-semibold uppercase tracking-wider text-slate-500">Franchise (× SMIG horaire)</label>
                <InputText v-model.number="form.franchise_cnps_heures" type="number" min="0" step="0.5" class="mt-1 block w-full px-3 py-2 border border-slate-300 rounded-lg text-sm font-mono" />
              </div>
              <label class="flex items-center space-x-1.5 pb-2 text-xs font-semibold text-slate-700 select-none">
                <Checkbox v-model="form.franchise_cnps_par_unite" binary />
                <span>Par unité (panier)</span>
              </label>
            </div>
            <p class="text-[11px] text-slate-500">
              S'applique aux primes saisies avec ce code. Les exonérations pour frais exigent en plus la case « Frais justifiés » sur la prime.
            </p>
          </div>

          <div class="flex items-center space-x-2 pt-2">
            <Checkbox
              v-model="form.est_actif"
              id="est_actif"
              binary
            />
            <label for="est_actif" class="text-xs font-semibold text-slate-700 select-none">Ce poste est actif</label>
          </div>

          <!-- Actions -->
          <div class="flex justify-end space-x-3 pt-4 border-t border-slate-150">
            <button 
              type="button" 
              @click="showModal = false"
              class="px-4 py-2 border border-slate-200 rounded-lg text-slate-700 hover:bg-slate-50 text-sm font-semibold"
            >
              Annuler
            </button>
            <button 
              type="submit" 
              class="px-4 py-2 bg-green-600 hover:bg-green-700 text-white rounded-lg text-sm font-semibold shadow-sm"
            >
              Sauvegarder
            </button>
          </div>
        </form>

      </div>
    </div>
  </div>
</template>
