<script setup>
/**
 * Fenêtres de saisie des variables du bulletin (heures supplémentaires,
 * absences, primes, acompte, options). Après chaque enregistrement, émet
 * `recalculer` : la page recalcule le bulletin et se recharge.
 */
const props = defineProps({
  contratId: { type: [String, Number], required: true },
  bulletin: { type: Object, required: true },
  contrat: { type: Object, default: null }
})
const emit = defineEmits(['recalculer'])
//: Acompte du bulletin, tenu par la page (utilisé par son recalcul).
const acompte = defineModel('acompte', { type: Number, default: 0 })

const { get, post } = useApi()
const toast = useToast()

// Add Heure Supp state
const hsModalOpen = ref(false)
const hsCode = ref('HS_15')
const hsNombre = ref(0)

// Add Absence state
const absModalOpen = ref(false)
const absCode = ref('CONGES')
const absDateDebut = ref('')
const absDateFin = ref('')
const absNbrHeure = ref(0)
const absNbrJour = ref(0)

// Add Prime state
const primeModalOpen = ref(false)
const primeCode = ref('PRIME_RENDEMENT')
const primeLibelle = ref('')
const primeMontant = ref(0)
const primeMode = ref('direct')
const primeBase = ref(0)
const primeTaux = ref(0)
const primeEstPersistant = ref(false)
const primeJustifiee = ref(false)
const primeNombre = ref(null)

// Acompte state
const acompteModalOpen = ref(false)

// Add Option state
const optionModalOpen = ref(false)
const optionCode = ref('')
const optionLibelle = ref('')
const optionMontant = ref(0)
const optionEstPersistant = ref(false)

// Plan de paie items & dynamic lists
const primesDisponibles = computed(() => {
  const excludedCodes = ['BASE', 'SURSALAIRE', 'ABS', '1001', '1051', '1101', '1111', '1121', '1131', '1141', '1151', '1161', '1181']
  return planPaieItems.value.filter(item => {
    return item.type === 'B' && 
           !excludedCodes.includes(item.code) && 
           !item.code.startsWith('HS_') && 
           !item.code.startsWith('ABS_') && 
           item.est_actif
  })
})

const optionsDisponibles = computed(() => {
  const excludedCodes = ['TRANSPORT', 'TELEPHONE']
  return planPaieItems.value.filter(item => {
    return item.type === 'A' && !excludedCodes.includes(item.code) && item.est_actif
  })
})

const primeRubrique = computed(() => primesDisponibles.value.find(p => p.code === primeCode.value) || null)

watch(primeCode, (newCode) => {
  const match = primesDisponibles.value.find(p => p.code === newCode)
  if (match) {
    primeLibelle.value = match.libelle
  }
})

watch(optionCode, (newCode) => {
  const match = optionsDisponibles.value.find(o => o.code === newCode)
  if (match) {
    optionLibelle.value = match.libelle
  }
})

watch(primeModalOpen, (isOpen) => {
  if (isOpen && primesDisponibles.value.length > 0) {
    if (!primesDisponibles.value.some(p => p.code === primeCode.value)) {
      primeCode.value = primesDisponibles.value[0].code
    }
    const match = primesDisponibles.value.find(p => p.code === primeCode.value)
    if (match) {
      primeLibelle.value = match.libelle
    }
  }
})

watch(optionModalOpen, (isOpen) => {
  if (isOpen && optionsDisponibles.value.length > 0) {
    if (!optionsDisponibles.value.some(o => o.code === optionCode.value)) {
      optionCode.value = optionsDisponibles.value[0].code
    }
    const match = optionsDisponibles.value.find(o => o.code === optionCode.value)
    if (match) {
      optionLibelle.value = match.libelle
    }
  }
})


const handleAddHeureSupp = async () => {
  if (hsNombre.value <= 0) {
    toast.add({ title: 'Validation', description: 'Le nombre d\'heures doit être supérieur à 0.', color: 'warning' })
    return
  }
  try {
    const payload = {
      code: hsCode.value,
      nombre: Number(hsNombre.value),
      mois: Number(props.bulletin.mois),
      annee: String(props.bulletin.annee)
    }
    await post(`/contrats/${props.contratId}/heures-supplementaires`, payload)
    hsModalOpen.value = false
    hsNombre.value = 0
    emit('recalculer')
  } catch (e) {
    console.error(e)
  }
}

