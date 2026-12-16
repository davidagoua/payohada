<script setup>
const { get } = useApi()

// Référentiel en lecture seule : il suit les versions de PayOHADA et ses
// ajustements par cabinet se font depuis la Console.

definePageMeta({
  layout: 'default'
})

const planItems = ref([])
const loading = ref(false)
const countryFilter = ref('CI')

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
    </div>

    <AdminNav />

    <!-- Lecture seule : référentiel mis à jour avec PayOHADA -->
    <div
      class="bg-slate-50 border border-slate-200 rounded-xl p-4 text-xs text-slate-600 flex items-start gap-2"
    >
      <Icon name="i-lucide-eye" class="w-4 h-4 mt-0.5 text-slate-500 shrink-0" />
      <p>
        <span class="font-bold text-navy-900">Consultation seule.</span>
        Ce référentiel suit la réglementation et est mis à jour avec PayOHADA.
        Pour un ajustement propre à votre cabinet, contactez le support.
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
        Aucun poste de paie configuré pour ce pays.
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
        </DataTable>
      </div>
    </div>
  </div>
</template>
