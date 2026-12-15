<script setup>
/** Cartes de synthèse de la période : effectif, bulletins calculés, masses brute et nette. */
const props = defineProps({
  contracts: { type: Array, required: true },
  bulletinsMap: { type: Object, required: true }
})

const stats = computed(() => {
  const generatedBulletins = Object.values(props.bulletinsMap)
  let masseBrut = 0
  let masseNet = 0

  generatedBulletins.forEach(b => {
    masseBrut += b.salaire_brut || 0
    masseNet += b.net_a_payer || 0
  })

  return {
    totalEmployees: props.contracts.length,
    generatedCount: generatedBulletins.length,
    pendingCount: props.contracts.length - generatedBulletins.length,
    masseBrut,
    masseNet
  }
})
</script>

<template>
<div class="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">

  <!-- Total Employees -->
  <div class="bg-white border-2 border-slate-200 p-5 shadow-flat space-y-2 border-t-4 border-t-navy-900">
    <div class="flex items-center justify-between">
      <span class="text-xs font-semibold text-slate-500 uppercase tracking-wider">Effectif Actif</span>
      <div class="w-7 h-7 bg-navy-50 text-navy-700 rounded-lg flex items-center justify-center">
        <Icon name="i-lucide-users" class="w-4 h-4" />
      </div>
    </div>
    <p class="text-2xl font-bold text-navy-900">{{ stats.totalEmployees }} salariés</p>
    <div class="text-[10px] text-slate-450">Contrats déclarés au dossier</div>
  </div>

  <!-- Generated Bulletins -->
  <div class="bg-white border-2 border-slate-200 p-5 shadow-flat space-y-2 border-t-4 border-t-green-600">
    <div class="flex items-center justify-between">
      <span class="text-xs font-semibold text-slate-500 uppercase tracking-wider">Bulletins Calculés</span>
      <div class="w-7 h-7 bg-green-50 text-green-700 rounded-lg flex items-center justify-center">
        <Icon name="i-lucide-check-circle-2" class="w-4 h-4" />
      </div>
    </div>
    <p class="text-2xl font-bold text-navy-900">{{ stats.generatedCount }} / {{ stats.totalEmployees }}</p>
    <div class="text-[10px] text-slate-450 flex items-center gap-1">
      <span v-if="stats.pendingCount > 0" class="text-yellow-600 font-semibold flex items-center gap-0.5">
        <span class="w-1.5 h-1.5 rounded-full bg-yellow-500 inline-block animate-pulse"></span>
        {{ stats.pendingCount }} en attente
      </span>
      <span v-else class="text-green-600 font-semibold flex items-center gap-0.5">
        Tous générés
      </span>
    </div>
  </div>

  <!-- Masse Salariale Brut -->
  <div class="bg-white border-2 border-slate-200 p-5 shadow-flat space-y-2 border-t-4 border-t-navy-900">
    <div class="flex items-center justify-between">
      <span class="text-xs font-semibold text-slate-500 uppercase tracking-wider">Masse Brut</span>
      <div class="w-7 h-7 bg-navy-50 text-navy-700 rounded-lg flex items-center justify-center">
        <Icon name="i-lucide-coins" class="w-4 h-4" />
      </div>
    </div>
    <p class="text-2xl font-bold text-navy-900 font-mono tracking-tight">{{ formatXOF(stats.masseBrut) }}</p>
    <div class="text-[10px] text-slate-450 font-sans">Total salaire brut brut pour la période</div>
  </div>

  <!-- Masse Salariale Net -->
  <div class="bg-white border-2 border-slate-200 p-5 shadow-flat space-y-2 border-t-4 border-t-navy-900">
    <div class="flex items-center justify-between">
      <span class="text-xs font-semibold text-slate-500 uppercase tracking-wider">Masse Nette (Net à Payer)</span>
      <div class="w-7 h-7 bg-navy-50 text-navy-700 rounded-lg flex items-center justify-center">
        <Icon name="i-lucide-banknote" class="w-4 h-4" />
      </div>
    </div>
    <p class="text-2xl font-bold text-green-700 font-mono tracking-tight">{{ formatXOF(stats.masseNet) }}</p>
    <div class="text-[10px] text-slate-450 font-sans">Montant total net versé par virement</div>
  </div>
</div>
</template>
