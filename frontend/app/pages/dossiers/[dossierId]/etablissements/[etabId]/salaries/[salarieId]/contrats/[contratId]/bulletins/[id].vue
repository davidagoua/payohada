<script setup>
const route = useRoute()
const router = useRouter()
const { get, put, post, delete: apiDelete } = useApi()
const toast = useToast()

const dossierId = route.params.dossierId
const etabId = route.params.etabId
const salarieId = route.params.salarieId
const contratId = route.params.contratId
const bulletinId = route.params.id

// Context & Data states
const loading = ref(true)
const currentDossier = useState('current-dossier')
const etablissement = ref(null)
const salarie = ref(null)
const contrat = ref(null)
const bulletin = ref(null)

// Acompte du bulletin (saisi dans BulletinSaisieVariables, utilisé au recalcul)
const acompteMontant = ref(0)
// Fenêtres de saisie des variables
const saisie = ref(null)


const fetchDetails = async () => {
  loading.value = true
  try {
    // 1. Fetch Dossier Context
    if (!currentDossier.value) {
      currentDossier.value = await get(`/dossiers/${dossierId}`)
    }
    
    // 2. Fetch Etablissement
    etablissement.value = await get(`/etablissements/${etabId}`)
    
    // 3. Fetch Salarie
    salarie.value = await get(`/salaries/${salarieId}`)
    
    // 4. Fetch Contrat
    contrat.value = await get(`/contrats/${contratId}`)
    
    // 5. Fetch Bulletin details (includes lines and cumuls)
    bulletin.value = await get(`/bulletins/${route.params.id}`)

    // Find Acompte from lines
    const acompteLine = (bulletin.value.lignes || []).find(l => l.code === 'ACOMPTE')
    if (acompteLine) {
      acompteMontant.value = acompteLine.montant_cs || 0
    } else {
      acompteMontant.value = 0
    }

    // 7. Fetch all contract bulletins (for switcher)
    await fetchAllBulletins()

    // 8. Variables de la période : chargées par BulletinVariablesActives
  } catch (e) {
    console.error("Error loading payslip details:", e)
    router.push(`/dossiers/${dossierId}/etablissements/${etabId}/salaries/${salarieId}/contrats/${contratId}`)
  } finally {
    loading.value = false
  }
}

const handleRecalculate = async () => {
  try {
    const payload = {
      contrat_id: Number(contratId),
      mois: Number(bulletin.value.mois),
      annee: Number(bulletin.value.annee),
      acompte: Number(acompteMontant.value),
      commentaire: "Recalculé suite à modification des variables"
    }
    const res = await post('/bulletins/calculer', payload)
    if (res) {
      toast.add({
        title: 'Bulletin Recalculé',
        description: 'Les modifications ont été prises en compte.',
        color: 'success'
      })
      await fetchDetails()
    }
  } catch (e) {
    console.error(e)
  }
}


const handleValidate = async () => {
  if (!confirm('Êtes-vous sûr de vouloir valider définitivement ce bulletin ? Il ne pourra plus être modifié ni supprimé.')) return
  try {
    const res = await put(`/bulletins/${route.params.id}/valider`)
    if (res) {
      toast.add({
        title: 'Bulletin Validé',
        description: 'Le bulletin a été validé définitivement.',
        color: 'success'
      })
      await fetchDetails()
    }
  } catch (e) {
    console.error(e)
  }
}

const handleDelete = async () => {
  if (!confirm('Supprimer définitivement ce bulletin ?')) return
  try {
    await apiDelete(`/bulletins/${route.params.id}`)
    toast.add({
      title: 'Bulletin Supprimé',
      description: 'Le bulletin de salaire a été supprimé.',
      color: 'success'
    })
    router.push(`/dossiers/${dossierId}/etablissements/${etabId}/salaries/${salarieId}/contrats/${contratId}`)
  } catch (e) {
    console.error(e)
  }
}

