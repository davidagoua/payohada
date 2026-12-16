<script setup>
/** Compléments d'une prime selon son régime : justificatif et nombre d'unités. */
const props = defineProps({
  rubrique: { type: Object, default: null }
})
const justifie = defineModel('justifie', { type: Boolean, default: false })
const nombre = defineModel('nombre', { type: Number, default: null })

const id = useId()
const avecJustificatif = computed(() => demandeJustificatif(props.rubrique))
const avecNombre = computed(() => demandeNombre(props.rubrique))

// Changer de rubrique ne doit pas reporter une exonération sur la suivante.
watch(() => props.rubrique?.code, () => {
  justifie.value = false
  nombre.value = null
})
</script>

<template>
  <div v-if="avecJustificatif || avecNombre" class="space-y-3 rounded-lg border border-slate-200 bg-slate-50 p-3">
    <div v-if="avecNombre">
      <label :for="`${id}-nombre`" class="block text-xs font-bold uppercase tracking-wider text-slate-500">Nombre de paniers</label>
      <InputText :id="`${id}-nombre`" v-model.number="nombre" type="number" min="0" class="mt-1 block w-full px-3 py-2 border border-slate-300 rounded-lg text-sm font-mono bg-white" />
      <p class="mt-1 text-[11px] text-slate-500">
        Chaque panier est exonéré de CNPS jusqu'à {{ rubrique.franchise_cnps_heures }} fois le SMIG horaire. Sans nombre, tout est cotisé.
      </p>
    </div>
    <div v-if="avecJustificatif">
      <div class="flex items-center space-x-2">
        <Checkbox v-model="justifie" :input-id="`${id}-justifie`" binary />
        <label :for="`${id}-justifie`" class="text-xs font-semibold text-slate-700 cursor-pointer">Frais professionnels justifiés</label>
      </div>
      <p class="mt-1 text-[11px] text-slate-500">
        {{ rubrique.regime_its === 'FORFAIT_10'
          ? 'Exonérée d\'ITS dans la limite de 10 % de la rémunération, toutes primes de ce type réunies. Sans justificatif, tout est imposé.'
          : 'Remboursement sur pièces, sans ITS ni CNPS. Sans justificatif, tout est soumis.' }}
      </p>
    </div>
  </div>
</template>