const handleAddAbsence = async () => {
  if (!absDateDebut.value || !absDateFin.value) {
    toast.add({ title: 'Validation', description: 'Les dates de début et de fin sont obligatoires.', color: 'warning' })
    return
  }
  try {
    const payload = {
      code: absCode.value,
      date_debut: new Date(absDateDebut.value).toISOString(),
      date_fin: new Date(absDateFin.value).toISOString(),
      nbr_heure_by_user: Number(absNbrHeure.value),
      nbr_jour_by_user: Number(absNbrJour.value),
      mois: Number(props.bulletin.mois),
      annee: String(props.bulletin.annee)
    }
    await post(`/contrats/${props.contratId}/absences`, payload)
    absModalOpen.value = false
    absDateDebut.value = ''
    absDateFin.value = ''
    absNbrHeure.value = 0
    absNbrJour.value = 0
    emit('recalculer')
  } catch (e) {
    console.error(e)
  }
}

const handleAddPrime = async () => {
  if (primeMontant.value <= 0) {
    toast.add({ title: 'Validation', description: 'Le montant de la prime doit être supérieur à 0.', color: 'warning' })
    return
  }
  try {
    const payload = {
      code: primeCode.value,
      libelle: primeLibelle.value || primeCode.value,
      montant: Number(primeMontant.value),
      base: primeMode.value === 'calcul' ? (Number(primeBase.value) || null) : null,
      taux: primeMode.value === 'calcul' ? (Number(primeTaux.value) || null) : null,
      mois: Number(props.bulletin.mois),
      annee: String(props.bulletin.annee),
      est_persistant: primeEstPersistant.value,
      frais_justifies: primeJustifiee.value,
      nombre: Number(primeNombre.value) || null
    }
    await post(`/contrats/${props.contratId}/primes`, payload)
    primeModalOpen.value = false
    primeLibelle.value = ''
    primeMontant.value = 0
    primeBase.value = 0
    primeTaux.value = 0
    primeEstPersistant.value = false
    primeJustifiee.value = false
    primeNombre.value = null
    emit('recalculer')
  } catch (e) {
    console.error(e)
  }
}

const handleSaveAcompte = async () => {
  acompteModalOpen.value = false
  emit('recalculer')
}

const handleAddOption = async () => {
  if (optionMontant.value <= 0) {
    toast.add({ title: 'Validation', description: 'Le montant de l\'option doit être supérieur à 0.', color: 'warning' })
    return
  }
  try {
    const payload = {
      code: optionCode.value,
      libelle: optionLibelle.value || optionCode.value.replace(/_/g, ' '),
      valeur_numerique: Number(optionMontant.value),
      mois: Number(props.bulletin.mois),
      annee: String(props.bulletin.annee),
      est_persistant: optionEstPersistant.value
    }
    await post(`/contrats/${props.contratId}/options`, payload)
    optionModalOpen.value = false
    optionLibelle.value = ''
    optionMontant.value = 0
    optionEstPersistant.value = false
    emit('recalculer')
  } catch (e) {
    console.error(e)
  }
}

const planPaieItems = ref([])
onMounted(async () => {
  try {
    planPaieItems.value = await get('/plan-paie') || []
  } catch (e) {
    console.error(e)
  }
})

/** Ouvre une fenêtre de saisie : 'hs', 'absence', 'prime', 'acompte' ou 'option'. */
const ouvrir = (type) => {
  const fenetres = { hs: hsModalOpen, absence: absModalOpen, prime: primeModalOpen, acompte: acompteModalOpen, option: optionModalOpen }
  if (fenetres[type]) fenetres[type].value = true
}

defineExpose({ ouvrir })
</script>