const canInvalidate = computed(() => {
  if (!bulletin.value || bulletin.value.statut !== 'valide') return false
  
  const currentYear = Number(bulletin.value.annee)
  const currentMonth = Number(bulletin.value.mois)
  
  const hasLater = (allBulletins.value || []).some(b => {
    if (b.id === bulletin.value.id || b.statut !== 'valide') return false
    const y = Number(b.annee)
    const m = Number(b.mois)
    return y > currentYear || (y === currentYear && m > currentMonth)
  })
  
  return !hasLater
})

const handleInvalidate = async () => {
  if (!confirm('Dé-valider ce bulletin de paie ? Il repassera à l\'état brouillon et pourra à nouveau être modifié.')) return
  try {
    const res = await put(`/bulletins/${route.params.id}/invalider`)
    if (res) {
      toast.add({
        title: 'Bulletin Dé-validé',
        description: 'Le bulletin est repassé à l\'état brouillon.',
        color: 'success'
      })
      await fetchDetails()
    }
  } catch (e) {
    console.error(e)
  }
}

const triggerPrint = () => {
  window.print()
}

/**
 * Télécharge le bulletin au format Sage Saari, en PDF.
 * C'est exactement le document joint lorsque le bulletin est envoyé par email.
 */
const telechargerPdf = async () => {
  try {
    const config = useRuntimeConfig()
    const { jetonValide } = useAuth()
    const apiBase = resoudreApiBase(config.public.apiBase)
    const reponse = await fetch(`${apiBase}/bulletins/${bulletinId}/pdf`, {
      headers: { Authorization: `Bearer ${await jetonValide()}` }
    })
    if (!reponse.ok) throw new Error(`HTTP ${reponse.status}`)

    const blob = await reponse.blob()
    const lien = document.createElement('a')
    lien.href = URL.createObjectURL(blob)
    lien.download = `bulletin_paie_${salarie.value?.matricule || bulletinId}_`
      + `${String(bulletin.value?.mois || 0).padStart(2, '0')}-${bulletin.value?.annee || ''}.pdf`
    lien.click()
    URL.revokeObjectURL(lien.href)
    toast.add({
      title: 'Bulletin PDF téléchargé',
      description: 'Document au format Sage Saari, identique à la pièce jointe envoyée par email.',
      color: 'success'
    })
  } catch (e) {
    console.error('Erreur de téléchargement du PDF :', e)
    toast.add({
      title: 'Téléchargement impossible',
      description: 'La génération du bulletin PDF a échoué.',
      color: 'danger'
    })
  }
}


const allBulletins = ref([])
const selectedYear = ref(null)

const fetchAllBulletins = async () => {
  try {
    const data = await get(`/dossiers/${dossierId}/bulletins?contrat_id=${contratId}`)
    allBulletins.value = data || []
    if (bulletin.value) {
      selectedYear.value = Number(bulletin.value.annee)
    }
  } catch (e) {
    console.error("Error loading all bulletins:", e)
  }
}

const years = computed(() => {
  const yList = (allBulletins.value || []).map(b => Number(b.annee))
  if (bulletin.value && !yList.includes(Number(bulletin.value.annee))) {
    yList.push(Number(bulletin.value.annee))
  }
  return [...new Set(yList)].sort((a, b) => b - a)
})

const getShortMonthLabel = (m) => {
  const months = ['Jan', 'Fév', 'Mar', 'Avr', 'Mai', 'Jun', 'Jui', 'Aoû', 'Sep', 'Oct', 'Nov', 'Déc']
  return months[m - 1]
}

const hasBulletin = (year, month) => {
  return (allBulletins.value || []).some(b => Number(b.annee) === Number(year) && Number(b.mois) === Number(month))
}

const isCurrentBulletin = (year, month) => {
  if (!bulletin.value) return false
  return Number(bulletin.value.annee) === Number(year) && Number(bulletin.value.mois) === Number(month)
}

const goToBulletin = (year, month) => {
  const match = (allBulletins.value || []).find(b => Number(b.annee) === Number(year) && Number(b.mois) === Number(month))
  if (match) {
    router.push(`/dossiers/${dossierId}/etablissements/${etabId}/salaries/${salarieId}/contrats/${contratId}/bulletins/${match.id}`)
  }
}

watch(() => route.params.id, (newId) => {
  if (newId) {
    fetchDetails()
  }
})

onMounted(() => {
  fetchDetails()
})
</script>

