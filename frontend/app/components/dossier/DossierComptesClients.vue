<script setup>
/**
 * Onglet « Accès client » : comptes de l'entreprise cliente, création et envoi des identifiants.
 */
const props = defineProps({
  dossierId: { type: [String, Number], required: true },
  dossier: { type: Object, required: true }
})

const { get, post } = useApi()
const toast = useToast()

const comptesClients = ref([])
const showClientForm = ref(false)
const formClient = ref({ nom: '', prenom: '', email: '', password: '' })
// Mot de passe généré par le serveur, affiché une seule fois après création.
const motDePasseGenere = ref('')
const clientSubmitting = ref(false)
// Identifiant du compte dont les identifiants sont en cours d'envoi, ou null.
const envoiAccesEnCours = ref(null)

// Comptes Clients Handlers
const fetchComptesClients = async () => {
  try {
    const clients = await get(`/dossiers/${props.dossierId}/comptes-clients`)
    comptesClients.value = clients || []
  } catch (e) {
    console.error('Erreur chargement comptes clients:', e)
    comptesClients.value = []
  }
}

const handleCreateClient = async () => {
  if (!formClient.value.nom || !formClient.value.email) {
    toast.add({ title: 'Champs requis', description: 'Veuillez renseigner le nom et l\'adresse email.', color: 'warning' })
    return
  }
  clientSubmitting.value = true
  try {
    const payload = { ...formClient.value }
    if (!payload.password) delete payload.password

    const created = await post(`/dossiers/${props.dossierId}/comptes-clients`, payload)
    motDePasseGenere.value = created?.mot_de_passe_initial || ''
    // Les identifiants partent par email : on le dit, et on ne signale le mot
    // de passe à l'écran que si l'envoi a échoué (SMTP indisponible).
    const envoye = created?.email_envoye
    toast.add({
      title: envoye ? 'Accès client créé et envoyé' : 'Accès client créé — email non envoyé',
      description: envoye
        ? `Les identifiants de connexion ont été envoyés à ${formClient.value.email}.`
        : `L'email n'a pas pu être envoyé${created?.email_message ? ` (${created.email_message})` : ''}. Mot de passe provisoire : ${motDePasseGenere.value} — transmettez-le au client.`,
      color: envoye ? 'success' : 'warning',
      duration: envoye ? undefined : 20000
    })
    formClient.value = { nom: '', prenom: '', email: '', password: '' }
    showClientForm.value = false
    await fetchComptesClients()
  } catch (e) {
    console.error(e)
    toast.add({
      title: 'Erreur',
      description: e.data?.detail || 'Impossible de créer le compte client.',
      color: 'error'
    })
  } finally {
    clientSubmitting.value = false
  }
}

/**
 * Renvoie les identifiants d'un compte client.
 *
 * Le mot de passe n'étant stocké que haché, l'envoi en génère un nouveau : le
 * précédent cesse immédiatement de fonctionner, ce que le message rappelle.
 */
const envoyerIdentifiants = async (user) => {
  envoiAccesEnCours.value = user.id
  try {
    const resultat = await post(`/dossiers/${props.dossierId}/comptes-clients/${user.id}/envoyer-acces`)
    const provisoire = resultat?.mot_de_passe_provisoire || ''
    if (resultat?.email_envoye) {
      toast.add({
        title: 'Identifiants envoyés',
        description: `Un nouveau mot de passe provisoire a été envoyé à ${user.email}. L'ancien n'est plus valable.`,
        color: 'success'
      })
    } else {
      motDePasseGenere.value = provisoire
      toast.add({
        title: 'Envoi impossible',
        description: `Mot de passe provisoire : ${provisoire} — transmettez-le au client${resultat?.email_message ? ` (${resultat.email_message})` : ''}.`,
        color: 'warning',
        duration: 20000
      })
    }
  } catch (e) {
    console.error('Envoi des identifiants impossible :', e)
    toast.add({
      title: 'Envoi impossible',
      description: e.data?.detail || 'Une erreur est survenue.',
      color: 'danger'
    })
  } finally {
    envoiAccesEnCours.value = null
  }
}

const copyToClipboard = (text, label = 'Identifiant') => {
  navigator.clipboard.writeText(text)
  toast.add({
    title: 'Copié',
    description: `${label} copié dans le presse-papier.`,
    color: 'success'
  })
}

onMounted(fetchComptesClients)
//: Nombre d'éléments, affiché dans l'onglet de la page.
const nombre = defineModel('nombre', { type: Number, default: 0 })
watch(() => comptesClients.value.length, (n) => { nombre.value = n }, { immediate: true })
</script>

