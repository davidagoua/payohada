<script setup>
/**
 * Départ du salarié et solde de tout compte : déclaration de sortie,
 * indemnités, annulation. Rechargé à chaque mise à jour du contrat ; émet
 * `modifie` après une modification, pour que la page recharge le contrat.
 */
const props = defineProps({
  contrat: { type: Object, required: true },
  contratId: { type: [String, Number], required: true },
  dossierId: { type: [String, Number], required: true },
  etabId: { type: [String, Number], required: true },
  salarieId: { type: [String, Number], required: true }
})
const emit = defineEmits(['modifie'])

const { get, post, put, delete: apiDelete } = useApi()
const toast = useToast()

// Departure & STC State
const departSalarie = ref(null)
const soldeToutCompte = ref(null)
const showDepartModal = ref(false)

const departDateSortie = ref('')
// Démission par défaut (codes de motif communs avec l'API : utils/departSalarie)
const departMotifSortie = ref(59)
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

const fetchDepartInfo = async () => {
  try {
    const dep = await get(`/contrats/${props.contratId}/depart`)
    departSalarie.value = dep
    if (dep) {
      departDateSortie.value = dep.date_sortie || ''
      departMotifSortie.value = dep.motif_sortie || 59
      departDernierJourTravaille.value = dep.dernier_jour_travaille || ''
      departMaintienAffiliation.value = dep.maintien_affiliation || false
      departCommentaire.value = dep.commentaire || ''

      const stcData = await get(`/contrats/${props.contratId}/solde-tout-compte`)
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
    const res = await post(`/contrats/${props.contratId}/depart`, payload)
    if (res) {
      toast.add({
        title: 'Départ enregistré',
        description: 'Le départ du salarié a été enregistré avec succès.',
        color: 'success'
      })
      showDepartModal.value = false
      emit('modifie')
    }
  } catch (e) {
    console.error("Error declaring departure:", e)
  }
}

const handleCancelDepart = async () => {
  if (!confirm('Êtes-vous sûr de vouloir annuler le départ de ce salarié ? Cela réactivera le contrat et supprimera le Solde de Tout Compte.')) return
  try {
    await apiDelete(`/contrats/${props.contratId}/depart`)
    toast.add({
      title: 'Départ annulé',
      description: 'Le départ a été annulé et le contrat est repassé à l\'état actif.',
      color: 'success'
    })
    departSalarie.value = null
    soldeToutCompte.value = null
    emit('modifie')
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
    const res = await put(`/contrats/${props.contratId}/solde-tout-compte`, payload)
    if (res) {
      toast.add({
        title: 'Solde Tout Compte mis à jour',
        description: 'Les montants du Solde de Tout Compte ont été enregistrés.',
        color: 'success'
      })
      emit('modifie')
    }
  } catch (e) {
    console.error("Error saving STC:", e)
  } finally {
    savingStc.value = false
  }
}

const getMotifLabel = (code) => {
  const motif = MOTIFS_SORTIE.find(m => m.code === Number(code))
  return motif ? motif.libelle : 'Non spécifié'
}

const optionsMotifs = MOTIFS_SORTIE.map(m => ({ label: libelleMotifSortie(m), value: m.code }))

watch(() => props.contrat, () => fetchDepartInfo(), { immediate: true })
</script>

<template>
  <div>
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
            :options="optionsMotifs"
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
