<script setup>
definePageMeta({
  layout: false
})

const router = useRouter()
const { user, login, loading, getDefaultRedirect } = useAuth()

// Champs de connexion
const loginEmail = ref('')
const loginPassword = ref('')

// Cabinet de l'instance (une instance par cabinet), pour le titre de la page.
const espace = ref(null)
const chargerEspace = async () => {
  try {
    const config = useRuntimeConfig()
    espace.value = await $fetch(`${resoudreApiBase(config.public.apiBase)}/auth/espace`)
  } catch {
    espace.value = null
  }
}
const espaceCabinet = computed(() => !!espace.value?.cabinet_nom)

const showPassword = ref(false)
const errorMsg = ref('')
const fieldErrors = ref({})

const redirectToPlatform = () => {
  const dest = getDefaultRedirect(user.value)
  router.push(dest)
}

const handleLogin = async () => {
  errorMsg.value = ''
  fieldErrors.value = {}

  let hasError = false
  if (!loginEmail.value) {
    fieldErrors.value.loginEmail = 'Veuillez saisir votre adresse email.'
    hasError = true
  }
  if (!loginPassword.value) {
    fieldErrors.value.loginPassword = 'Veuillez saisir votre mot de passe.'
    hasError = true
  }

  if (hasError) return

  const { error } = await login(loginEmail.value, loginPassword.value)
  if (error) {
    errorMsg.value = error
  } else {
    redirectToPlatform()
  }
}

onMounted(() => {
  chargerEspace()
  if (user.value) {
    redirectToPlatform()
  }
})
</script>

<template>
  <AuthShell>
    <div class="text-center lg:text-left">
      <h1 class="text-2xl sm:text-3xl font-extrabold text-navy-900 tracking-tight">
        {{ espaceCabinet ? espace.cabinet_nom : 'Connexion à payohada' }}
      </h1>
      <p class="mt-2 text-sm text-slate-600">
        <template v-if="espaceCabinet">Connectez-vous à l'espace de paie de votre {{ espace.type_cabinet === 'entreprise' ? 'entreprise' : 'cabinet' }}.</template>
        <template v-else>Accédez à vos dossiers d'entreprises, vos simulations et bulletins de paie.</template>
      </p>
    </div>

    <!-- Main Card Container -->
    <div class="mt-6">
      <div class="bg-white py-8 px-6 shadow-flat border border-slate-200 border-t-4 border-t-navy-900 sm:px-10 relative overflow-hidden">
        <!-- Alerts -->
        <div
          v-if="errorMsg"
          class="mb-5 p-3.5 bg-red-50/90 border border-red-200 text-red-700 rounded-xl text-sm flex items-start space-x-2.5"
        >
          <Icon
            name="i-lucide-alert-circle"
            class="w-5 h-5 text-red-500 shrink-0 mt-0.5"
          />
          <span class="font-medium">{{ errorMsg }}</span>
        </div>

        <!-- ============================================== -->
        <!-- FORMULAIRE DE CONNEXION                        -->
        <!-- ============================================== -->
        <form
          class="space-y-5"
          @submit.prevent="handleLogin"
        >
          <div>
            <label
              for="login_email"
              class="block text-xs font-bold uppercase tracking-wider text-slate-700"
            >
              Adresse Email
            </label>
            <InputText
              id="login_email"
              v-model="loginEmail"
              type="email"
              required
              placeholder="votre@email.com"
              :class="[
                'mt-1 block w-full px-3.5 py-2.5 border rounded-xl focus:outline-none text-sm transition-all',
                fieldErrors.loginEmail ? 'border-red-300 focus:ring-2 focus:ring-red-500 bg-red-50/30' : 'border-slate-300 focus:ring-2 focus:ring-green-500 focus:border-green-500'
              ]"
            />
            <p
              v-if="fieldErrors.loginEmail"
              class="mt-1 text-xs text-red-600 font-medium"
            >
              {{ fieldErrors.loginEmail }}
            </p>
          </div>

          <div>
            <div class="flex items-center justify-between">
              <label
                for="login_password"
                class="block text-xs font-bold uppercase tracking-wider text-slate-700"
              >
                Mot de Passe
              </label>
              <NuxtLink
                to="/forgot-password"
                class="text-xs font-semibold text-green-700 hover:text-green-800 hover:underline"
              >
                Mot de passe oublié ?
              </NuxtLink>
            </div>
            <div class="mt-1 relative">
              <InputText
                id="login_password"
                v-model="loginPassword"
                :type="showPassword ? 'text' : 'password'"
                required
                placeholder="••••••••"
                :class="[
                  'block w-full px-3.5 py-2.5 pr-10 border rounded-xl focus:outline-none text-sm transition-all',
                  fieldErrors.loginPassword ? 'border-red-300 focus:ring-2 focus:ring-red-500 bg-red-50/30' : 'border-slate-300 focus:ring-2 focus:ring-green-500 focus:border-green-500'
                ]"
              />
              <button
                type="button"
                class="absolute inset-y-0 right-0 pr-3 flex items-center text-slate-400 hover:text-slate-600"
                @click="showPassword = !showPassword"
              >
                <Icon
                  :name="showPassword ? 'i-lucide-eye-off' : 'i-lucide-eye'"
                  class="w-4 h-4"
                />
              </button>
            </div>
            <p
              v-if="fieldErrors.loginPassword"
              class="mt-1 text-xs text-red-600 font-medium"
            >
              {{ fieldErrors.loginPassword }}
            </p>
          </div>

          <div class="pt-2">
            <button
              type="submit"
              :disabled="loading"
              class="w-full flex justify-center items-center py-2.5 px-4 rounded-xl shadow-md text-sm font-semibold text-white bg-green-600 hover:bg-green-700 focus:outline-none focus:ring-2 focus:ring-offset-2 focus:ring-green-500 transition-all disabled:opacity-50"
            >
              <Icon
                v-if="loading"
                name="i-lucide-loader-2"
                class="w-5 h-5 animate-spin mr-2"
              />
              <span>Se connecter</span>
            </button>
          </div>
        </form>

        <!-- Bas de carte : Rappels de conformité & sécurité -->
        <div class="mt-6 pt-5 border-t border-slate-100 text-xs text-slate-500 grid grid-cols-3 gap-2 text-center">
          <div class="flex flex-col items-center">
            <Icon
              name="i-lucide-scale"
              class="w-4 h-4 text-green-600 mb-1"
            />
            <span class="font-medium">Conformité OHADA</span>
          </div>
          <div class="flex flex-col items-center">
            <Icon
              name="i-lucide-shield-alert"
              class="w-4 h-4 text-green-600 mb-1"
            />
            <span class="font-medium">Données Chiffrées</span>
          </div>
          <div class="flex flex-col items-center">
            <Icon
              name="i-lucide-folder-git-2"
              class="w-4 h-4 text-green-600 mb-1"
            />
            <span class="font-medium">Multi-entreprises</span>
          </div>
        </div>
      </div>
    </div>
  </AuthShell>
</template>
