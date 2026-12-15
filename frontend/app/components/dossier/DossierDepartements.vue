<script setup>
/**
 * Onglet « Départements » du dossier : liste et édition.
 */
const props = defineProps({
  dossierId: { type: [String, Number], required: true }
})

const { get, post, put, delete: apiDelete } = useApi()
const toast = useToast()

const departements = ref([])
const showDeptForm = ref(false)
const editingDept = ref(null)
const formDept = ref({ nom: '', code: '', description: '' })

// Departments CRUD Handlers
const saveDept = async () => {
  try {
    const payload = { ...formDept.value }
    if (editingDept.value) {
      await put(`/departements/${editingDept.value.id}`, payload)
      toast.add({ title: 'Mis à jour', description: 'Département modifié avec succès.', color: 'success' })
    } else {
      await post(`/dossiers/${props.dossierId}/departements`, payload)
      toast.add({ title: 'Créé', description: 'Département créé avec succès.', color: 'success' })
    }
    showDeptForm.value = false
    editingDept.value = null
    formDept.value = { nom: '', code: '', description: '' }
    departements.value = await get(`/dossiers/${props.dossierId}/departements`)
  } catch (e) {
    console.error(e)
  }
}
const editDept = (item) => {
  editingDept.value = item
  formDept.value = {
    nom: item.nom,
    code: item.code || '',
    description: item.description || ''
  }
  showDeptForm.value = true
}
const deleteDept = async (id) => {
  if (!confirm('Supprimer ce département ? Tous les salariés associés perdront cette référence.')) return
  try {
    await apiDelete(`/departements/${id}`)
    toast.add({ title: 'Supprimé', description: 'Département supprimé.', color: 'success' })
    departements.value = await get(`/dossiers/${props.dossierId}/departements`)
  } catch (e) {
    console.error(e)
  }
}
const cancelDept = () => {
  showDeptForm.value = false
  editingDept.value = null
  formDept.value = { nom: '', code: '', description: '' }
}

onMounted(async () => {
  try {
    departements.value = (await get(`/dossiers/${props.dossierId}/departements`)) || []
  } catch (e) {
    console.error(e)
  }
})
//: Nombre d'éléments, affiché dans l'onglet de la page.
const nombre = defineModel('nombre', { type: Number, default: 0 })
watch(() => departements.value.length, (n) => { nombre.value = n }, { immediate: true })
</script>

<template>
<div class="space-y-6">
  <div class="bg-white border-2 border-slate-200 p-6 shadow-flat border-t-4 border-t-navy-900">
    <div class="flex justify-between items-center border-b border-slate-100 pb-4 mb-4">
      <div>
        <h3 class="text-lg font-bold text-navy-900">Départements / Services de l'Entreprise</h3>
        <p class="text-xs text-slate-500">Définissez la structure organisationnelle de l'entreprise.</p>
      </div>
      <button 
        v-if="!showDeptForm"
        @click="showDeptForm = true"
        class="px-3 py-1.5 bg-green-600 hover:bg-green-700 text-white font-bold text-xs uppercase tracking-wider transition-all flex items-center gap-1.5 shadow-flat cursor-pointer"
      >
        <Icon name="i-lucide-plus" class="w-3.5 h-3.5" />
        Créer un Département
      </button>
    </div>

    <!-- Form -->
    <form v-if="showDeptForm" @submit.prevent="saveDept" class="space-y-4 bg-slate-50 p-4 rounded-lg border border-slate-200 mb-6">
      <h4 class="font-semibold text-sm text-navy-900">{{ editingDept ? 'Modifier le département' : 'Créer un nouveau département' }}</h4>
      <div class="grid grid-cols-1 md:grid-cols-2 gap-4">
        <div>
          <label class="block text-xs font-semibold text-slate-500 uppercase">Nom du Département <span class="text-red-500">*</span></label>
          <InputText v-model="formDept.nom" required class="mt-1 block w-full px-3 py-2 border border-slate-300 rounded-lg text-sm bg-white" placeholder="Ressources Humaines, Comptabilité, etc." />
        </div>
        <div>
          <label class="block text-xs font-semibold text-slate-500 uppercase">Code Département / Abréviation</label>
          <InputText v-model="formDept.code" class="mt-1 block w-full px-3 py-2 border border-slate-300 rounded-lg text-sm bg-white" placeholder="RH, COMPTA, etc." />
        </div>
      </div>
      <div>
        <label class="block text-xs font-semibold text-slate-500 uppercase">Description</label>
        <Textarea v-model="formDept.description" rows="2" class="mt-1 block w-full px-3 py-2 border border-slate-300 rounded-lg text-sm bg-white" placeholder="Description du service..." />
      </div>
      <div class="flex justify-end space-x-2">
        <button type="button" @click="cancelDept" class="px-3 py-1.5 border border-slate-300 text-slate-600 hover:bg-slate-100 rounded-lg text-xs font-semibold">Annuler</button>
        <button type="submit" class="px-3 py-1.5 bg-green-600 hover:bg-green-700 text-white rounded-lg text-xs font-semibold shadow-sm">Enregistrer</button>
      </div>
    </form>

    <!-- List -->
    <div v-if="departements.length === 0 && !showDeptForm" class="text-center py-12 text-slate-500 italic text-sm">
      Aucun département créé pour le moment.
    </div>
    <div v-else-if="!showDeptForm" class="overflow-x-auto">
      <DataTable
        :pt="{ thead: { class: 'bg-slate-50 text-slate-500 font-semibold uppercase tracking-wider text-[11px]' }, tbody: { class: 'bg-white' } }"
        class="min-w-full divide-y divide-slate-200 text-sm"
        :value="departements"
        data-key="id"
        row-hover
      >
        <Column header="Code" header-class="px-6 py-3 text-left" body-class="px-6 py-4 font-mono font-semibold text-slate-900">
          <template #body="{ data: item }">
            {{ item.code || '-' }}
          </template>
        </Column>
        <Column header="Nom du Département" header-class="px-6 py-3 text-left" body-class="px-6 py-4 font-medium text-slate-700">
          <template #body="{ data: item }">
            {{ item.nom }}
          </template>
        </Column>
        <Column header="Description" header-class="px-6 py-3 text-left" body-class="px-6 py-4 text-slate-500 max-w-xs truncate">
          <template #body="{ data: item }">
            {{ item.description || '-' }}
          </template>
        </Column>
        <Column header-class="relative px-6 py-3" body-class="px-6 py-4 text-right space-x-2">
          <template #header>
            <span class="sr-only">Actions</span>
          </template>
          <template #body="{ data: item }">
            <button @click="editDept(item)" class="text-navy-700 hover:text-navy-900 text-xs font-semibold">Modifier</button>
            <button @click="deleteDept(item.id)" class="text-red-600 hover:text-red-800 text-xs font-semibold">Supprimer</button>
          </template>
        </Column>
      </DataTable>
    </div>
  </div>
</div>
</template>
