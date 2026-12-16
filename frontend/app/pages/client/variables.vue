<script setup>
const { user, jetonValide } = useAuth()
const { get, post, del } = useApi()
const toast = useToast()
const config = useRuntimeConfig()
const apiBase = resoudreApiBase(config.public.apiBase)

const loading = ref(true)
const dossier = ref(null)
const selectedMois = ref(new Date().getMonth() + 1)
const selectedAnnee = ref(String(new Date().getFullYear()))
const searchQuery = ref('')

const periodeStatut = ref({ statut: 'saisie_en_cours' })
const salariesRows = ref([])

// Modals state
const hsModalOpen = ref(false)
const absenceModalOpen = ref(false)
const primeModalOpen = ref(false)
const transmitModalOpen = ref(false)
const excelImportModalOpen = ref(false)

// Salariés visés par la modale ouverte : un seul depuis sa ligne, plusieurs
// depuis la barre d'actions groupées.
const cibles = ref([])
const libelleCibles = computed(() => {
  if (cibles.value.length > 1) return `${cibles.value.length} salariés sélectionnés`
  const ligne = cibles.value[0]
  return ligne ? `Salarié : ${ligne.nom} ${ligne.prenom} (${ligne.matricule})` : ''
})
const enregistrementEnCours = ref(false)

// Contrats cochés dans la grille
const selection = ref([])

// Form states
const hsForm = ref({ code: 'HS_15', nombre: 1 })
const absenceForm = ref({
  code: 'CP',
  date_debut: '',
  date_fin: '',
  nbr_jour_by_user: 1,
  nbr_heure_by_user: 0
})
// `libelle` : texte proposé sur le bulletin quand ce type est choisi.
const TYPES_PRIMES = [
  { label: 'Prime de rendement / performance', value: 'PRIME_RENDEMENT', libelle: 'Prime de rendement' },
  { label: 'Indemnité de transport exceptionnelle', value: 'PRIME_TRANSPORT', libelle: 'Indemnité de transport exceptionnelle' },
  { label: 'Prime de panier / repas', value: 'PRIME_PANIER', libelle: 'Prime de panier' },
  { label: 'Prime de salissure', value: 'PRIME_SALISSURE', libelle: 'Prime de salissure' },
  { label: 'Prime exceptionnelle', value: 'PRIME_EXC', libelle: 'Prime exceptionnelle' },
  { label: 'Gratification / 13e mois', value: 'GRATIFICATION', libelle: 'Gratification / 13e mois' },
  { label: 'Acompte sur salaire (Déduction)', value: 'AVANCE_ACOMPTE', libelle: 'Acompte sur salaire' }
]
const libelleDuType = code => TYPES_PRIMES.find(t => t.value === code)?.libelle || code
const primeForm = ref({
  code: 'PRIME_RENDEMENT',
  montant: 0,
  libelle: 'Prime de rendement',
  nombre: null
})
// Le libellé suit le type de prime, sauf s'il a été personnalisé.
watch(() => primeForm.value.code, (code, ancien) => {
  const saisi = (primeForm.value.libelle || '').trim()
  if (!saisi || saisi === libelleDuType(ancien)) primeForm.value.libelle = libelleDuType(code)
})
const transmitNotes = ref('')
const transmitting = ref(false)
const excelImporting = ref(false)
const excelExporting = ref(false)

const months = [
  { value: 1, label: 'Janvier' },
  { value: 2, label: 'Février' },
  { value: 3, label: 'Mars' },
  { value: 4, label: 'Avril' },
  { value: 5, label: 'Mai' },
  { value: 6, label: 'Juin' },
  { value: 7, label: 'Juillet' },
  { value: 8, label: 'Août' },
  { value: 9, label: 'Septembre' },
  { value: 10, label: 'Octobre' },
  { value: 11, label: 'Novembre' },
  { value: 12, label: 'Décembre' }
]

const years = [
  String(new Date().getFullYear() - 1),
  String(new Date().getFullYear()),
  String(new Date().getFullYear() + 1)
]

const currentPeriodLabel = computed(() => {
  const m = months.find(item => item.value === Number(selectedMois.value))
  return `${m ? m.label : ''} ${selectedAnnee.value}`
})

const fetchDossierAndVariables = async () => {
  loading.value = true
  try {
    const dossiers = await get('/dossiers')
    if (dossiers && dossiers.length > 0) {
      const targetId = user.value?.dossier_id || dossiers[0].id
      dossier.value = dossiers.find(d => d.id === targetId) || dossiers[0]
    }

    if (dossier.value) {
      // 1. Statut de la période
      try {
        periodeStatut.value = await get(
          `/dossiers/${dossier.value.id}/periodes/${selectedAnnee.value}/${selectedMois.value}/statut`
        )
      } catch (e) {
        periodeStatut.value = { statut: 'saisie_en_cours' }
      }

      // 2. Grille des salariés et variables
      salariesRows.value = await get(
        `/dossiers/${dossier.value.id}/variables-mensuelles?mois=${selectedMois.value}&annee=${selectedAnnee.value}`
      )
    }
  } catch (e) {
    console.error("Erreur chargement variables:", e)
    toast.add({ title: "Erreur", description: "Impossible de charger la grille des variables.", color: "danger" })
  } finally {
    loading.value = false
  }
}