<template>
  <div>
  <!-- Modal: Overtime -->
  <Dialog v-model:visible="hsModalOpen" header="Saisir des Heures Supplémentaires" modal :draggable="false" dismissable-mask class="w-[32rem] max-w-[calc(100vw-2rem)]">
    <template #container>
      <div class="p-6 space-y-4 rounded-xl bg-white border border-slate-200">
        <h2 class="text-lg font-bold text-navy-900 border-b border-slate-200 pb-2 uppercase tracking-wider">Nouvelle Heure Supp.</h2>
      
        <div class="space-y-4">
          <div>
            <label class="block text-xs font-bold uppercase tracking-wider text-slate-500">Taux de majoration</label>
            <Select
              v-model="hsCode"
              class="mt-1 block w-full text-sm"
              :options="[
                { label: `Majoration à 15%`, value: 'HS_15' },
                { label: `Majoration à 25%`, value: 'HS_25' },
                { label: `Majoration à 50%`, value: 'HS_50' }
              ]"
              option-label="label"
              option-value="value"
            />
          </div>
          <div>
            <label class="block text-xs font-bold uppercase tracking-wider text-slate-500">Nombre d'heures</label>
            <InputText v-model.number="hsNombre" type="number" step="0.5" class="mt-1 block w-full px-3 py-2 border border-slate-350 rounded-lg text-sm font-mono focus:ring-green-500 focus:border-green-500 bg-white" />
          </div>
        </div>

        <div class="flex justify-end space-x-3 pt-4 border-t border-slate-200">
          <button type="button" @click="hsModalOpen = false" class="px-4 py-2 border-2 border-slate-200 text-sm font-bold rounded-lg hover:bg-slate-50 text-slate-700 transition-colors uppercase tracking-wider cursor-pointer">
            Annuler
          </button>
          <button type="button" @click="handleAddHeureSupp" class="px-4 py-2 text-sm font-bold bg-green-600 hover:bg-green-700 text-white rounded-lg shadow-flat transition-colors uppercase tracking-wider cursor-pointer">
            Enregistrer et Recalculer
          </button>
        </div>
      </div>
    </template>
  </Dialog>

  <!-- Modal: Absence -->
  <Dialog v-model:visible="absModalOpen" header="Saisir une Absence / Congé" modal :draggable="false" dismissable-mask class="w-[32rem] max-w-[calc(100vw-2rem)]">
    <template #container>
      <div class="p-6 space-y-4 rounded-xl bg-white border border-slate-200">
        <h2 class="text-lg font-bold text-navy-900 border-b border-slate-200 pb-2 uppercase tracking-wider">Saisir Absence</h2>
      
        <div class="space-y-4">
          <div class="grid grid-cols-2 gap-4">
            <div>
              <label class="block text-xs font-bold uppercase tracking-wider text-slate-500">Motif de l'absence</label>
              <Select
                v-model="absCode"
                class="mt-1 block w-full text-sm"
                :options="[
                  { label: `Congés payés`, value: 'CONGES' },
                  { label: `Maladie`, value: 'MALADIE' },
                  { label: `Accident du travail`, value: 'AT' },
                  { label: `Absence non autorisée (Sans solde)`, value: 'SANS_SOLDE' }
                ]"
                option-label="label"
                option-value="value"
              />
            </div>
            <div>
              <label class="block text-xs font-bold uppercase tracking-wider text-slate-500">Nbr jours d'absence</label>
              <InputText v-model.number="absNbrJour" type="number" step="0.5" class="mt-1 block w-full px-3 py-2 border border-slate-350 rounded-lg text-sm font-mono focus:ring-green-500 focus:border-green-500 bg-white" />
            </div>
          </div>

          <div class="grid grid-cols-2 gap-4">
            <div>
              <label class="block text-xs font-bold uppercase tracking-wider text-slate-500">Date début</label>
              <InputText v-model="absDateDebut" type="date" class="mt-1 block w-full px-3 py-2 border border-slate-350 rounded-lg text-sm focus:ring-green-500 focus:border-green-500 bg-white" />
            </div>
            <div>
              <label class="block text-xs font-bold uppercase tracking-wider text-slate-500">Date fin</label>
              <InputText v-model="absDateFin" type="date" class="mt-1 block w-full px-3 py-2 border border-slate-350 rounded-lg text-sm focus:ring-green-500 focus:border-green-500 bg-white" />
            </div>
          </div>

          <div>
            <label class="block text-xs font-bold uppercase tracking-wider text-slate-500">Nombre d'heures correspondantes (Si contrat horaire)</label>
            <InputText v-model.number="absNbrHeure" type="number" step="1" class="mt-1 block w-full px-3 py-2 border border-slate-350 rounded-lg text-sm font-mono focus:ring-green-500 focus:border-green-500 bg-white" />
          </div>
        </div>

        <div class="flex justify-end space-x-3 pt-4 border-t border-slate-200">
          <button type="button" @click="absModalOpen = false" class="px-4 py-2 border-2 border-slate-200 text-sm font-bold rounded-lg hover:bg-slate-50 text-slate-700 transition-colors uppercase tracking-wider cursor-pointer">
            Annuler
          </button>
          <button type="button" @click="handleAddAbsence" class="px-4 py-2 text-sm font-bold bg-green-600 hover:bg-green-700 text-white rounded-lg shadow-flat transition-colors uppercase tracking-wider cursor-pointer">
            Enregistrer et Recalculer
          </button>
        </div>
      </div>
    </template>
  </Dialog>

  <!-- Modal: Prime -->
  <Dialog v-model:visible="primeModalOpen" header="Saisir une Prime" modal :draggable="false" dismissable-mask class="w-[32rem] max-w-[calc(100vw-2rem)]">
    <template #container>
      <div class="p-6 space-y-4 rounded-xl bg-white border border-slate-200">
        <h2 class="text-lg font-bold text-navy-900 border-b border-slate-200 pb-2 uppercase tracking-wider">Nouvelle Prime</h2>
      
        <div class="space-y-4">
          <div class="grid grid-cols-2 gap-4">
            <div>
              <label class="block text-xs font-bold uppercase tracking-wider text-slate-500">Code Identifiant</label>
              <Select
                v-model="primeCode"
                class="mt-1 block w-full text-sm"
                :options="[
                  ...primesDisponibles.map(p => ({ label: `${p.libelle} (${p.code})`, value: p.code }))
                ]"
                option-label="label"
                option-value="value"
              />
            </div>
            <div>
              <label class="block text-xs font-bold uppercase tracking-wider text-slate-500">Mode de saisie</label>
              <Select
                v-model="primeMode"
                class="mt-1 block w-full text-sm"
                :options="[
                  { label: `Montant Direct`, value: 'direct' },
                  { label: `Calcul par Base et Taux`, value: 'calcul' }
                ]"
                option-label="label"
                option-value="value"
              />
            </div>
          </div>

          <div v-if="primeMode === 'calcul'" class="grid grid-cols-2 gap-4">
            <div>
              <label class="block text-xs font-bold uppercase tracking-wider text-slate-500">Base (FCFA)</label>
              <InputText v-model.number="primeBase" type="number" @input="primeMontant = (Number(primeBase) || 0) * ((Number(primeTaux) || 0) / 100)" class="mt-1 block w-full px-3 py-2 border border-slate-350 rounded-lg text-sm font-mono focus:ring-green-500 focus:border-green-500 bg-white" />
            </div>
            <div>
              <label class="block text-xs font-bold uppercase tracking-wider text-slate-500">Taux (%)</label>
              <InputText v-model.number="primeTaux" type="number" step="0.01" @input="primeMontant = (Number(primeBase) || 0) * ((Number(primeTaux) || 0) / 100)" class="mt-1 block w-full px-3 py-2 border border-slate-350 rounded-lg text-sm font-mono focus:ring-green-500 focus:border-green-500 bg-white" />
            </div>
          </div>

          <div class="grid grid-cols-2 gap-4">
            <div>
              <label class="block text-xs font-bold uppercase tracking-wider text-slate-500">Montant de la prime (FCFA)</label>
              <InputText v-model.number="primeMontant" type="number" :disabled="primeMode === 'calcul'" class="mt-1 block w-full px-3 py-2 border border-slate-350 rounded-lg text-sm font-mono focus:ring-green-500 focus:border-green-500 bg-white disabled:bg-slate-100" />
            </div>
            <div>
              <label class="block text-xs font-bold uppercase tracking-wider text-slate-500">Libellé (Affiché sur le bulletin)</label>
              <InputText v-model="primeLibelle" placeholder="Ex: Prime de rendement" class="mt-1 block w-full px-3 py-2 border border-slate-350 rounded-lg text-sm focus:ring-green-500 focus:border-green-500 bg-white" />
            </div>
          <PrimeRegime v-model:justifie="primeJustifiee" v-model:nombre="primeNombre" :rubrique="primeRubrique" class="col-span-2" />
          <div class="flex items-center space-x-2 pt-2">
            <Checkbox v-model="primeEstPersistant" id="prime_est_persistant" binary />
            <label for="prime_est_persistant" class="text-xs font-semibold uppercase tracking-wider text-slate-500 cursor-pointer">
              Répéter les mois suivants (Persistant)
            </label>
          </div>
        </div>
      </div>

        <div class="flex justify-end space-x-3 pt-4 border-t border-slate-200">
          <button type="button" @click="primeModalOpen = false" class="px-4 py-2 border-2 border-slate-200 text-sm font-bold rounded-lg hover:bg-slate-50 text-slate-700 transition-colors uppercase tracking-wider cursor-pointer">
            Annuler
          </button>
          <button type="button" @click="handleAddPrime" class="px-4 py-2 text-sm font-bold bg-green-600 hover:bg-green-700 text-white rounded-lg shadow-flat transition-colors uppercase tracking-wider cursor-pointer">
            Enregistrer et Recalculer
          </button>
        </div>
      </div>
    </template>
  </Dialog>

  <!-- Modal: Acompte -->
  <Dialog v-model:visible="acompteModalOpen" header="Définir un Acompte" modal :draggable="false" dismissable-mask class="w-[32rem] max-w-[calc(100vw-2rem)]">
    <template #container>
      <div class="p-6 space-y-4 rounded-xl bg-white border border-slate-200">
        <h2 class="text-lg font-bold text-navy-900 border-b border-slate-200 pb-2 uppercase tracking-wider">Acompte sur salaire</h2>
      
        <div class="space-y-4">
          <div>
            <label class="block text-xs font-bold uppercase tracking-wider text-slate-500">Montant de l'acompte (FCFA)</label>
            <InputText v-model.number="acompte" type="number" class="mt-1 block w-full px-3 py-2 border border-slate-350 rounded-lg text-sm font-mono focus:ring-green-500 focus:border-green-500 bg-white" />
            <p class="text-[10px] text-slate-500 mt-1">Sera déduit directement du salaire net à payer. Les demandes d'acompte validées s'ajoutent automatiquement.</p>
          </div>
        </div>

        <div class="flex justify-end space-x-3 pt-4 border-t border-slate-200">
          <button type="button" @click="acompteModalOpen = false" class="px-4 py-2 border-2 border-slate-200 text-sm font-bold rounded-lg hover:bg-slate-50 text-slate-700 transition-colors uppercase tracking-wider cursor-pointer">
            Annuler
          </button>
          <button type="button" @click="handleSaveAcompte" class="px-4 py-2 text-sm font-bold bg-green-600 hover:bg-green-700 text-white rounded-lg shadow-flat transition-colors uppercase tracking-wider cursor-pointer">
            Enregistrer et Recalculer
          </button>
        </div>
      </div>
    </template>
  </Dialog>

  <!-- Modal: Option -->
  <Dialog v-model:visible="optionModalOpen" header="Saisir une Option / Avantage" modal :draggable="false" dismissable-mask class="w-[32rem] max-w-[calc(100vw-2rem)]">
    <template #container>
      <div class="p-6 space-y-4 rounded-xl bg-white border border-slate-200">
        <h2 class="text-lg font-bold text-navy-900 border-b border-slate-200 pb-2 uppercase tracking-wider">Option ou Avantage</h2>
      
        <div class="space-y-4">
          <div class="grid grid-cols-2 gap-4">
            <div>
              <label class="block text-xs font-bold uppercase tracking-wider text-slate-500">Type d'option</label>
              <Select
                v-model="optionCode"
                class="mt-1 block w-full text-sm"
                :options="[
                  ...optionsDisponibles.map(o => ({ label: `${o.libelle} (${o.code})`, value: o.code }))
                ]"
                option-label="label"
                option-value="value"
              />
            </div>
            <div>
              <label class="block text-xs font-bold uppercase tracking-wider text-slate-500">Montant (FCFA)</label>
              <InputText v-model.number="optionMontant" type="number" class="mt-1 block w-full px-3 py-2 border border-slate-350 rounded-lg text-sm font-mono focus:ring-green-500 focus:border-green-500 bg-white" />
            </div>
          </div>
          <div>
            <label class="block text-xs font-bold uppercase tracking-wider text-slate-500">Libellé (Affiché sur le bulletin)</label>
            <InputText v-model="optionLibelle" placeholder="Ex: Logement de fonction" class="mt-1 block w-full px-3 py-2 border border-slate-350 rounded-lg text-sm focus:ring-green-500 focus:border-green-500 bg-white" />
          </div>
          <div class="flex items-center space-x-2 pt-2">
            <Checkbox v-model="optionEstPersistant" id="option_est_persistant" binary />
            <label for="option_est_persistant" class="text-xs font-semibold uppercase tracking-wider text-slate-500 cursor-pointer">
              Répéter les mois suivants (Persistant)
            </label>
          </div>
        </div>

        <div class="flex justify-end space-x-3 pt-4 border-t border-slate-200">
          <button type="button" @click="optionModalOpen = false" class="px-4 py-2 border-2 border-slate-200 text-sm font-bold rounded-lg hover:bg-slate-50 text-slate-700 transition-colors uppercase tracking-wider cursor-pointer">
            Annuler
          </button>
          <button type="button" @click="handleAddOption" class="px-4 py-2 text-sm font-bold bg-green-600 hover:bg-green-700 text-white rounded-lg shadow-flat transition-colors uppercase tracking-wider cursor-pointer">
            Enregistrer et Recalculer
          </button>
        </div>
      </div>
    </template>
  </Dialog>
  </div>
</template>
