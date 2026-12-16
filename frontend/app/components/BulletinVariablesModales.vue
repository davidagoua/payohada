<script setup>
/**
 * Modales de saisie des variables d'un bulletin (heures supplémentaires,
 * absence, prime, acompte). Chaque saisie recalcule le bulletin du contrat
 * puis émet `recalcule` pour que la liste se rafraîchisse.
 */
const props = defineProps({
  bulletinsMap: { type: Object, required: true },
  mois: { type: [String, Number], required: true },
  annee: { type: [String, Number], required: true }
})
const emit = defineEmits(['recalcule'])
const { bulletinsMap, mois, annee } = toRefs(props)

const { get, post } = useApi()
const toast = useToast()

// Contrats visés par la saisie : un seul depuis le menu d'une ligne,
// plusieurs depuis la barre d'actions groupées.
const cibles = ref([])
const enGroupe = computed(() => cibles.value.length > 1)
const enCours = ref(false)
const libelleCibles = computed(() => enGroupe.value ? ` — ${cibles.value.length} salariés` : '')

const definirCibles = (contratIds) => {
  cibles.value = [].concat(contratIds)
}

// Part saisie seulement : la ligne ACOMPTE comprend aussi les demandes validées,
// que le moteur ajoute à chaque calcul.
const acompteActuel = (contratId) => bulletinsMap.value[contratId]?.acompte_saisi || 0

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
const acompteMontant = ref(0)

// Plan de paie items & dynamic lists
const planPaieItems = ref([])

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

const fetchPlanPaie = async () => {
  try {
    planPaieItems.value = await get('/plan-paie') || []
  } catch (e) {
    console.error("Error loading plan de paie:", e)
  }
}

const primeRubrique = computed(() => primesDisponibles.value.find(p => p.code === primeCode.value) || null)