watch([selectedMois, selectedAnnee], () => {
  fetchDossierAndVariables()
})

onMounted(() => {
  fetchDossierAndVariables()
})

const periodeModifiable = computed(() => (periodeStatut.value?.statut ?? 'saisie_en_cours') === 'saisie_en_cours')

const filteredRows = computed(() => {
  if (!searchQuery.value) return salariesRows.value
  const q = searchQuery.value.toLowerCase()
  return salariesRows.value.filter(r => 
    r.nom.toLowerCase().includes(q) ||
    r.prenom.toLowerCase().includes(q) ||
    r.matricule.toLowerCase().includes(q) ||
    (r.intitule_poste && r.intitule_poste.toLowerCase().includes(q))
  )
})

const formatFCFA = (amount) => {
  if (amount === undefined || amount === null) return '0 FCFA'
  return new Intl.NumberFormat('fr-FR', { style: 'currency', currency: 'XOF', minimumFractionDigits: 0 })
    .format(amount)
    .replace('XOF', 'FCFA')
}

// Un bulletin validé n'est plus modifiable : son salarié n'est pas sélectionnable.
const lignesSelectionnables = computed(() => filteredRows.value.filter(row => row.bulletin_statut !== 'valide'))

const toutSelectionner = computed({
  get: () => lignesSelectionnables.value.length > 0
    && lignesSelectionnables.value.every(row => selection.value.includes(row.contrat_id)),
  set: (valeur) => {
    const ids = lignesSelectionnables.value.map(row => row.contrat_id)
    selection.value = valeur
      ? [...new Set([...selection.value, ...ids])]
      : selection.value.filter(id => !ids.includes(id))
  }
})

// Une sélection ne survit pas à un changement de période.
watch([selectedMois, selectedAnnee], () => {
  selection.value = []
})

const lignesSelectionnees = () => salariesRows.value.filter(row => selection.value.includes(row.contrat_id))

const menuSaisieGroupee = computed(() => [[
  { label: 'Ajouter une prime', icon: 'i-lucide-gift', onSelect: () => openPrimeModal(lignesSelectionnees()) },
  { label: 'Déclarer une absence', icon: 'i-lucide-calendar-x', onSelect: () => openAbsenceModal(lignesSelectionnees()) },
  { label: 'Ajouter des heures sup', icon: 'i-lucide-clock', onSelect: () => openHsModal(lignesSelectionnees()) }
]])

// ── Modals Triggers ──
const openHsModal = (lignes) => {
  cibles.value = [].concat(lignes)
  hsForm.value = { code: 'HS_15', nombre: 1 }
  hsModalOpen.value = true
}

const openAbsenceModal = (lignes) => {
  cibles.value = [].concat(lignes)
  const today = new Date().toISOString().split('T')[0]
  absenceForm.value = {
    code: 'CP',
    date_debut: today,
    date_fin: today,
    nbr_jour_by_user: 1,
    nbr_heure_by_user: 0
  }
  absenceModalOpen.value = true
}

const openPrimeModal = (lignes) => {
  cibles.value = [].concat(lignes)
  primeForm.value = {
    code: 'PRIME_RENDEMENT',
    // En groupe, pas de montant suggéré : il s'appliquerait à tous les salariés.
    montant: cibles.value.length > 1 ? 0 : 25000,
    libelle: 'Prime de rendement',
    nombre: null
  }
  primeModalOpen.value = true
}

// ── Save Handlers ──
/** Enregistre la variable pour chaque salarié visé ; renvoie vrai si au moins une a abouti. */
const enregistrerPourCibles = async (segment, payload, libelle) => {
  enregistrementEnCours.value = true
  let reussis = 0
  let detailErreur = ''
  for (const ligne of cibles.value) {
    try {
      await post(`/contrats/${ligne.contrat_id}/${segment}`, {
        ...payload,
        mois: Number(selectedMois.value),
        annee: String(selectedAnnee.value)
      })
      reussis++
    } catch (e) {
      console.error(`Saisie impossible pour le contrat ${ligne.contrat_id} :`, e)
      detailErreur = e?.data?.detail || detailErreur
    }
  }
  enregistrementEnCours.value = false

  const echecs = cibles.value.length - reussis
  if (reussis === 0) {
    toast.add({ title: "Erreur", description: detailErreur || `${libelle} : enregistrement impossible.`, color: "danger" })
    return false
  }
  toast.add({
    title: echecs ? "Saisie partielle" : "Succès",
    description: echecs
      ? `${libelle} : ${reussis} salarié(s) enregistré(s), ${echecs} en échec.`
      : `${libelle} : ${reussis} salarié(s) enregistré(s).`,
    color: echecs ? "warning" : "success"
  })
  selection.value = []
  await fetchDossierAndVariables()
  return true
}

const submitHs = async () => {
  const ok = await enregistrerPourCibles('heures-supplementaires', {
    code: hsForm.value.code,
    nombre: parseFloat(hsForm.value.nombre)
  }, 'Heures supplémentaires')
  if (ok) hsModalOpen.value = false
}

