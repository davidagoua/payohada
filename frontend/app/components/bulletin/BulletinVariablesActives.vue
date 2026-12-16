<script setup>
/**
 * Variables actives sur la période du bulletin (absences, heures
 * supplémentaires, primes, options) : liste, suppression, persistance.
 * Rechargées à chaque nouveau bulletin ; émet `recalculer` après une
 * modification.
 */
const props = defineProps({
  contratId: { type: [String, Number], required: true },
  salarieId: { type: [String, Number], required: true },
  bulletin: { type: Object, required: true },
  contrat: { type: Object, default: null }
})
const emit = defineEmits(['recalculer'])

const { get, put, delete: apiDelete } = useApi()

// Period variables list
const activeAbsences = ref([])
const activeHs = ref([])
const activePrimes = ref([])
const activeOptions = ref([])

const fetchVariables = async () => {
  if (!props.bulletin) return
  try {
    const [absList, hrAbsList] = await Promise.all([
      get(`/contrats/${props.contratId}/absences`),
      get(`/salaries/${props.salarieId}/absences-hr`)
    ])

    const year = Number(props.bulletin.annee)
    const month = Number(props.bulletin.mois)
    const monthStart = new Date(year, month - 1, 1)
    const monthEnd = new Date(year, month, 0)

    const mappedHrAbs = (hrAbsList || []).filter(a => {
      const start = new Date(a.date_debut_absence)
      const end = new Date(a.date_fin_absence)
      return start <= monthEnd && end >= monthStart
    }).map(a => {
      const start = new Date(a.date_debut_absence)
      const end = new Date(a.date_fin_absence)
      const overlapStart = new Date(Math.max(start, monthStart))
      const overlapEnd = new Date(Math.min(end, monthEnd))
      const overlapDays = Math.round((overlapEnd - overlapStart) / (1000 * 60 * 60 * 24)) + 1
      
      let dailyHours = 7.0
      if (props.contrat?.horaires?.horaire_hebdo) {
        dailyHours = props.contrat.horaires.horaire_hebdo / 5.0
      }
      
      return {
        id: a.id,
        code: a.type_absence,
        nbr_jour_by_user: overlapDays,
        nbr_heure_by_user: overlapDays * dailyHours,
        date_debut: a.date_debut_absence,
        date_fin: a.date_fin_absence,
        is_hr: true
      }
    })

    const contractAbs = (absList || []).filter(a => a.mois === Number(props.bulletin.mois) && String(a.annee) === String(props.bulletin.annee))
    activeAbsences.value = [...contractAbs, ...mappedHrAbs]
    
    const hsList = await get(`/contrats/${props.contratId}/heures-supplementaires`)
    activeHs.value = (hsList || []).filter(h => h.mois === Number(props.bulletin.mois) && String(h.annee) === String(props.bulletin.annee))
    
    const primesList = await get(`/contrats/${props.contratId}/primes`)
    activePrimes.value = (primesList || []).filter(p => {
      const isCurrentPeriod = p.mois === Number(props.bulletin.mois) && String(p.annee) === String(props.bulletin.annee)
      const isPersistentBefore = p.est_persistant && (
        Number(p.annee) < Number(props.bulletin.annee) ||
        (Number(p.annee) === Number(props.bulletin.annee) && p.mois <= Number(props.bulletin.mois))
      )
      return isCurrentPeriod || isPersistentBefore
    })

    const optionsList = await get(`/contrats/${props.contratId}/options`)
    activeOptions.value = (optionsList || []).filter(o => {
      const isCurrentPeriod = o.mois === Number(props.bulletin.mois) && String(o.annee) === String(props.bulletin.annee)
      const isPersistentBefore = o.est_persistant && (
        Number(o.annee) < Number(props.bulletin.annee) ||
        (Number(o.annee) === Number(props.bulletin.annee) && o.mois <= Number(props.bulletin.mois))
      )
      return isCurrentPeriod || isPersistentBefore
    })
  } catch (e) {
    console.error("Error fetching variables:", e)
  }
}

const handleDeleteAbsence = async (absId) => {
  if (!confirm('Supprimer cette absence ?')) return
  try {
    await apiDelete(`/contrats/absences/${absId}`)
    emit('recalculer')
  } catch (e) {
    console.error(e)
  }
}