<template>
  <div v-if="loading" class="flex flex-col items-center justify-center py-20 space-y-4 no-print">
    <Icon name="i-lucide-loader-2" class="w-8 h-8 animate-spin text-green-600" />
    <span class="text-sm text-slate-500 font-medium">Chargement du bulletin de paie...</span>
  </div>

  <div v-else-if="bulletin" class="space-y-6">
    
    <!-- Switcher / Navigation de période (Caché à l'impression) -->
    <div class="bg-white border-2 border-slate-200 p-4 shadow-flat flex flex-col sm:flex-row justify-between items-center gap-4 no-print border-t-4 border-t-navy-900 rounded-lg">
      <div class="flex items-center space-x-3 w-full sm:w-auto">
        <span class="text-xs font-bold uppercase tracking-wider text-slate-500 min-w-max">Année :</span>
        <Select
          v-model="selectedYear"
          class="text-sm"
          :options="[
            ...years.map(y => ({ label: `${y}`, value: y }))
          ]"
          option-label="label"
          option-value="value"
        />
      </div>
      
      <div class="flex flex-wrap gap-1.5 w-full sm:w-auto justify-start sm:justify-end">
        <button 
          v-for="m in 12" 
          :key="m"
          @click="goToBulletin(selectedYear, m)"
          :disabled="!hasBulletin(selectedYear, m)"
          class="px-2.5 py-1.5 text-xs font-bold uppercase tracking-wider border transition-all rounded-lg cursor-pointer"
          :class="[
            isCurrentBulletin(selectedYear, m)
              ? 'bg-green-600 border-green-600 text-white shadow-flat'
              : hasBulletin(selectedYear, m)
                ? 'bg-white border-slate-200 hover:bg-slate-50 text-slate-800 hover:border-slate-350 shadow-sm'
                : 'bg-gray-700 border-slate-100 text-slate-300 cursor-not-allowed opacity-50'
          ]"
        >
          {{ getShortMonthLabel(m) }}
        </button>
      </div>
    </div>

    <!-- Action Bar (Hidden on Print) -->
    <div class="bg-white border-2 border-slate-200 rounded-lg p-4 shadow-flat flex flex-col sm:flex-row justify-between items-center gap-4 no-print border-t-4 border-t-navy-900">
      <div class="flex items-center space-x-3">
        <NuxtLink 
          :to="`/dossiers/${dossierId}/etablissements/${etabId}?tab=bulletins`"
          class="p-2 border-2 border-slate-200 rounded-lg hover:bg-slate-50 text-slate-700 transition-colors"
        >
          <Icon name="i-lucide-arrow-left" class="w-4 h-4" />
        </NuxtLink>
        <div>
          <h1 class="text-lg font-bold text-navy-900 leading-tight uppercase">
            Bulletin {{ libellePeriode(bulletin.mois, bulletin.annee) }}
          </h1>
          <p class="text-xs text-slate-500 uppercase">
            Salarié : {{ salarie?.prenom }} {{ salarie?.nom?.toUpperCase() }} | Statut : 
            <span class="font-bold" :class="bulletin.statut === 'valide' ? 'text-green-600' : 'text-yellow-600'">
              {{ bulletin.statut }}
            </span>
          </p>
        </div>
      </div>

      <div class="flex space-x-3 w-full sm:w-auto justify-end">
        <button 
          v-if="bulletin.statut !== 'valide'"
          @click="handleRecalculate"
          class="px-4 py-2 border-2 border-slate-200 text-sm font-bold rounded-lg hover:bg-slate-50 text-slate-700 transition-colors flex items-center gap-1.5 uppercase tracking-wider cursor-pointer shadow-flat-hover shadow-flat-active"
        >
          <Icon name="i-lucide-refresh-cw" class="w-4 h-4 text-green-600" />
          Recalculer
        </button>
        <button 
          v-if="bulletin.statut !== 'valide'"
          @click="handleDelete"
          class="px-4 py-2 border-2 border-red-200 text-sm font-bold rounded-lg hover:bg-red-50 text-red-650 transition-colors flex items-center gap-1.5 uppercase tracking-wider cursor-pointer shadow-flat-hover shadow-flat-active"
        >
          <Icon name="i-lucide-trash-2" class="w-4 h-4" />
          Supprimer
        </button>
        <button 
          v-if="bulletin.statut !== 'valide'"
          @click="handleValidate"
          class="px-4 py-2 bg-yellow-600 hover:bg-yellow-700 text-white text-sm font-bold rounded-lg shadow-flat transition-colors flex items-center gap-1.5 uppercase tracking-wider cursor-pointer shadow-flat-hover shadow-flat-active"
        >
          <Icon name="i-lucide-check-circle" class="w-4 h-4" />
          Valider
        </button>
        <button 
          v-if="canInvalidate"
          @click="handleInvalidate"
          class="px-4 py-2 bg-red-600 hover:bg-red-700 text-white text-sm font-bold rounded-lg shadow-flat transition-colors flex items-center gap-1.5 uppercase tracking-wider cursor-pointer shadow-flat-hover shadow-flat-active"
        >
          <Icon name="i-lucide-x-circle" class="w-4 h-4" />
          Dé-valider
        </button>

        <button 
          v-show="false"
          @click="triggerPrint"
          class="px-4 py-2 bg-green-600 hover:bg-green-700 text-white text-sm font-bold rounded-lg shadow-flat transition-colors flex items-center gap-1.5 uppercase tracking-wider cursor-pointer shadow-flat-hover shadow-flat-active"
        >
          <Icon name="i-lucide-printer" class="w-4 h-4" />
          Imprimer
        </button>
        <!-- Bulletin officiel au format Sage Saari (document destiné au salarié) -->
        <button
          @click="router.push(`/dossiers/${dossierId}/etablissements/${etabId}/print-bulletins?ids=${bulletinId}`)"
          class="px-4 py-2 border-2 border-slate-800 text-slate-800 hover:bg-slate-800 hover:text-white text-sm font-bold rounded-lg transition-colors flex items-center gap-1.5 uppercase tracking-wider cursor-pointer"
        >
          <Icon name="i-lucide-file-text" class="w-4 h-4" />
          Imprimer
        </button>
        <!-- PDF : exactement le document joint lorsque le bulletin est envoyé par email -->
        <button
          v-show="false"
          @click="telechargerPdf"
          class="px-4 py-2 bg-slate-800 hover:bg-slate-900 text-white text-sm font-bold rounded-lg transition-colors flex items-center gap-1.5 uppercase tracking-wider cursor-pointer"
        >
          <Icon name="i-lucide-download" class="w-4 h-4" />
          Bulletin PDF
        </button>
      </div>
    </div>

    <!-- Variable Entry Toolbar (Hidden on Print) -->
    <div v-if="bulletin.statut !== 'valide'" class="bg-white border-2 border-slate-200 p-4 shadow-flat flex flex-wrap gap-3 no-print border-t-4 border-t-navy-900">
      <span class="text-xs font-bold uppercase tracking-wider text-slate-500 w-full mb-1">Modifier le Bulletin (Saisie de Variables) :</span>
      
      <button 
        @click="saisie?.ouvrir('hs')"
        class="px-3.5 py-2 bg-slate-100 hover:bg-slate-200 text-slate-850 text-xs font-bold uppercase tracking-wider transition-all flex items-center gap-1.5 border border-slate-350 rounded-lg shadow-flat-hover shadow-flat-active cursor-pointer"
      >
        <Icon name="i-lucide-plus-circle" class="w-4 h-4 text-green-600" />
        Saisir Heure Supp
      </button>

      <button 
        @click="saisie?.ouvrir('absence')"
        class="px-3.5 py-2 bg-slate-100 hover:bg-slate-200 text-slate-850 text-xs font-bold uppercase tracking-wider transition-all flex items-center gap-1.5 border border-slate-350 rounded-lg shadow-flat-hover shadow-flat-active cursor-pointer"
      >
        <Icon name="i-lucide-minus-circle" class="w-4 h-4 text-red-650" />
        Saisir Absence
      </button>

      <button 
        @click="saisie?.ouvrir('prime')"
        class="px-3.5 py-2 bg-slate-100 hover:bg-slate-200 text-slate-850 text-xs font-bold uppercase tracking-wider transition-all flex items-center gap-1.5 border border-slate-350 rounded-lg shadow-flat-hover shadow-flat-active cursor-pointer"
      >
        <Icon name="i-lucide-award" class="w-4 h-4 text-navy-700" />
        Saisir Prime
      </button>

      <button 
        @click="saisie?.ouvrir('acompte')"
        class="px-3.5 py-2 bg-slate-100 hover:bg-slate-200 text-slate-850 text-xs font-bold uppercase tracking-wider transition-all flex items-center gap-1.5 border border-slate-350 rounded-lg shadow-flat-hover shadow-flat-active cursor-pointer"
      >
        <Icon name="i-lucide-banknote" class="w-4 h-4 text-amber-600" />
        Définir Acompte
      </button>

      <button 
        @click="saisie?.ouvrir('option')"
        class="px-3.5 py-2 bg-slate-100 hover:bg-slate-200 text-slate-850 text-xs font-bold uppercase tracking-wider transition-all flex items-center gap-1.5 border border-slate-350 rounded-lg shadow-flat-hover shadow-flat-active cursor-pointer"
      >
        <Icon name="i-lucide-plus-circle" class="w-4 h-4 text-navy-700" />
        Saisir Option / Avantage
      </button>
    </div>

    <!-- Official Printable Payslip Container -->
    <BulletinFiche :bulletin="bulletin" :contrat="contrat" :etablissement="etablissement" :salarie="salarie" @saisir="saisie?.ouvrir($event)" />

    <!-- Variables actives sur la période (Caché à l'impression) -->
    <BulletinVariablesActives :contrat-id="contratId" :salarie-id="salarieId" :bulletin="bulletin" :contrat="contrat" @recalculer="handleRecalculate" />

    <!-- Raccourcis fiche salarié & contrat (Caché à l'impression) -->
    <div class="bg-white border-2 border-slate-200 p-4 shadow-flat flex flex-col sm:flex-row justify-between items-center gap-4 no-print border-t-4 border-t-navy-900 rounded-lg">
      <div class="flex items-center space-x-2">
        <Icon name="i-lucide-link" class="w-4 h-4 text-slate-500" />
        <span class="text-xs font-bold uppercase tracking-wider text-slate-500">Raccourcis :</span>
      </div>
      <div class="flex flex-wrap gap-3 w-full sm:w-auto justify-start sm:justify-end">
        <NuxtLink 
          :to="`/dossiers/${dossierId}/etablissements/${etabId}/salaries/${salarieId}`"
          class="px-4 py-2 border-2 border-slate-200 text-xs font-bold uppercase tracking-wider rounded-lg hover:bg-slate-50 text-slate-700 transition-colors flex items-center gap-1.5 cursor-pointer shadow-flat-hover shadow-flat-active"
        >
          <Icon name="i-lucide-user" class="w-4 h-4 text-navy-700" />
          Fiche Salarié
        </NuxtLink>
        <NuxtLink 
          :to="`/dossiers/${dossierId}/etablissements/${etabId}/salaries/${salarieId}/contrats/${contratId}`"
          class="px-4 py-2 border-2 border-slate-200 text-xs font-bold uppercase tracking-wider rounded-lg hover:bg-slate-50 text-slate-700 transition-colors flex items-center gap-1.5 cursor-pointer shadow-flat-hover shadow-flat-active"
        >
          <Icon name="i-lucide-file-text" class="w-4 h-4 text-navy-700" />
          Fiche Contrat
        </NuxtLink>
      </div>
    </div>

    <!-- Fenêtres de saisie des variables -->
    <BulletinSaisieVariables ref="saisie" v-model:acompte="acompteMontant" :contrat-id="contratId" :bulletin="bulletin" :contrat="contrat" @recalculer="handleRecalculate" />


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

@media print {
  :deep(.no-print) {
    display: none !important;
  }
  :deep(.print-payslip) {
    border: none !important;
    box-shadow: none !important;
    padding: 0 !important;
    max-w: 100% !important;
    background: white !important;
    color: black !important;
  }
  body {
    background-color: white !important;
  }
}
</style>