const submitAbsence = async () => {
  const dDebut = absenceForm.value.date_debut ? new Date(absenceForm.value.date_debut).toISOString() : new Date().toISOString()
  const dFin = absenceForm.value.date_fin ? new Date(absenceForm.value.date_fin).toISOString() : new Date().toISOString()
  const ok = await enregistrerPourCibles('absences', {
    code: absenceForm.value.code,
    date_debut: dDebut,
    date_fin: dFin,
    nbr_jour_by_user: parseFloat(absenceForm.value.nbr_jour_by_user || 0),
    nbr_heure_by_user: parseFloat(absenceForm.value.nbr_heure_by_user || 0)
  }, 'Absence / congé')
  if (ok) absenceModalOpen.value = false
}

const submitPrime = async () => {
  if (!(parseFloat(primeForm.value.montant) > 0)) {
    toast.add({ title: "Validation", description: "Le montant de la prime doit être supérieur à 0.", color: "warning" })
    return
  }
  const ok = await enregistrerPourCibles('primes', {
    code: primeForm.value.code,
    montant: parseFloat(primeForm.value.montant),
    libelle: (primeForm.value.libelle || '').trim() || libelleDuType(primeForm.value.code),
    nombre: primeForm.value.code === 'PRIME_PANIER' ? (Number(primeForm.value.nombre) || null) : null
  }, 'Prime')
  if (ok) primeModalOpen.value = false
}

// ── Delete Handlers ──
const removeHs = async (hsId) => {
  if (!confirm("Voulez-vous supprimer cette déclaration d'heures supplémentaires ?")) return
  try {
    await del(`/contrats/heures-supplementaires/${hsId}`)
    toast.add({ title: "Supprimé", description: "Heures sup supprimées.", color: "info" })
    await fetchDossierAndVariables()
  } catch (e) {
    toast.add({ title: "Erreur", description: "Erreur lors de la suppression.", color: "danger" })
  }
}

const removeAbsence = async (absId) => {
  if (!confirm("Voulez-vous supprimer cette absence ?")) return
  try {
    await del(`/contrats/absences/${absId}`)
    toast.add({ title: "Supprimé", description: "Absence supprimée.", color: "info" })
    await fetchDossierAndVariables()
  } catch (e) {
    toast.add({ title: "Erreur", description: "Erreur lors de la suppression.", color: "danger" })
  }
}

const removePrime = async (primeId) => {
  if (!confirm("Voulez-vous supprimer cette prime ?")) return
  try {
    await del(`/contrats/primes/${primeId}`)
    toast.add({ title: "Supprimé", description: "Prime supprimée.", color: "info" })
    await fetchDossierAndVariables()
  } catch (e) {
    toast.add({ title: "Erreur", description: "Erreur lors de la suppression.", color: "danger" })
  }
}

// ── Transmission au Cabinet ──
const openTransmitModal = () => {
  transmitNotes.value = ''
  transmitModalOpen.value = true
}

const submitTransmission = async () => {
  if (!dossier.value) return
  transmitting.value = true
  try {
    await post(`/dossiers/${dossier.value.id}/periodes/${selectedAnnee.value}/${selectedMois.value}/transmettre`, {
      notes: transmitNotes.value
    })
    toast.add({
      title: "Variables Transmises !",
      description: "Votre cabinet a été notifié. La période est prête pour le calcul.",
      color: "success"
    })
    transmitModalOpen.value = false
    await fetchDossierAndVariables()
  } catch (e) {
    toast.add({ title: "Erreur", description: "La transmission a échoué.", color: "danger" })
  } finally {
    transmitting.value = false
  }
}

// ── Excel Export / Import ──
const handleExportExcel = async () => {
  if (!dossier.value) return
  excelExporting.value = true
  try {
    const params = new URLSearchParams({
      mois: String(selectedMois.value),
      annee: String(selectedAnnee.value)
    })
    const url = `${apiBase}/dossiers/${dossier.value.id}/export-variables-excel?${params}`
    const response = await fetch(url, {
      headers: { Authorization: `Bearer ${await jetonValide()}` }
    })
    if (!response.ok) throw new Error("Échec du téléchargement")
    const blob = await response.blob()
    const link = document.createElement('a')
    link.href = URL.createObjectURL(blob)
    link.download = `variables_${dossier.value.code}_${String(selectedMois.value).padStart(2, '0')}_${selectedAnnee.value}.xlsx`
    link.click()
    URL.revokeObjectURL(link.href)
    toast.add({ title: "Téléchargement réussi", description: "Maquette Excel prête à être remplie.", color: "success" })
  } catch (e) {
    toast.add({ title: "Erreur", description: "Impossible d'exporter la maquette Excel.", color: "danger" })
  } finally {
    excelExporting.value = false
  }
}