const handleDeleteHs = async (hsId) => {
  if (!confirm('Supprimer ces heures supplémentaires ?')) return
  try {
    await apiDelete(`/contrats/heures-supplementaires/${hsId}`)
    emit('recalculer')
  } catch (e) {
    console.error(e)
  }
}

const handleDeletePrime = async (primeId) => {
  if (!confirm('Supprimer cette prime ?')) return
  try {
    await apiDelete(`/contrats/primes/${primeId}`)
    emit('recalculer')
  } catch (e) {
    console.error(e)
  }
}

const handleDeleteOption = async (optionId) => {
  if (!confirm('Supprimer cette option ?')) return
  try {
    await apiDelete(`/contrats/options/${optionId}`)
    emit('recalculer')
  } catch (e) {
    console.error(e)
  }
}

// Rubriques du plan de paie : elles portent le régime des primes.
const planPaieItems = ref([])
onMounted(async () => {
  try {
    planPaieItems.value = await get('/plan-paie') || []
  } catch (e) {
    console.error(e)
  }
})
const rubriqueDe = prime => planPaieItems.value.find(r => r.code === String(prime.code || '').toUpperCase())

const handleToggleJustifie = async (prime) => {
  try {
    // L'API garde la valeur des champs absents (base, taux, répétition…).
    await put(`/contrats/primes/${prime.id}`, {
      code: prime.code,
      montant: Number(prime.montant),
      mois: Number(prime.mois),
      annee: String(prime.annee),
      frais_justifies: !prime.frais_justifies
    })
    await fetchVariables()
    emit('recalculer')
  } catch (e) {
    console.error('Error toggling prime justification:', e)
  }
}

const handleTogglePrimePersistant = async (prime) => {
  try {
    const payload = {
      code: prime.code,
      libelle: prime.libelle,
      montant: Number(prime.montant),
      base: prime.base,
      taux: prime.taux,
      mois: Number(prime.mois),
      annee: String(prime.annee),
      est_persistant: !prime.est_persistant
    }
    await put(`/contrats/primes/${prime.id}`, payload)
    await fetchVariables()
    emit('recalculer')
  } catch (e) {
    console.error("Error toggling prime persistence:", e)
  }
}

const handleToggleOptionPersistant = async (option) => {
  try {
    const payload = {
      code: option.code,
      libelle: option.libelle,
      valeur_numerique: Number(option.valeur_numerique),
      valeur: option.valeur,
      mois: Number(option.mois),
      annee: String(option.annee),
      est_persistant: !option.est_persistant
    }
    await put(`/contrats/options/${option.id}`, payload)
    await fetchVariables()
    emit('recalculer')
  } catch (e) {
    console.error("Error toggling option persistence:", e)
  }
}

watch(() => props.bulletin, () => fetchVariables(), { immediate: true })
</script>