<template>
<div class="space-y-6">
  <div class="bg-white border-2 border-slate-200 p-6 shadow-flat border-t-4 border-t-navy-900">
    <div class="flex flex-col sm:flex-row justify-between sm:items-center gap-4 border-b border-slate-100 pb-4 mb-6">
      <div>
        <div class="flex items-center gap-2">
          <span class="px-2.5 py-0.5 rounded-md text-xs font-bold bg-navy-100 text-navy-800 uppercase tracking-wider">
            Plateforme Entreprise
          </span>
          <h3 class="text-lg font-bold text-navy-900">Comptes d'accès Client pour {{ dossier.nom_dossier }}</h3>
        </div>
        <p class="text-xs text-slate-500 mt-1">
          Permettez aux responsables RH et comptables de cette entreprise de se connecter à leur portail dédié pour saisir leurs variables de paie mensuelles et consulter leurs bulletins.
        </p>
      </div>
      <button 
        v-if="!showClientForm"
        @click="showClientForm = true"
        class="px-3.5 py-2 bg-green-600 hover:bg-green-700 text-white font-bold text-xs uppercase tracking-wider transition-all flex items-center gap-1.5 shadow-flat cursor-pointer rounded-lg self-start sm:self-auto"
      >
        <Icon name="i-lucide-user-plus" class="w-4 h-4" />
        Créer un compte d'accès
      </button>
    </div>

    <!-- Banner Info -->
    <div class="mb-6 p-4 rounded-xl bg-navy-50 border border-navy-200 flex items-start gap-3">
      <div class="p-2 rounded-lg bg-navy-100 text-navy-700 shrink-0">
        <Icon name="i-lucide-info" class="w-5 h-5" />
      </div>
      <div class="text-xs text-navy-800 space-y-1">
        <p class="font-bold text-navy-900 text-sm">Comment fonctionne l'accès client ?</p>
        <p>
          L'utilisateur créé aura le rôle <strong>Client Entreprise</strong> restreint à ce dossier ({{ dossier.nom_dossier }}).
          Dès sa connexion sur la page de login, il sera automatiquement redirigé vers l'espace <code>/client</code> pour gérer les variables du mois (heures sup, congés, absences, acomptes) et transmettre le dossier au cabinet.
        </p>
      </div>
    </div>

    <!-- Create Client Form Modal / Section -->
    <div v-if="showClientForm" class="bg-slate-50 p-6 rounded-xl border border-slate-200 mb-6 space-y-4">
      <div class="flex items-center justify-between border-b border-slate-200 pb-3">
        <h4 class="font-bold text-sm text-navy-900 flex items-center gap-2">
          <Icon name="i-lucide-shield-check" class="w-4 h-4 text-navy-700" />
          Nouveau compte d'accès pour {{ dossier.nom_dossier }}
        </h4>
        <button @click="showClientForm = false" class="text-slate-400 hover:text-slate-600 text-sm">✕ Fermer</button>
      </div>

      <form @submit.prevent="handleCreateClient" class="space-y-4">
        <div class="grid grid-cols-1 md:grid-cols-2 gap-4">
          <div>
            <label class="block text-xs font-semibold text-slate-600 uppercase">Nom du responsable <span class="text-red-500">*</span></label>
            <InputText
              v-model="formClient.nom"
              required
              class="mt-1 block w-full px-3 py-2 border border-slate-300 rounded-lg text-sm bg-white focus:ring-2 focus:ring-green-500 focus:outline-none"
              placeholder="Ex: TRAORE"
            />
          </div>
          <div>
            <label class="block text-xs font-semibold text-slate-600 uppercase">Prénom</label>
            <InputText
              v-model="formClient.prenom"
              class="mt-1 block w-full px-3 py-2 border border-slate-300 rounded-lg text-sm bg-white focus:ring-2 focus:ring-green-500 focus:outline-none"
              placeholder="Ex: Ibrahim"
            />
          </div>
        </div>

        <div class="grid grid-cols-1 md:grid-cols-2 gap-4">
          <div>
            <label class="block text-xs font-semibold text-slate-600 uppercase">Adresse Email de connexion <span class="text-red-500">*</span></label>
            <InputText
              type="email"
              v-model="formClient.email"
              required
              class="mt-1 block w-full px-3 py-2 border border-slate-300 rounded-lg text-sm bg-white focus:ring-2 focus:ring-green-500 focus:outline-none"
              placeholder="rh@entreprise-cliente.com"
            />
          </div>
          <div>
            <label class="block text-xs font-semibold text-slate-600 uppercase">Mot de passe temporaire (facultatif)</label>
            <InputText
              v-model="formClient.password"
              class="mt-1 block w-full px-3 py-2 border border-slate-300 rounded-lg text-sm font-mono bg-white focus:ring-2 focus:ring-green-500 focus:outline-none"
              placeholder="Laisser vide pour génération automatique"
            />
            <span class="text-[11px] text-slate-400">
              Si laissé vide, un mot de passe aléatoire est généré et affiché une seule fois.
            </span>
          </div>
        </div>

        <div class="flex justify-end space-x-3 pt-2">
          <button 
            type="button" 
            @click="showClientForm = false" 
            class="px-4 py-2 border border-slate-300 text-slate-600 hover:bg-slate-100 rounded-lg text-xs font-semibold"
          >
            Annuler
          </button>
          <button 
            type="submit" 
            :disabled="clientSubmitting"
            class="px-4 py-2 bg-green-600 hover:bg-green-700 text-white rounded-lg text-xs font-semibold shadow-sm flex items-center gap-2"
          >
            <Icon v-if="clientSubmitting" name="i-lucide-loader-2" class="w-3.5 h-3.5 animate-spin" />
            <span>{{ clientSubmitting ? 'Création en cours...' : 'Créer le compte client' }}</span>
          </button>
        </div>
      </form>
    </div>

    <!-- Comptes Clients List -->
    <div v-if="comptesClients.length === 0 && !showClientForm" class="text-center py-12 px-4 border-2 border-dashed border-slate-200 rounded-xl bg-slate-50/50">
      <div class="w-12 h-12 mx-auto rounded-full bg-slate-100 flex items-center justify-center text-slate-400 mb-3">
        <Icon name="i-lucide-users" class="w-6 h-6" />
      </div>
      <h4 class="text-sm font-bold text-navy-900">Aucun accès client configuré</h4>
      <p class="text-xs text-slate-500 max-w-md mx-auto mt-1 mb-4">
        Créez un compte pour votre client afin qu'il puisse saisir directement les heures supplémentaires, les congés et les absences de ses salariés chaque mois.
      </p>
      <button 
        @click="showClientForm = true"
        class="px-4 py-2 bg-green-600 hover:bg-green-700 text-white font-bold text-xs uppercase tracking-wider rounded-lg shadow-sm"
      >
        Créer le premier compte
      </button>
    </div>

    <div v-else-if="!showClientForm" class="overflow-x-auto border border-slate-200 rounded-xl">
      <DataTable
        :pt="{ thead: { class: 'bg-slate-50 text-slate-500 font-semibold uppercase tracking-wider text-[11px]' }, tbody: { class: 'bg-white' } }"
        class="min-w-full divide-y divide-slate-200 text-sm"
        :value="comptesClients"
        data-key="id"
        row-hover
      >
        <Column header="Responsable" header-class="px-6 py-3.5 text-left" body-class="px-6 py-4">
          <template #body="{ data: user }">
            <div class="flex items-center gap-3">
              <div class="w-8 h-8 rounded-full bg-navy-100 text-navy-800 font-bold text-xs flex items-center justify-center">
                {{ (user.prenom?.[0] || '') + (user.nom?.[0] || 'C') }}
              </div>
              <div>
                <span class="font-bold text-slate-900 block">{{ user.prenom }} {{ user.nom }}</span>
                <span class="text-xs text-slate-400">ID: {{ user.id }}</span>
              </div>
            </div>
          </template>
        </Column>
        <Column header="Email de connexion" header-class="px-6 py-3.5 text-left" body-class="px-6 py-4 font-mono text-xs text-slate-700">
          <template #body="{ data: user }">
            <div class="flex items-center gap-2">
              <span>{{ user.email }}</span>
              <button @click="copyToClipboard(user.email, 'Email')" class="text-slate-400 hover:text-slate-600" title="Copier l'email">
                <Icon name="i-lucide-copy" class="w-3.5 h-3.5" />
              </button>
            </div>
          </template>
        </Column>
        <Column header="Rôle plateforme" header-class="px-6 py-3.5 text-left" body-class="px-6 py-4">
          <template #body>
            <span class="inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-semibold bg-navy-50 text-navy-700 border border-navy-200">
              <Icon name="i-lucide-briefcase" class="w-3 h-3 mr-1 text-navy-700" />
              Client Entreprise
            </span>
          </template>
        </Column>
        <Column header="Statut" header-class="px-6 py-3.5 text-left" body-class="px-6 py-4">
          <template #body>
            <span class="inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-semibold bg-green-50 text-green-700">
              <span class="w-1.5 h-1.5 rounded-full bg-green-500 mr-1.5 animate-pulse"></span>
              Actif
            </span>
          </template>
        </Column>
        <Column header="Actions" header-class="px-6 py-3.5 text-right" body-class="px-6 py-4 text-right space-x-2">
          <template #body="{ data: user }">
            <button
              @click="copyToClipboard(user.email, 'Email')"
              class="text-xs font-semibold text-navy-700 hover:text-navy-900 inline-flex items-center gap-1"
            >
              <Icon name="i-lucide-copy" class="w-3.5 h-3.5" />
              Copier email
            </button>
            <button
              title="Génère un nouveau mot de passe provisoire et l'envoie par email au client"
              :disabled="envoiAccesEnCours === user.id"
              class="text-xs font-semibold text-slate-600 hover:text-slate-900 disabled:opacity-40 inline-flex items-center gap-1"
              @click="envoyerIdentifiants(user)"
            >
              <Icon
                :name="envoiAccesEnCours === user.id ? 'i-lucide-loader-2' : 'i-lucide-mail'"
                class="w-3.5 h-3.5"
                :class="{ 'animate-spin': envoiAccesEnCours === user.id }"
              />
              Envoyer les identifiants
            </button>
          </template>
        </Column>
      </DataTable>
    </div>
  </div>
</div>
</template>
