<script setup>
/**
 * Reprise des congés d'un autre logiciel : solde au 31 décembre précédent et
 * jours déjà pris dans l'année. Remplace la saisie de tout l'historique.
 */
const props = defineProps({
  contratId: { type: [String, Number], required: true }
})

const { get, put } = useApi()
const toast = useToast()

const annee = ref(new Date().getFullYear())
const solde = ref(null)
const pris = ref(null)
const enCours = ref(false)

const appliquer = (reprise) => {
  if (reprise) annee.value = reprise.annee
  solde.value = reprise?.solde ?? null
  pris.value = reprise?.pris ?? null
}

const nombreOuVide = (v) => (v === '' || v === null || v === undefined ? null : Number(v))

const charger = async () => {
  try {
    appliquer(await get(`/contrats/${props.contratId}/reprise-conges`))
  } catch (e) {
    console.error('Chargement de la reprise des congés impossible :', e)
  }
}

const enregistrer = async () => {
  enCours.value = true
  try {
    appliquer(await put(`/contrats/${props.contratId}/reprise-conges`, {
      annee: Number(annee.value),
      solde: nombreOuVide(solde.value),
      pris: nombreOuVide(pris.value)
    }))
    toast.add({ title: 'Reprise des congés enregistrée', color: 'success' })
  } catch (e) {
    console.error('Enregistrement de la reprise des congés impossible :', e)
  } finally {
    enCours.value = false
  }
}

onMounted(charger)
</script>

<template>
  <div class="bg-white border border-slate-200 rounded-xl p-6 shadow-sm space-y-4">
    <h3 class="text-sm font-bold text-navy-900 border-b border-slate-100 pb-2">Reprise des congés</h3>
    <p class="text-xs text-slate-500">
      À remplir si le salarié vient d'un autre logiciel. Laissez vide sinon.
    </p>

    <form class="space-y-3" @submit.prevent="enregistrer">
      <div>
        <label for="reprise-annee" class="block text-xs font-semibold text-slate-500">Année de reprise</label>
        <InputText id="reprise-annee" v-model.number="annee" type="number" min="2000" max="2100" required class="mt-1 block w-full px-3 py-2 border border-slate-300 rounded-lg text-sm font-mono" />
      </div>
      <div>
        <label for="reprise-solde" class="block text-xs font-semibold text-slate-500">Jours restants au 31/12/{{ (Number(annee) || 1) - 1 }}</label>
        <InputText id="reprise-solde" v-model.number="solde" type="number" step="0.01" class="mt-1 block w-full px-3 py-2 border border-slate-300 rounded-lg text-sm font-mono" />
        <p class="text-[10px] text-slate-500 mt-1">Remplace tout l'historique antérieur à {{ annee }}.</p>
      </div>
      <div>
        <label for="reprise-pris" class="block text-xs font-semibold text-slate-500">Jours pris en {{ annee }} avant l'arrivée dans PayOHADA</label>
        <InputText id="reprise-pris" v-model.number="pris" type="number" step="0.01" min="0" class="mt-1 block w-full px-3 py-2 border border-slate-300 rounded-lg text-sm font-mono" />
        <p class="text-[10px] text-slate-500 mt-1">Seulement s'ils ne sont pas déjà saisis dans les absences du salarié.</p>
      </div>
      <button
        type="submit"
        :disabled="enCours"
        class="w-full px-4 py-2.5 bg-green-600 hover:bg-green-700 disabled:opacity-60 text-white font-semibold rounded-lg text-xs transition-colors"
      >
        {{ enCours ? 'Enregistrement…' : 'Enregistrer' }}
      </button>
    </form>
  </div>
</template>