watch(primeCode, (newCode) => {
  const match = primesDisponibles.value.find(p => p.code === newCode)
  if (match) {
    primeLibelle.value = match.libelle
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

// Ouverture des modales : `contratIds` est un identifiant ou une liste.
const openPrimeModal = (contratIds) => {
  definirCibles(contratIds)
  if (primesDisponibles.value.length > 0) {
    primeCode.value = primesDisponibles.value[0].code
    primeLibelle.value = primesDisponibles.value[0].libelle
  } else {
    primeCode.value = 'PRIME_RENDEMENT'
    primeLibelle.value = 'Prime de rendement'
  }
  primeMontant.value = 0
  primeMode.value = 'direct'
  primeBase.value = 0
  primeTaux.value = 0
  primeEstPersistant.value = false
  primeJustifiee.value = false
  primeNombre.value = null
  primeModalOpen.value = true
}

const openAbsModal = (contratIds) => {
  definirCibles(contratIds)
  absCode.value = 'CONGES'
  absDateDebut.value = ''
  absDateFin.value = ''
  absNbrHeure.value = 0
  absNbrJour.value = 0
  absModalOpen.value = true
}

const openHsModal = (contratIds) => {
  definirCibles(contratIds)
  hsCode.value = 'HS_15'
  hsNombre.value = 0
  hsModalOpen.value = true
}

const openAcompteModal = (contratIds) => {
  definirCibles(contratIds)
  // En groupe, les acomptes existants diffèrent : on part d'un montant vide.
  acompteMontant.value = enGroupe.value ? 0 : acompteActuel(cibles.value[0])
  acompteModalOpen.value = true
}

/**
 * Applique la saisie à chaque contrat visé puis recalcule son bulletin.
 * `enregistrer(contratId)` envoie la variable ; `acompte` remplace l'acompte
 * saisi. Sans lui, le serveur garde celui du bulletin.
 */
const appliquerAuxCibles = async (enregistrer, acompte) => {
  enCours.value = true
  let reussis = 0
  try {
    for (const contratId of cibles.value) {
      try {
        if (enregistrer) await enregistrer(contratId)
        await post('/bulletins/calculer', {
          contrat_id: contratId,
          mois: Number(mois.value),
          annee: Number(annee.value),
          acompte,
          commentaire: 'Recalculé suite à modification des variables'
        })
        reussis++
      } catch (e) {
        console.error(`Saisie impossible pour le contrat ${contratId} :`, e)
      }
    }
  } finally {
    enCours.value = false
  }

  const echecs = cibles.value.length - reussis
  if (reussis > 0) {
    toast.add({
      title: reussis > 1 ? 'Bulletins recalculés' : 'Bulletin recalculé',
      description: echecs
        ? `${reussis} bulletin(s) mis à jour, ${echecs} en échec.`
        : reussis > 1
          ? `${reussis} bulletins mis à jour.`
          : 'Les modifications ont été prises en compte.',
      color: echecs ? 'warning' : 'success'
    })
    emit('recalcule')
  }
  return reussis > 0
}

// Modal submits
const handleAddHeureSupp = async () => {
  if (hsNombre.value <= 0) {
    toast.add({ title: 'Validation', description: 'Le nombre d\'heures doit être supérieur à 0.', color: 'warning' })
    return
  }
  const payload = {
    code: hsCode.value,
    nombre: Number(hsNombre.value),
    mois: Number(mois.value),
    annee: String(annee.value)
  }
  if (await appliquerAuxCibles(id => post(`/contrats/${id}/heures-supplementaires`, payload))) {
    hsModalOpen.value = false
    hsNombre.value = 0
  }
}

const handleAddAbsence = async () => {
  if (!absDateDebut.value || !absDateFin.value) {
    toast.add({ title: 'Validation', description: 'Les dates de début et de fin sont obligatoires.', color: 'warning' })
    return
  }
  const payload = {
    code: absCode.value,
    date_debut: new Date(absDateDebut.value).toISOString(),
    date_fin: new Date(absDateFin.value).toISOString(),
    nbr_heure_by_user: Number(absNbrHeure.value),
    nbr_jour_by_user: Number(absNbrJour.value),
    mois: Number(mois.value),
    annee: String(annee.value)
  }
  if (await appliquerAuxCibles(id => post(`/contrats/${id}/absences`, payload))) {
    absModalOpen.value = false
    absDateDebut.value = ''
    absDateFin.value = ''
    absNbrHeure.value = 0
    absNbrJour.value = 0
  }
}

const handleAddPrime = async () => {
  if (primeMontant.value <= 0) {
    toast.add({ title: 'Validation', description: 'Le montant de la prime doit être supérieur à 0.', color: 'warning' })
    return
  }
  const payload = {
    code: primeCode.value,
    libelle: primeLibelle.value || primeCode.value,
    montant: Number(primeMontant.value),
    base: primeMode.value === 'calcul' ? (Number(primeBase.value) || null) : null,
    taux: primeMode.value === 'calcul' ? (Number(primeTaux.value) || null) : null,
    mois: Number(mois.value),
    annee: String(annee.value),
    est_persistant: primeEstPersistant.value,
    frais_justifies: primeJustifiee.value,
    nombre: Number(primeNombre.value) || null
  }
  if (await appliquerAuxCibles(id => post(`/contrats/${id}/primes`, payload))) {
    primeModalOpen.value = false
    primeLibelle.value = ''
    primeMontant.value = 0
    primeBase.value = 0
    primeTaux.value = 0
    primeEstPersistant.value = false
    primeJustifiee.value = false
    primeNombre.value = null
  }
}

const handleSaveAcompte = async () => {
  if (await appliquerAuxCibles(null, Number(acompteMontant.value))) {
    acompteModalOpen.value = false
  }
}

// Saisie groupée : un bulletin validé n'est plus modifiable, ses salariés sont
// donc écartés de la sélection.
const ouvrirPourSelection = (selection, ouvrir) => {
  const modifiables = selection.filter(contratId => bulletinsMap.value[contratId]?.statut !== 'valide')
  if (modifiables.length === 0) {
    toast.add({
      title: 'Info',
      description: 'Les bulletins sélectionnés sont tous validés : aucune variable ne peut y être ajoutée.',
      color: 'warning'
    })
    return
  }
  const ecartes = selection.length - modifiables.length
  if (ecartes > 0) {
    toast.add({
      title: 'Sélection ajustée',
      description: `${ecartes} bulletin(s) validé(s) écarté(s) de la saisie.`,
      color: 'info'
    })
  }
  ouvrir(modifiables)
}

/** Menu « Saisies » de la barre d'actions groupées : le même que sur chaque ligne. */
const menuSaisieGroupee = selection => [[
  { label: 'Ajouter une prime', icon: 'i-lucide-gift', onSelect: () => ouvrirPourSelection(selection, openPrimeModal) },
  { label: 'Déclarer une absence', icon: 'i-lucide-calendar-x', onSelect: () => ouvrirPourSelection(selection, openAbsModal) },
  { label: 'Ajouter des heures sup', icon: 'i-lucide-clock', onSelect: () => ouvrirPourSelection(selection, openHsModal) },
  { label: 'Saisir un acompte', icon: 'i-lucide-banknote', onSelect: () => ouvrirPourSelection(selection, openAcompteModal) }
]]

defineExpose({ openPrimeModal, openAbsModal, openHsModal, openAcompteModal, menuSaisieGroupee })

onMounted(fetchPlanPaie)
</script>

<template>
  <div>
  <!-- Modals for adding variables -->

  <!-- Modal: Overtime -->
  <Dialog v-model:visible="hsModalOpen" header="Saisir des Heures Supplémentaires" modal :draggable="false" dismissable-mask class="w-[32rem] max-w-[calc(100vw-2rem)]">
    <template #container>
      <div class="p-6 space-y-4 rounded-xl bg-white border border-slate-200">
        <h2 class="text-lg font-bold text-navy-900 border-b border-slate-200 pb-2 uppercase tracking-wider">Nouvelle Heure Supp.{{ libelleCibles }}</h2>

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
          <button type="button" @click="handleAddHeureSupp" :disabled="enCours" class="disabled:opacity-60 disabled:cursor-wait px-4 py-2 text-sm font-bold bg-green-600 hover:bg-green-700 text-white rounded-lg shadow-flat transition-colors uppercase tracking-wider cursor-pointer">
            {{ enCours ? 'Recalcul…' : 'Enregistrer et Recalculer' }}
          </button>
        </div>
      </div>
    </template>
  </Dialog>

  <!-- Modal: Absence -->
  <Dialog v-model:visible="absModalOpen" header="Saisir une Absence / Congé" modal :draggable="false" dismissable-mask class="w-[32rem] max-w-[calc(100vw-2rem)]">
    <template #container>
      <div class="p-6 space-y-4 rounded-xl bg-white border border-slate-200">
        <h2 class="text-lg font-bold text-navy-900 border-b border-slate-200 pb-2 uppercase tracking-wider">Saisir Absence{{ libelleCibles }}</h2>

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
          <button type="button" @click="handleAddAbsence" :disabled="enCours" class="disabled:opacity-60 disabled:cursor-wait px-4 py-2 text-sm font-bold bg-green-600 hover:bg-green-700 text-white rounded-lg shadow-flat transition-colors uppercase tracking-wider cursor-pointer">
            {{ enCours ? 'Recalcul…' : 'Enregistrer et Recalculer' }}
          </button>
        </div>
      </div>
    </template>
  </Dialog>

  <!-- Modal: Prime -->
  <Dialog v-model:visible="primeModalOpen" header="Saisir une Prime" modal :draggable="false" dismissable-mask class="w-[32rem] max-w-[calc(100vw-2rem)]">
    <template #container>
      <div class="p-6 space-y-4 rounded-xl bg-white border border-slate-200">
        <h2 class="text-lg font-bold text-navy-900 border-b border-slate-200 pb-2 uppercase tracking-wider">Nouvelle Prime{{ libelleCibles }}</h2>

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
          </div>
          <PrimeRegime v-model:justifie="primeJustifiee" v-model:nombre="primeNombre" :rubrique="primeRubrique" class="col-span-2" />
          <div class="flex items-center space-x-2 pt-2">
            <Checkbox v-model="primeEstPersistant" id="prime_est_persistant" binary />
            <label for="prime_est_persistant" class="text-xs font-semibold uppercase tracking-wider text-slate-500 cursor-pointer">
              Répéter les mois suivants (Persistant)
            </label>
          </div>
        </div>

        <div class="flex justify-end space-x-3 pt-4 border-t border-slate-200">
          <button type="button" @click="primeModalOpen = false" class="px-4 py-2 border-2 border-slate-200 text-sm font-bold rounded-lg hover:bg-slate-50 text-slate-700 transition-colors uppercase tracking-wider cursor-pointer">
            Annuler
          </button>
          <button type="button" @click="handleAddPrime" :disabled="enCours" class="disabled:opacity-60 disabled:cursor-wait px-4 py-2 text-sm font-bold bg-green-600 hover:bg-green-700 text-white rounded-lg shadow-flat transition-colors uppercase tracking-wider cursor-pointer">
            {{ enCours ? 'Recalcul…' : 'Enregistrer et Recalculer' }}
          </button>
        </div>
      </div>
    </template>
  </Dialog>

  <!-- Modal: Acompte -->
  <Dialog v-model:visible="acompteModalOpen" header="Définir un Acompte" modal :draggable="false" dismissable-mask class="w-[32rem] max-w-[calc(100vw-2rem)]">
    <template #container>
      <div class="p-6 space-y-4 rounded-xl bg-white border border-slate-200">
        <h2 class="text-lg font-bold text-navy-900 border-b border-slate-200 pb-2 uppercase tracking-wider">Acompte sur salaire{{ libelleCibles }}</h2>

        <div class="space-y-4">
          <div>
            <label class="block text-xs font-bold uppercase tracking-wider text-slate-500">Montant de l'acompte (FCFA)</label>
            <InputText v-model.number="acompteMontant" type="number" class="mt-1 block w-full px-3 py-2 border border-slate-350 rounded-lg text-sm font-mono focus:ring-green-500 focus:border-green-500 bg-white" />
            <p class="text-[10px] text-slate-500 mt-1">Sera déduit directement du salaire net à payer. Les demandes d'acompte validées s'ajoutent automatiquement.</p>
            <p v-if="enGroupe" class="text-[10px] text-slate-500 mt-1">Le même montant remplacera l'acompte de chaque salarié sélectionné.</p>
          </div>
        </div>

        <div class="flex justify-end space-x-3 pt-4 border-t border-slate-200">
          <button type="button" @click="acompteModalOpen = false" class="px-4 py-2 border-2 border-slate-200 text-sm font-bold rounded-lg hover:bg-slate-50 text-slate-700 transition-colors uppercase tracking-wider cursor-pointer">
            Annuler
          </button>
          <button type="button" @click="handleSaveAcompte" :disabled="enCours" class="disabled:opacity-60 disabled:cursor-wait px-4 py-2 text-sm font-bold bg-green-600 hover:bg-green-700 text-white rounded-lg shadow-flat transition-colors uppercase tracking-wider cursor-pointer">
            {{ enCours ? 'Recalcul…' : 'Enregistrer et Recalculer' }}
          </button>
        </div>
      </div>
    </template>
  </Dialog>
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