<template>
<div v-if="bulletin.statut !== 'valide' && (activeAbsences.length > 0 || activeHs.length > 0 || activePrimes.length > 0 || activeOptions.length > 0)" class="bg-white border-2 border-slate-200 p-6 shadow-flat no-print border-t-4 border-t-navy-900 space-y-4 rounded-lg">
  <h3 class="text-sm font-bold text-navy-900 uppercase tracking-wider border-b border-slate-200 pb-2">Variables actives sur cette période de paie</h3>
  
  <div class="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-6">
    <!-- Absences list -->
    <div v-if="activeAbsences.length > 0" class="space-y-2">
      <h4 class="text-xs font-bold text-slate-500 uppercase tracking-wider border-b border-slate-100 pb-1">Absences</h4>
      <div class="space-y-1.5">
        <div v-for="a in activeAbsences" :key="a.id" class="p-2 border border-slate-200 flex justify-between items-center text-xs bg-slate-50/50">
          <div>
            <span class="font-bold text-slate-800 uppercase">{{ a.code }}</span>
            <span class="block text-[10px] text-slate-500 font-mono">
              {{ a.nbr_jour_by_user }} j ({{ a.nbr_heure_by_user ? a.nbr_heure_by_user.toFixed(1) : '0' }} h)
              <span v-if="a.is_hr" class="ml-1 px-1 bg-navy-100 text-navy-700 font-bold uppercase text-[8px] rounded">Fiche Salarié</span>
            </span>
          </div>
          <button v-if="!a.is_hr" @click="handleDeleteAbsence(a.id)" class="text-red-650 hover:text-red-750 p-1 cursor-pointer">
            <Icon name="i-lucide-trash-2" class="w-4 h-4" />
          </button>
        </div>
      </div>
    </div>

    <!-- Overtime list -->
    <div v-if="activeHs.length > 0" class="space-y-2">
      <h4 class="text-xs font-bold text-slate-500 uppercase tracking-wider border-b border-slate-100 pb-1">Heures Supplémentaires</h4>
      <div class="space-y-1.5">
        <div v-for="h in activeHs" :key="h.id" class="p-2 border border-slate-200 flex justify-between items-center text-xs bg-slate-50/50">
          <div>
            <span class="font-bold text-slate-800 uppercase">{{ h.code.replace('HS_', 'HS ') }}%</span>
            <span class="block text-[10px] text-slate-500 font-mono">
              {{ h.nombre }} heures
            </span>
          </div>
          <button @click="handleDeleteHs(h.id)" class="text-red-650 hover:text-red-750 p-1 cursor-pointer">
            <Icon name="i-lucide-trash-2" class="w-4 h-4" />
          </button>
        </div>
      </div>
    </div>

    <!-- Primes list -->
    <div v-if="activePrimes.length > 0" class="space-y-2">
      <h4 class="text-xs font-bold text-slate-500 uppercase tracking-wider border-b border-slate-100 pb-1">Primes</h4>
      <div class="space-y-1.5">
        <div v-for="p in activePrimes" :key="p.id" class="p-2 border border-slate-200 flex justify-between items-center text-xs bg-slate-50/50">
          <div class="flex items-center space-x-2">
            <Checkbox
              :model-value="p.est_persistant"
              @change="handleTogglePrimePersistant(p)"
              title="Répéter sur les mois suivants"
              binary
            />
            <div>
              <span class="font-bold text-slate-800 uppercase">{{ p.libelle }}</span>
              <span class="block text-[10px] text-slate-500 font-mono">
                {{ formatXOF(p.montant) }}<template v-if="p.nombre"> · {{ p.nombre }} unités</template>
              </span>
              <label v-if="demandeJustificatif(rubriqueDe(p))" class="mt-1 flex items-center gap-1.5 text-[10px] text-slate-600 cursor-pointer">
                <Checkbox :model-value="!!p.frais_justifies" binary @change="handleToggleJustifie(p)" />
                Frais justifiés (exonération ITS)
              </label>
            </div>
          </div>
          <button @click="handleDeletePrime(p.id)" class="text-red-650 hover:text-red-750 p-1 cursor-pointer">
            <Icon name="i-lucide-trash-2" class="w-4 h-4" />
          </button>
        </div>
      </div>
    </div>

    <!-- Options list -->
    <div v-if="activeOptions.length > 0" class="space-y-2">
      <h4 class="text-xs font-bold text-slate-500 uppercase tracking-wider border-b border-slate-100 pb-1">Options & Avantages</h4>
      <div class="space-y-1.5">
        <div v-for="o in activeOptions" :key="o.id" class="p-2 border border-slate-200 flex justify-between items-center text-xs bg-slate-50/50">
          <div class="flex items-center space-x-2">
            <Checkbox
              :model-value="o.est_persistant"
              @change="handleToggleOptionPersistant(o)"
              title="Répéter sur les mois suivants"
              binary
            />
            <div>
              <span class="font-bold text-slate-800 uppercase">{{ o.libelle }}</span>
              <span class="block text-[10px] text-slate-500 font-mono">
                {{ formatXOF(o.valeur_numerique) }}
              </span>
            </div>
          </div>
          <button @click="handleDeleteOption(o.id)" class="text-red-650 hover:text-red-750 p-1 cursor-pointer">
            <Icon name="i-lucide-trash-2" class="w-4 h-4" />
          </button>
        </div>
      </div>
    </div>
  </div>
</div>
</template>