const handleImportExcel = async (event) => {
  const input = event.target
  if (!input.files || input.files.length === 0 || !dossier.value) return
  const file = input.files[0]
  excelImporting.value = true
  try {
    const params = new URLSearchParams({
      mois: String(selectedMois.value),
      annee: String(selectedAnnee.value)
    })
    const url = `${apiBase}/dossiers/${dossier.value.id}/import-variables-excel?${params}`
    const formData = new FormData()
    formData.append('fichier', file)
    const response = await fetch(url, {
      method: 'POST',
      headers: { Authorization: `Bearer ${await jetonValide()}` },
      body: formData
    })
    if (!response.ok) {
      const err = await response.json().catch(() => ({}))
      throw new Error(err.detail || "Erreur lors de l'import")
    }
    const res = await response.json()
    toast.add({
      title: "Importation terminée !",
      description: `${res.salaries_traites} salarié(s) traités, ${res.variables_creees} variables créées.`,
      color: "success"
    })
    excelImportModalOpen.value = false
    await fetchDossierAndVariables()
  } catch (e) {
    toast.add({ title: "Erreur import", description: e.message || "Échec de l'importation.", color: "danger" })
  } finally {
    excelImporting.value = false
    input.value = ''
  }
}
</script>

<template>
  <div class="space-y-6">
    <!-- En-tête de page & sélecteur de période -->
    <div class="bg-white border border-slate-200 rounded-xl p-5 shadow-xs flex flex-col md:flex-row md:items-center md:justify-between gap-4">
      <div>
        <div class="flex items-center gap-2">
          <NuxtLink to="/client" class="text-xs text-slate-500 hover:text-navy-700 font-semibold flex items-center gap-1">
            <Icon name="i-lucide-arrow-left" class="w-3.5 h-3.5" />
            Tableau de bord
          </NuxtLink>
        </div>
        <h1 class="text-xl font-bold text-navy-900 mt-1">
          Saisie des Variables de Paie
        </h1>
        <p class="text-xs text-slate-500 mt-0.5">
          Renseignez les heures supplémentaires, congés, absences et primes nécessaires au calcul des bulletins.
        </p>
      </div>

      <!-- Contrôles Période & Actions -->
      <div class="flex flex-wrap items-center gap-3">
        <!-- Mois -->
        <div class="flex items-center gap-1.5 bg-slate-50 p-1.5 rounded-lg border border-slate-200">
          <label class="text-xs font-bold text-slate-600 ml-1">Mois :</label>
          <Select
            v-model="selectedMois"
            class="text-xs"
            :options="[
              ...months.map(m => ({ label: `${m.label}`, value: m.value }))
            ]"
            option-label="label"
            option-value="value"
          />

          <!-- Année -->
          <label class="text-xs font-bold text-slate-600 ml-2">Année :</label>
          <Select
            v-model="selectedAnnee"
            class="text-xs"
            :options="[
              ...years.map(y => ({ label: `${y}`, value: y }))
            ]"
            option-label="label"
            option-value="value"
          />
        </div>

        <!-- Export Excel -->
        <Button
          severity="secondary"
          outlined
          size="small"
          :loading="excelExporting"
          @click="handleExportExcel"
          label="Maquette Excel"
        >
          <template #icon>
            <Icon name="i-lucide-download" class="w-4 h-4 text-navy-700" />
          </template>
        </Button>

        <!-- Import Excel -->
        <Button
          severity="secondary"
          outlined
          size="small"
          @click="excelImportModalOpen = true"
          label="Importer Excel"
        >
          <template #icon>
            <Icon name="i-lucide-upload" class="w-4 h-4 text-navy-700" />
          </template>
        </Button>

        <!-- Bouton de transmission au cabinet -->
        <Button
          size="small"
          @click="openTransmitModal"
          label="Transmettre au Cabinet"
          class="font-bold shadow-xs"
        >
          <template #icon>
            <Icon name="i-lucide-send" class="w-4 h-4" />
          </template>
        </Button>
      </div>
    </div>

    <!-- Bandeau Statut Période -->
    <div class="bg-white border rounded-xl p-4 shadow-xs flex flex-col sm:flex-row sm:items-center justify-between gap-3" :class="[
      periodeStatut?.statut === 'transmis' ? 'border-amber-300 bg-amber-50/50' : 
      (periodeStatut?.statut === 'calcule' ? 'border-green-300 bg-green-50/50' : 'border-slate-200')
    ]">
      <div class="flex items-center gap-3">
        <div class="w-9 h-9 rounded-lg flex items-center justify-center shrink-0" :class="[
          periodeStatut?.statut === 'transmis' ? 'bg-amber-100 text-amber-700' :
          (periodeStatut?.statut === 'calcule' ? 'bg-green-100 text-green-700' : 'bg-slate-100 text-slate-700')
        ]">
          <Icon :name="
            periodeStatut?.statut === 'transmis' ? 'i-lucide-clock' :
            (periodeStatut?.statut === 'calcule' ? 'i-lucide-check-circle-2' : 'i-lucide-edit-3')
          " class="w-5 h-5" />
        </div>
        <div>
          <div class="flex items-center gap-2">
            <span class="text-xs font-bold uppercase tracking-wider text-slate-600">Statut de la période :</span>
            <span class="text-xs font-black" :class="[
              periodeStatut?.statut === 'transmis' ? 'text-amber-700' :
              (periodeStatut?.statut === 'calcule' ? 'text-green-700' : 'text-slate-800')
            ]">
              {{
                periodeStatut?.statut === 'transmis' ? 'Transmis au cabinet • En attente de calcul' :
                (periodeStatut?.statut === 'calcule' ? 'Bulletins calculés par le cabinet' : 'Saisie en cours • Modifiable')
              }}
            </span>
          </div>
          <p v-if="periodeStatut?.date_transmission" class="text-[11px] text-slate-500 mt-0.5">
            Transmis le {{ new Date(periodeStatut.date_transmission).toLocaleDateString('fr-FR', { day: '2-digit', month: 'long', year: 'numeric', hour: '2-digit', minute: '2-digit' }) }}
          </p>
          <p v-else class="text-[11px] text-slate-500 mt-0.5">
            Vous pouvez modifier librement les variables ci-dessous avant de cliquer sur "Transmettre au Cabinet".
          </p>
        </div>
      </div>

      <div class="flex items-center gap-3 self-end sm:self-center">
        <span class="text-xs font-semibold text-slate-500">
          {{ filteredRows.length }} salarié(s) dans la grille
        </span>
      </div>
    </div>

    <!-- Barre de recherche -->
    <div class="flex items-center justify-between gap-4">
      <div class="relative w-full max-w-sm">
        <Icon name="i-lucide-search" class="w-4 h-4 text-slate-400 absolute left-3 top-2.5" />
        <InputText
          v-model="searchQuery"
          placeholder="Filtrer par nom, prénom, matricule ou poste..."
          class="w-full bg-white border border-slate-200 rounded-lg pl-9 pr-4 py-1.5 text-xs text-slate-800 placeholder:text-slate-400 focus:outline-hidden focus:ring-1 focus:ring-green-500"
        />
      </div>
    </div>

    <!-- Actions groupées -->
    <div
      v-if="selection.length > 0 && periodeModifiable"
      class="bg-white border border-slate-200 rounded-xl p-4 shadow-xs flex flex-col sm:flex-row justify-between items-center gap-3 text-xs"
    >
      <span class="font-bold text-slate-700">{{ selection.length }} salarié(s) sélectionné(s)</span>
      <AppMenu :items="menuSaisieGroupee">
        <button
          type="button"
          class="px-3 py-1.5 bg-green-600 hover:bg-green-700 text-white font-semibold rounded-lg transition-colors flex items-center gap-1 cursor-pointer"
        >
          <Icon name="i-lucide-list-plus" class="w-3.5 h-3.5" />
          Ajouter des variables
          <Icon name="i-lucide-chevron-down" class="w-3.5 h-3.5" />
        </button>
      </AppMenu>
    </div>

    <!-- Tableau de saisie collective -->
    <div class="bg-white border border-slate-200 rounded-xl overflow-hidden shadow-xs">
      <div v-if="loading" class="p-12 text-center text-slate-400">
        <Icon name="i-lucide-loader-2" class="w-8 h-8 mx-auto animate-spin mb-2" />
        <p class="text-xs">Chargement de la grille des variables...</p>
      </div>

      <div v-else-if="filteredRows.length === 0" class="p-12 text-center text-slate-500">
        <Icon name="i-lucide-users" class="w-10 h-10 mx-auto text-slate-300 mb-2" />
        <p class="text-sm font-bold text-navy-900">Aucun salarié trouvé</p>
        <p class="text-xs text-slate-500 mt-1">Aucun contrat actif n'est associé à cette entreprise pour cette période.</p>
      </div>

      <div v-else class="overflow-x-auto">
        <DataTable
          :pt="{ thead: { class: 'bg-slate-50 text-[11px] font-bold text-slate-600 uppercase tracking-wider' }, tbody: { class: 'text-xs' } }"
          class="min-w-full divide-y divide-slate-200 text-left"
          :value="filteredRows"
          data-key="contrat_id"
          row-hover
        >
          <Column header-class="px-4 py-3 w-10" body-class="px-4 py-3.5">
            <template #header>
              <Checkbox
                v-model="toutSelectionner"
                :disabled="!periodeModifiable"
                aria-label="Sélectionner tous les salariés"
                binary
              />
            </template>
            <template #body="{ data: row }">
              <Checkbox
                v-model="selection"
                :value="row.contrat_id"
                :disabled="!periodeModifiable || row.bulletin_statut === 'valide'"
                :aria-label="`Sélectionner ${row.nom} ${row.prenom}`"
              />
            </template>
          </Column>
          <Column header="Salarié" header-class="px-4 py-3" body-class="px-4 py-3.5">
            <template #body="{ data: row }">
              <div class="font-bold text-slate-900 flex items-center gap-1.5">
                {{ row.nom }} {{ row.prenom }}
              </div>
              <div class="text-[11px] text-slate-500 flex items-center gap-2 mt-0.5">
                <span class="font-mono bg-slate-100 px-1 rounded text-slate-600">{{ row.matricule }}</span>
                <span>{{ row.intitule_poste }}</span>
              </div>
            </template>
          </Column>
          <Column header="Salaire de Base" header-class="px-4 py-3" body-class="px-4 py-3.5 font-medium text-slate-700">
            <template #body="{ data: row }">
              {{ formatFCFA(row.salaire_base) }}
            </template>
          </Column>
          <Column header="Heures Supplémentaires" header-class="px-4 py-3" body-class="px-4 py-3.5">
            <template #body="{ data: row }">
              <div class="flex flex-wrap items-center gap-1.5">
                <span
                  v-for="hs in row.heures_supplementaires"
                  :key="hs.id"
                  class="inline-flex items-center gap-1 px-2 py-0.5 rounded text-[11px] font-bold bg-amber-50 text-amber-800 border border-amber-200 group"
                >
                  <span>{{ hs.nombre }}h ({{ hs.code }})</span>
                  <button
                    type="button"
                    class="hover:text-red-600 opacity-60 group-hover:opacity-100 cursor-pointer ml-0.5"
                    title="Supprimer"
                    @click="removeHs(hs.id)"
                  >
                    &times;
                  </button>
                </span>

                <!-- Bouton + HS -->
                <button
                  v-if="periodeModifiable"
                  type="button"
                  class="inline-flex items-center gap-0.5 px-2 py-0.5 rounded text-[11px] font-semibold text-amber-700 hover:bg-amber-100 border border-dashed border-amber-300 transition-colors cursor-pointer"
                  @click="openHsModal(row)"
                >
                  <Icon name="i-lucide-plus" class="w-3 h-3" />
                  HS
                </button>
              </div>
            </template>
          </Column>
          <Column header="Congés & Absences" header-class="px-4 py-3" body-class="px-4 py-3.5">
            <template #body="{ data: row }">
              <div class="flex flex-wrap items-center gap-1.5">
                <span
                  v-for="abs in row.absences"
                  :key="abs.id"
                  class="inline-flex items-center gap-1 px-2 py-0.5 rounded text-[11px] font-bold bg-red-50 text-red-800 border border-red-200 group"
                >
                  <span>{{ abs.code }}: {{ abs.nbr_jour_by_user || 0 }}j</span>
                  <button
                    type="button"
                    class="hover:text-red-700 opacity-60 group-hover:opacity-100 cursor-pointer ml-0.5"
                    title="Supprimer"
                    @click="removeAbsence(abs.id)"
                  >
                    &times;
                  </button>
                </span>

                <!-- Bouton + Absence -->
                <button
                  v-if="periodeModifiable"
                  type="button"
                  class="inline-flex items-center gap-0.5 px-2 py-0.5 rounded text-[11px] font-semibold text-red-700 hover:bg-red-100 border border-dashed border-red-300 transition-colors cursor-pointer"
                  @click="openAbsenceModal(row)"
                >
                  <Icon name="i-lucide-plus" class="w-3 h-3" />
                  Absence
                </button>
              </div>
            </template>
          </Column>
          <Column header="Primes & Indemnités" header-class="px-4 py-3" body-class="px-4 py-3.5">
            <template #body="{ data: row }">
              <div class="flex flex-wrap items-center gap-1.5">
                <span
                  v-for="p in row.primes"
                  :key="p.id"
                  class="inline-flex items-center gap-1 px-2 py-0.5 rounded text-[11px] font-bold bg-navy-50 text-navy-800 border border-navy-200 group"
                >
                  <span>{{ p.libelle || p.code }}: {{ formatFCFA(p.montant) }}</span>
                  <button
                    type="button"
                    class="hover:text-red-600 opacity-60 group-hover:opacity-100 cursor-pointer ml-0.5"
                    title="Supprimer"
                    @click="removePrime(p.id)"
                  >
                    &times;
                  </button>
                </span>

                <!-- Bouton + Prime -->
                <button
                  v-if="periodeModifiable"
                  type="button"
                  class="inline-flex items-center gap-0.5 px-2 py-0.5 rounded text-[11px] font-semibold text-navy-700 hover:bg-navy-100 border border-dashed border-navy-300 transition-colors cursor-pointer"
                  @click="openPrimeModal(row)"
                >
                  <Icon name="i-lucide-plus" class="w-3 h-3" />
                  Prime
                </button>
              </div>
            </template>
          </Column>
          <Column header="Statut Bulletin" header-class="px-4 py-3 text-right" body-class="px-4 py-3.5 text-right">
            <template #body="{ data: row }">
              <div v-if="row.has_bulletin" class="flex flex-col items-end">
                <span class="inline-flex items-center px-2 py-0.5 rounded text-[10px] font-bold bg-green-100 text-green-800 border border-green-200">
                  Calculé
                </span>
                <span class="text-xs font-black text-navy-900 mt-0.5">
                  {{ formatFCFA(row.net_a_payer) }}
                </span>
              </div>
              <div v-else>
                <span class="text-[11px] text-slate-400 italic">En attente de calcul</span>
              </div>
            </template>
          </Column>
        </DataTable>
      </div>
    </div>

    <!-- ═══ Modal : Ajout Heures Supplémentaires ═══ -->
    <Dialog v-model:visible="hsModalOpen" header="Déclarer des Heures Supplémentaires" modal :draggable="false" dismissable-mask class="w-[32rem] max-w-[calc(100vw-2rem)]">
      <template #default>
        <div class="space-y-4">
          <div class="bg-slate-50 p-3 rounded-lg border text-xs text-slate-600">
            <strong>{{ libelleCibles }}</strong>
          </div>

          <div>
            <label class="block text-xs font-bold text-slate-700 mb-1">Type de majoration :</label>
            <Select
              v-model="hsForm.code"
              class="w-full text-xs"
              :options="[
                { label: `HS15 (Heures de jour de 41e à 48e h • +15%)`, value: 'HS_15' },
                { label: `HS25 (Majoration standard • +25%)`, value: 'HS_25' },
                { label: `HS50 (Au-delà de 48h ou nuit • +50%)`, value: 'HS_50' },
                { label: `HS75 (Dimanches & jours fériés de jour • +75%)`, value: 'HS_75' },
                { label: `HS100 (Dimanches & jours fériés de nuit • +100%)`, value: 'HS_100' }
              ]"
              option-label="label"
              option-value="value"
            />
          </div>

          <div>
            <label class="block text-xs font-bold text-slate-700 mb-1">Nombre d'heures :</label>
            <InputText
              v-model.number="hsForm.nombre"
              type="number"
              step="0.5"
              min="0.5"
              class="w-full bg-white border border-slate-300 rounded px-3 py-1.5 text-xs font-semibold"
            />
          </div>
        </div>
      </template>
      <template #footer>
        <div class="flex justify-end gap-2">
          <Button
            severity="secondary"
            text
            @click="hsModalOpen = false"
            label="Annuler"
          />
          <Button
            :loading="enregistrementEnCours"
            @click="submitHs"
            label="Enregistrer"
            class="font-bold"
          />
        </div>
      </template>
    </Dialog>

    <!-- ═══ Modal : Ajout Absence / Congé ═══ -->
    <Dialog v-model:visible="absenceModalOpen" header="Déclarer une Absence ou un Congé" modal :draggable="false" dismissable-mask class="w-[32rem] max-w-[calc(100vw-2rem)]">
      <template #default>
        <div class="space-y-4">
          <div class="bg-slate-50 p-3 rounded-lg border text-xs text-slate-600">
            <strong>{{ libelleCibles }}</strong>
          </div>

          <div>
            <label class="block text-xs font-bold text-slate-700 mb-1">Motif / Type :</label>
            <Select
              v-model="absenceForm.code"
              class="w-full text-xs"
              :options="[
                { label: `Congés Payés (CP)`, value: 'CP' },
                { label: `Maladie ordinaire (MAL)`, value: 'MAL' },
                { label: `Accident du Travail (AT)`, value: 'AT' },
                { label: `Maternité (MAT)`, value: 'MAT' },
                { label: `Congé Sans Solde (CSS)`, value: 'CSS' },
                { label: `Absence injustifiée (ABS)`, value: 'ABS' },
                { label: `Permission exceptionnelle`, value: 'PERM' }
              ]"
              option-label="label"
              option-value="value"
            />
          </div>

          <div class="grid grid-cols-2 gap-3">
            <div>
              <label class="block text-xs font-bold text-slate-700 mb-1">Date début :</label>
              <InputText v-model="absenceForm.date_debut" type="date" class="w-full bg-white border border-slate-300 rounded px-2.5 py-1 text-xs" />
            </div>
            <div>
              <label class="block text-xs font-bold text-slate-700 mb-1">Date fin :</label>
              <InputText v-model="absenceForm.date_fin" type="date" class="w-full bg-white border border-slate-300 rounded px-2.5 py-1 text-xs" />
            </div>
          </div>

          <div class="grid grid-cols-2 gap-3">
            <div>
              <label class="block text-xs font-bold text-slate-700 mb-1">Nombre de jours :</label>
              <InputText v-model.number="absenceForm.nbr_jour_by_user" type="number" step="0.5" min="0" class="w-full bg-white border border-slate-300 rounded px-2.5 py-1 text-xs" />
            </div>
            <div>
              <label class="block text-xs font-bold text-slate-700 mb-1">Nombre d'heures (optionnel) :</label>
              <InputText v-model.number="absenceForm.nbr_heure_by_user" type="number" step="0.5" min="0" class="w-full bg-white border border-slate-300 rounded px-2.5 py-1 text-xs" />
            </div>
          </div>
        </div>
      </template>
      <template #footer>
        <div class="flex justify-end gap-2">
          <Button
            severity="secondary"
            text
            @click="absenceModalOpen = false"
            label="Annuler"
          />
          <Button
            severity="danger"
            :loading="enregistrementEnCours"
            @click="submitAbsence"
            label="Enregistrer"
            class="font-bold"
          />
        </div>
      </template>
    </Dialog>

    <!-- ═══ Modal : Ajout Prime ═══ -->
    <Dialog v-model:visible="primeModalOpen" header="Déclarer une Prime ou Indemnité" modal :draggable="false" dismissable-mask class="w-[32rem] max-w-[calc(100vw-2rem)]">
      <template #default>
        <div class="space-y-4">
          <div class="bg-slate-50 p-3 rounded-lg border text-xs text-slate-600">
            <strong>{{ libelleCibles }}</strong>
          </div>

          <div>
            <label class="block text-xs font-bold text-slate-700 mb-1">Type de Prime :</label>
            <Select
              v-model="primeForm.code"
              class="w-full text-xs"
              :options="TYPES_PRIMES"
              option-label="label"
              option-value="value"
            />
          </div>

          <div>
            <label class="block text-xs font-bold text-slate-700 mb-1">Libellé sur le bulletin :</label>
            <InputText v-model="primeForm.libelle" class="w-full bg-white border border-slate-300 rounded px-3 py-1.5 text-xs" />
          </div>

          <div>
            <label class="block text-xs font-bold text-slate-700 mb-1">Montant (FCFA) :</label>
            <InputText v-model.number="primeForm.montant" type="number" step="1000" min="0" class="w-full bg-white border border-slate-300 rounded px-3 py-1.5 text-xs font-bold" />
          </div>

          <div v-if="primeForm.code === 'PRIME_PANIER'">
            <label class="block text-xs font-bold text-slate-700 mb-1">Nombre de paniers :</label>
            <InputText v-model.number="primeForm.nombre" type="number" min="0" class="w-full bg-white border border-slate-300 rounded px-3 py-1.5 text-xs font-bold" />
            <p class="mt-1 text-[11px] text-slate-500">Sert à calculer la part exonérée de CNPS.</p>
          </div>
        </div>
      </template>
      <template #footer>
        <div class="flex justify-end gap-2">
          <Button
            severity="secondary"
            text
            @click="primeModalOpen = false"
            label="Annuler"
          />
          <Button
            :loading="enregistrementEnCours"
            @click="submitPrime"
            label="Enregistrer"
            class="font-bold"
          />
        </div>
      </template>
    </Dialog>

    <!-- ═══ Modal : Transmission au Cabinet ═══ -->
    <Dialog v-model:visible="transmitModalOpen" header="Transmettre les variables au cabinet" modal :draggable="false" dismissable-mask class="w-[32rem] max-w-[calc(100vw-2rem)]">
      <template #default>
        <div class="space-y-4">
          <div class="p-3 bg-amber-50 border border-amber-200 rounded-lg text-xs text-amber-800 flex items-start gap-2">
            <Icon name="i-lucide-alert-circle" class="w-5 h-5 shrink-0 text-amber-600 mt-0.5" />
            <div>
              Vous êtes sur le point de transmettre officiellement les éléments variables de <strong>{{ currentPeriodLabel }}</strong> à votre gestionnaire de paie.
              Le statut passera à <strong>"Transmis"</strong> et votre cabinet pourra lancer le calcul des bulletins.
            </div>
          </div>

          <div>
            <label class="block text-xs font-bold text-slate-700 mb-1">Notes ou instructions pour le gestionnaire (optionnel) :</label>
            <Textarea 
              v-model="transmitNotes" 
              rows="3" 
              placeholder="Ex: Merci de vérifier les heures sup de l'équipe technique, primes de fin de trimestre incluses..."
              class="w-full bg-white border border-slate-300 rounded-lg p-2.5 text-xs" />
          </div>
        </div>
      </template>
      <template #footer>
        <div class="flex justify-end gap-2">
          <Button
            severity="secondary"
            text
            @click="transmitModalOpen = false"
            label="Annuler"
          />
          <Button
            :loading="transmitting"
            @click="submitTransmission"
            label="Confirmer la Transmission"
            class="font-bold"
          />
        </div>
      </template>
    </Dialog>

    <!-- ═══ Modal : Import Excel ═══ -->
    <Dialog v-model:visible="excelImportModalOpen" header="Importer la matrice Excel des variables" modal :draggable="false" dismissable-mask class="w-[32rem] max-w-[calc(100vw-2rem)]">
      <template #default>
        <div class="space-y-4">
          <p class="text-xs text-slate-600 leading-relaxed">
            Importez le fichier Excel préalablement rempli (format officiel QPXL1501). Les variables seront automatiquement injectées dans la base de données.
          </p>

          <div class="border-2 border-dashed border-slate-300 hover:border-green-500 rounded-xl p-6 text-center transition-colors">
            <Icon name="i-lucide-file-spreadsheet" class="w-10 h-10 mx-auto text-navy-700 mb-2" />
            <label class="cursor-pointer">
              <span class="text-xs font-bold text-navy-700 hover:underline">Sélectionner un fichier Excel (.xlsx, .xls)</span>
              <input type="file" accept=".xlsx,.xls" class="hidden" @change="handleImportExcel" />
            </label>
            <p class="text-[11px] text-slate-400 mt-1">Période : {{ currentPeriodLabel }}</p>
          </div>
        </div>
      </template>
      <template #footer>
        <div class="flex justify-end">
          <Button
            severity="secondary"
            text
            @click="excelImportModalOpen = false"
            label="Fermer"
          />
        </div>
      </template>
    </Dialog>
  </div>
</template>
