<script setup>
/**
 * Bulletin de paie imprimable : employeur, salarié, lignes, totaux, net à
 * payer, cumuls et congés. Émet `saisir` (type de variable) depuis la barre
 * d'actions rapides.
 */
const props = defineProps({
  bulletin: { type: Object, required: true },
  contrat: { type: Object, default: null },
  etablissement: { type: Object, default: null },
  salarie: { type: Object, default: null }
})
const emit = defineEmits(['saisir'])

// Formatting helpers
const formatPercent = (value) => {
  if (!value) return '-'
  return `${value.toFixed(2)} %`
}


const grossLines = computed(() => {
  if (!props.bulletin || !props.bulletin.lignes) return []
  const cotisCodes = ['IBS', 'RICF', 'CNPS_RETRAITE', 'CMU_S', 'CN', 'TA', 'TFC', 'CNPS_PF', 'CNPS_AT', 'CNPS_MATERNITE', 'CMU_P']
  return props.bulletin.lignes.filter(l => {
    const c = l.code.toUpperCase()
    const isCotis = cotisCodes.includes(c)
    const isNet = ['TRANSPORT', 'TRANSPORT_PRIME', 'TELEPHONE', 'ACOMPTE', 'FRAIS_PROFESSIONNELS', 'AUTRE_RETENUE'].includes(c) || c.startsWith('RET_')
    return !isCotis && !isNet
  })
})

const cotisationsLines = computed(() => {
  if (!props.bulletin || !props.bulletin.lignes) return []
  return props.bulletin.lignes.filter(l => {
    const c = l.code.toUpperCase()
    return ['IBS', 'RICF', 'CNPS_RETRAITE', 'CMU_S', 'CN', 'TA', 'TFC', 'CNPS_PF', 'CNPS_AT', 'CNPS_MATERNITE', 'CMU_P'].includes(c)
  })
})

const netLines = computed(() => {
  if (!props.bulletin || !props.bulletin.lignes) return []
  return props.bulletin.lignes.filter(l => {
    const c = l.code.toUpperCase()
    return ['TRANSPORT', 'TRANSPORT_PRIME', 'TELEPHONE', 'ACOMPTE', 'FRAIS_PROFESSIONNELS', 'AUTRE_RETENUE'].includes(c) || c.startsWith('RET_')
  })
})
</script>

<template>
<div class="bg-white border-2 border-slate-200 shadow-flat rounded-lg p-4  mx-auto print-payslip text-slate-800 border-t-4 border-t-navy-900">
  
  <!-- Top Columns: Employer vs Employee -->
  <div class="grid grid-cols-2 gap-8 border-b-2 border-slate-200 pb-6 text-xs">
    
    <!-- Left Side: Employer Info -->
    <div class="space-y-2">
      <div class="space-y-1">
        <h2 class="text-sm font-black text-navy-900 uppercase">{{ etablissement?.raison_sociale }}</h2>
        <p class="text-slate-650 leading-relaxed font-medium">
          {{ etablissement?.adresse?.adresse_postale }}<br />
          {{ etablissement?.adresse?.adresse_postale2 || '' }}<br />
          {{ etablissement?.adresse?.code_postal }} {{ etablissement?.adresse?.ville }}
        </p>
      </div>
    </div>

    <!-- Right Side: Employee Info -->
    <div class="space-y-3">
      <div class="bg-slate-50 border-2 border-slate-200 rounded-lg p-4 space-y-2 shadow-flat">
        <div class="flex justify-between border-b border-slate-200 pb-1">
          <span class="font-bold text-navy-900 uppercase">{{ salarie?.civilite }} {{ salarie?.prenom }} {{ salarie?.nom?.toUpperCase() }}</span>
          <span class="font-mono text-slate-500 text-[10px] font-bold">Matricule : {{ salarie?.matricule }}</span>
        </div>
        
        <div class="grid grid-cols-2 gap-x-4 gap-y-1.5 text-[10px] leading-tight">
          <div>
            <span class="text-slate-450 block uppercase text-[8px] tracking-wide font-bold">Emploi / Poste</span>
            <span class="font-bold text-slate-800 uppercase">{{ contrat?.emploi || 'Non spécifié' }}</span>
          </div>
          <div>
            <span class="text-slate-450 block uppercase text-[8px] tracking-wide font-bold">Date d'embauche</span>
            <span class="font-mono text-slate-800 font-semibold">{{ contrat?.date_debut_contrat || '-' }}</span>
          </div>
          <div class="col-span-2 border-t border-slate-200 pt-1">
            <span class="text-slate-450 block uppercase text-[8px] tracking-wide font-bold">Adresse du Salarié</span>
            <span class="text-slate-700 font-medium">
              {{ salarie?.adresse || '-' }} {{ salarie?.adresse2 || '' }}<br />
              {{ salarie?.code_postal }} {{ salarie?.ville }}
            </span>
          </div>
          <div class="border-t border-slate-200 pt-1">
            <span class="text-slate-450 block uppercase text-[8px] tracking-wide font-bold">N° Securité Sociale</span>
            <span class="font-mono text-slate-800 font-semibold">{{ salarie?.numero_securite_sociale || '-' }}</span>
          </div>
          <div class="border-t border-slate-200 pt-1">
            <span class="text-slate-450 block uppercase text-[8px] tracking-wide font-bold">Base Temps de Travail</span>
            <span class="font-bold text-slate-800">
              {{ contrat?.unite_temps === 'Jours' ? '30.00 jours / mois' : `${contrat?.horaires?.horaire_travail || '173.33'} heures / mois` }}
            </span>
          </div>
          <div class="border-t border-slate-200 pt-1">
            <span class="text-slate-450 block uppercase text-[8px] tracking-wide font-bold">Unité de temps</span>
            <span class="font-bold text-slate-800 uppercase">{{ contrat?.unite_temps || 'Heures' }}</span>
          </div>
        </div>
      </div>
    </div>

  </div>

  <!-- Payslip Metadata / Period Bar -->
  <div class="my-4 py-3 px-4 bg-slate-50 border-2 border-slate-200 rounded-lg flex justify-between items-center text-xs font-semibold shadow-flat">
    <div>
      <span>PÉRIODE : </span>
      <span class="font-bold text-slate-900 font-mono uppercase">{{ libellePeriode(bulletin.mois, bulletin.annee) }}</span>
    </div>
    <div>
      <span>DATE DE PAIEMENT : </span>
      <span class="font-mono text-slate-900">{{ bulletin.date_versement ? new Date(bulletin.date_versement).toLocaleDateString('fr-FR') : '-' }}</span>
    </div>
    <div>
      <span>MODE DE RÈGLEMENT : </span>
      <span class="text-slate-900 uppercase">VIREMENT BANCAIRE</span>
    </div>
  </div>

  <!-- Main Pay Lines Table -->
  <div class="overflow-x-auto border-2 border-slate-200 rounded-lg shadow-flat">
    <table class="min-w-full divide-y divide-slate-250 text-xs">
      <thead class="bg-slate-100 text-slate-650 font-bold uppercase tracking-wider text-[9px] border-b-2 border-slate-200">
        <!-- Group Headers -->
        <tr>
          <th scope="col" rowspan="2" class="px-4 py-2.5 text-left w-1/4 border-r border-slate-200 align-middle">
            <div class="flex items-center">
              <div class="inline-block px-1.5 py-0.5 bg-slate-200 border border-slate-350 text-[10px] font-mono text-slate-800 font-bold uppercase mr-2" title="Nombre de jours ou d'heures travaillés (Base de calcul)">
                {{ bulletin.cumuls?.mensuel?.heures_jours }} {{ contrat?.unite_temps === 'Jours' ? 'j' : 'h' }}
              </div>
              <span>Rubrique / Libellé</span>
            </div>
          </th>
          <th scope="col" colspan="4" class="px-2 py-1 text-center bg-slate-50 border-r border-slate-200 border-b border-slate-200">Charges Employé</th>
          <th scope="col" colspan="3" class="px-2 py-1 text-center bg-slate-100 border-b border-slate-200">Charges Patronales</th>
        </tr>
        <!-- Sub Headers -->
        <tr class="bg-slate-50/50">
          <th scope="col" class="px-2 py-1.5 text-right border-r border-slate-200">Base</th>
          <th scope="col" class="px-2 py-1.5 text-right border-r border-slate-200">Taux</th>
          <th scope="col" class="px-2 py-1.5 text-right border-r border-slate-200">A déduire</th>
          <th scope="col" class="px-2 py-1.5 text-right border-r border-slate-200">A payer</th>
          <th scope="col" class="px-2 py-1.5 text-right border-r border-slate-200">Base</th>
          <th scope="col" class="px-2 py-1.5 text-right border-r border-slate-200">Taux</th>
          <th scope="col" class="px-2 py-1.5 text-right">Montant</th>
        </tr>
      </thead>
      <tbody class="divide-y divide-slate-150 font-mono text-slate-700 bg-white">
        <!-- Group 1: Gross Salary Elements -->
        <tr class="bg-slate-50/50 font-bold text-[10px] text-navy-900 uppercase tracking-wider no-print">
          <td colspan="8" class="px-4 py-1.5 text-left font-sans border-b border-slate-200">1. Éléments de Salaire Brut</td>
        </tr>
        <tr v-for="line in grossLines" :key="line.code" class="hover:bg-slate-50/50 transition-colors">
          <td class="px-4 py-2 text-left font-sans font-medium text-slate-900 border-r border-slate-100">{{ line.libelle }}</td>
          <!-- Emp Base -->
          <td class="px-2 py-2 text-right border-r border-slate-100 text-slate-500">
            {{ line.base_s ? `${line.base_s} ${line.code.startsWith('HS_') ? 'h' : (contrat?.unite_temps === 'Jours' ? 'j' : 'h')}` : '-' }}
          </td>
          <!-- Emp Taux -->
          <td class="px-2 py-2 text-right border-r border-slate-100 text-slate-400">{{ line.taux_s > 0 ? formatPercent(line.taux_s) : '-' }}</td>
          <!-- Emp Deduct -->
          <td class="px-2 py-2 text-right border-r border-slate-100 text-slate-400">-</td>
          <!-- Emp Pay -->
          <td class="px-2 py-2 text-right border-r border-slate-100 font-bold text-slate-900" :class="{ 'text-red-650': line.montant_pr < 0 }">
            {{ line.montant_pr !== 0 ? formatXOF(line.montant_pr) : '-' }}
          </td>
          <!-- Pat Base -->
          <td class="px-2 py-2 text-right border-r border-slate-100 text-slate-550">
            {{ line.base_p ? `${line.base_p} ${line.code.startsWith('HS_') ? 'h' : (contrat?.unite_temps === 'Jours' ? 'j' : 'h')}` : '-' }}
          </td>
          <!-- Pat Taux -->
          <td class="px-2 py-2 text-right border-r border-slate-100 text-slate-400">{{ line.taux_p > 0 ? formatPercent(line.taux_p) : '-' }}</td>
          <!-- Pat Montant -->
          <td class="px-2 py-2 text-right" :class="line.montant_cp > 0 ? 'text-slate-900 font-bold' : 'text-slate-400'">
            {{ line.montant_cp > 0 ? formatXOF(line.montant_cp) : '-' }}
          </td>
        </tr>
        <!-- Subtotal Gross -->
        <tr class="bg-slate-100 font-extrabold border-t border-b border-slate-300">
          <td class="px-4 py-2 text-left font-sans text-slate-950 uppercase text-[10px] border-r border-slate-200">Total Salaire Brut</td>
          <td class="px-2 py-2 border-r border-slate-100"></td>
          <td class="px-2 py-2 border-r border-slate-100"></td>
          <td class="px-2 py-2 border-r border-slate-100"></td>
          <td class="px-2 py-2 text-right font-mono text-slate-950 border-r border-slate-200">{{ formatXOF(bulletin.salaire_brut) }}</td>
          <td class="px-2 py-2 border-r border-slate-100"></td>
          <td class="px-2 py-2 border-r border-slate-100"></td>
          <td class="px-2 py-2 text-right text-slate-450">-</td>
        </tr>

        <!-- Group 2: Cotisations & Retenues -->
        <tr class="bg-slate-50/50 font-bold text-[10px] text-navy-900 uppercase tracking-wider no-print">
          <td colspan="8" class="px-4 py-1.5 text-left font-sans border-b border-slate-200">2. Cotisations & Retenues Fiscales et Sociales</td>
        </tr>
        <tr v-for="line in cotisationsLines" :key="line.code" class="hover:bg-slate-50/50 transition-colors">
          <td class="px-4 py-2 text-left font-sans font-medium text-slate-900 border-r border-slate-100">{{ line.libelle }}</td>
          <!-- Emp Base -->
          <td class="px-2 py-2 text-right border-r border-slate-100 text-slate-500">{{ line.base_s || '-' }}</td>
          <!-- Emp Taux -->
          <td class="px-2 py-2 text-right border-r border-slate-100 text-slate-400">{{ line.taux_s > 0 ? formatPercent(line.taux_s) : '-' }}</td>
          <!-- Emp Deduct -->
          <td class="px-2 py-2 text-right border-r border-slate-100 font-bold text-slate-900">{{ line.montant_cs !== 0 ? formatXOF(line.montant_cs) : '-' }}</td>
          <!-- Emp Pay -->
          <td class="px-2 py-2 text-right border-r border-slate-100 text-slate-400">-</td>
          <!-- Pat Base -->
          <td class="px-2 py-2 text-right border-r border-slate-100 text-slate-500">{{ line.base_p || '-' }}</td>
          <!-- Pat Taux -->
          <td class="px-2 py-2 text-right border-r border-slate-100 text-slate-400">{{ line.taux_p > 0 ? formatPercent(line.taux_p) : '-' }}</td>
          <!-- Pat Montant -->
          <td class="px-2 py-2 text-right font-bold text-slate-900">{{ line.montant_cp > 0 ? formatXOF(line.montant_cp) : '-' }}</td>
        </tr>
        <!-- Subtotal Cotisations -->
        <tr class="bg-slate-100 font-extrabold border-t border-b border-slate-300">
          <td class="px-4 py-2 text-left font-sans text-slate-950 uppercase text-[10px] border-r border-slate-200">Total Cotisations & Retenues</td>
          <td class="px-2 py-2 border-r border-slate-100"></td>
          <td class="px-2 py-2 border-r border-slate-100"></td>
          <td class="px-2 py-2 text-right font-mono text-slate-950 border-r border-slate-200">{{ formatXOF(bulletin.cotisations_salariales) }}</td>
          <td class="px-2 py-2 border-r border-slate-100 text-slate-450">-</td>
          <td class="px-2 py-2 border-r border-slate-100"></td>
          <td class="px-2 py-2 border-r border-slate-100"></td>
          <td class="px-2 py-2 text-right font-mono text-slate-950">{{ formatXOF(bulletin.cotisations_patronales) }}</td>
        </tr>

        <!-- Group 3: Indemnités & Retenues diverses -->
        <tr class="bg-slate-50/50 font-bold text-[10px] text-navy-900 uppercase tracking-wider no-print">
          <td colspan="8" class="px-4 py-1.5 text-left font-sans border-b border-slate-200">3. Indemnités & Retenues diverses</td>
        </tr>
        <tr v-for="line in netLines" :key="line.code" class="hover:bg-slate-50/50 transition-colors">
          <td class="px-4 py-2 text-left font-sans font-medium text-slate-900 border-r border-slate-100">{{ line.libelle }}</td>
          <!-- Emp Base -->
          <td class="px-2 py-2 text-right border-r border-slate-100 text-slate-500">{{ line.code === 'TRANSPORT' ? `${line.base_s} j` : line.base_s || '-' }}</td>
          <!-- Emp Taux -->
          <td class="px-2 py-2 text-right border-r border-slate-100 text-slate-400">{{ line.code === 'TRANSPORT' ? formatXOF(line.taux_s) : '-' }}</td>
          <!-- Emp Deduct -->
          <td class="px-2 py-2 text-right border-r border-slate-100 font-bold text-slate-900" :class="{ 'text-red-650': line.montant_cs > 0 }">
            {{ line.montant_cs > 0 ? formatXOF(line.montant_cs) : '-' }}
          </td>
          <!-- Emp Pay -->
          <td class="px-2 py-2 text-right border-r border-slate-100 font-bold text-slate-900" :class="{ 'text-red-650': line.montant_pr < 0 }">
            {{ line.montant_pr > 0 ? formatXOF(line.montant_pr) : '-' }}
          </td>
          <!-- Pat Base -->
          <td class="px-2 py-2 text-right border-r border-slate-100 text-slate-450">-</td>
          <!-- Pat Taux -->
          <td class="px-2 py-2 text-right border-r border-slate-100 text-slate-450">-</td>
          <!-- Pat Montant -->
          <td class="px-2 py-2 text-right text-slate-400">-</td>
        </tr>

        <!-- Net à Payer Highlight Row -->
        <tr class="bg-green-600 font-extrabold text-white">
          <td class="px-4 py-3 text-left font-sans uppercase tracking-wider text-[11px] text-white border-r border-green-700">Net à payer</td>
          <td class="px-2 py-3 border-r border-green-500"></td>
          <td class="px-2 py-3 border-r border-green-500"></td>
          <td class="px-2 py-3 border-r border-green-500"></td>
          <td class="px-2 py-3 text-right font-mono text-white text-base border-r border-green-700">{{ formatXOF(bulletin.net_a_payer) }}</td>
          <td class="px-2 py-3 border-r border-green-500"></td>
          <td class="px-2 py-3 border-r border-green-500"></td>
          <td class="px-2 py-3 text-right text-white font-mono">-</td>
        </tr>
      </tbody>
    </table>
  </div>

  <!-- Quick Inline Action Toolbar (Hidden on Print) -->
  <div v-if="bulletin.statut !== 'valide'" class="mt-4 no-print flex flex-wrap gap-2 justify-center border-t border-slate-200 pt-4">
    <button @click="emit('saisir', 'hs')" class="px-3 py-1.5 bg-slate-50 hover:bg-slate-100 text-slate-800 text-xs font-bold uppercase border-2 border-slate-250 rounded-lg shadow-sm flex items-center gap-1 cursor-pointer">
      <Icon name="i-lucide-plus" class="w-3.5 h-3.5 text-green-600" /> + Heure Supp
    </button>
    <button @click="emit('saisir', 'absence')" class="px-3 py-1.5 bg-slate-50 hover:bg-slate-100 text-slate-800 text-xs font-bold uppercase border-2 border-slate-250 rounded-lg shadow-sm flex items-center gap-1 cursor-pointer">
      <Icon name="i-lucide-minus" class="w-3.5 h-3.5 text-red-650" /> + Absence
    </button>
    <button @click="emit('saisir', 'prime')" class="px-3 py-1.5 bg-slate-50 hover:bg-slate-100 text-slate-800 text-xs font-bold uppercase border-2 border-slate-250 rounded-lg shadow-sm flex items-center gap-1 cursor-pointer">
      <Icon name="i-lucide-award" class="w-3.5 h-3.5 text-navy-700" /> + Prime
    </button>
    <button @click="emit('saisir', 'acompte')" class="px-3 py-1.5 bg-slate-50 hover:bg-slate-100 text-slate-800 text-xs font-bold uppercase border-2 border-slate-250 rounded-lg shadow-sm flex items-center gap-1 cursor-pointer">
      <Icon name="i-lucide-banknote" class="w-3.5 h-3.5 text-amber-600" /> + Acompte
    </button>
    <button @click="emit('saisir', 'option')" class="px-3 py-1.5 bg-slate-50 hover:bg-slate-100 text-slate-800 text-xs font-bold uppercase border-2 border-slate-250 rounded-lg shadow-sm flex items-center gap-1 cursor-pointer">
      <Icon name="i-lucide-plus" class="w-3.5 h-3.5 text-navy-700" /> + Option / Avantage
    </button>
  </div>

  <!-- Totals & Net Pay Card Layout -->
  <div class="mt-6 grid grid-cols-1 md:grid-cols-2 gap-6 items-start">
    
    <!-- Totals Table -->
    <div class="bg-slate-50 border-2 border-slate-200 rounded-lg p-4 space-y-2 text-xs shadow-flat">
      <div class="flex justify-between border-b border-slate-200 pb-1.5">
        <span class="text-slate-500 font-bold uppercase tracking-wider">Total Salaire Brut :</span>
        <span class="font-bold font-mono text-slate-900">{{ formatXOF(bulletin.salaire_brut) }}</span>
      </div>
      <div class="flex justify-between border-b border-slate-200 pb-1.5">
        <span class="text-slate-500 font-bold uppercase tracking-wider">Total Retenues Salariales :</span>
        <span class="font-bold font-mono text-slate-900">{{ formatXOF(bulletin.cotisations_salariales) }}</span>
      </div>
      <div class="flex justify-between border-b border-slate-200 pb-1.5">
        <span class="text-slate-500 font-bold uppercase tracking-wider">Total Charges Patronales :</span>
        <span class="font-bold font-mono text-slate-900">{{ formatXOF(bulletin.cotisations_patronales) }}</span>
      </div>
      <div class="flex justify-between border-b border-slate-200 pb-1.5">
        <span class="text-slate-500 font-bold uppercase tracking-wider">Brut imposable (ITS) :</span>
        <span class="font-bold font-mono text-slate-900">{{ formatXOF(bulletin.net_imposable) }}</span>
      </div>
    </div>

    <!-- High-contrast Premium Net à Payer Callout -->
    <div class="bg-green-600 rounded-lg p-5 text-white flex justify-between items-center shadow-flat">
      <div class="space-y-0.5">
        <p class="text-[9px] font-black uppercase tracking-widest text-green-200">NET À PAYER</p>
        <p class="text-3xl font-black tracking-tight font-mono">
          {{ formatXOF(bulletin.net_a_payer) }}
        </p>
      </div>
      <div class="text-right text-[10px] text-green-100 leading-snug max-w-[160px] font-sans font-bold">
        Versement par virement bancaire.<br />
        <span class="italic text-[9px] text-green-200">Conservez ce bulletin sans limite de durée.</span>
      </div>
    </div>

  </div>

  <!-- Bottom Tables: Monthly/Annual Cumulates & Vacation Tracker -->
  <div v-if="bulletin.cumuls" class="mt-8 border-t-2 border-slate-200 pt-6 grid grid-cols-1 md:grid-cols-3 gap-6">
    
    <!-- Cumuls Table (cols-span 2) -->
    <div class="md:col-span-2 space-y-2">
      <h4 class="text-xs font-bold text-navy-900 uppercase tracking-wider">Cumuls Période et Annuel</h4>
      <div class="overflow-x-auto rounded-lg border-2 border-slate-200 shadow-flat">
        <table class="min-w-full divide-y divide-slate-200 text-[10px] text-left">
          <thead class="bg-slate-100 font-bold text-slate-650 border-b border-slate-200">
            <tr>
              <th scope="col" class="px-2 py-1.5">Période</th>
              <th scope="col" class="px-2 py-1.5 text-right">Heures/Jours</th>
              <th scope="col" class="px-2 py-1.5 text-right">Brut (FCFA)</th>
              <th scope="col" class="px-2 py-1.5 text-right">Brut CNPS</th>
              <th scope="col" class="px-2 py-1.5 text-right">Retraite</th>
              <th scope="col" class="px-2 py-1.5 text-right">IBS</th>
              <th scope="col" class="px-2 py-1.5 text-right">CMU</th>
            </tr>
          </thead>
          <tbody class="divide-y divide-slate-150 font-mono text-slate-700 bg-white">
            <tr class="hover:bg-slate-50/50">
              <td class="px-2 py-1.5 font-sans font-bold text-slate-900">Mensuel</td>
              <td class="px-2 py-1.5 text-right font-semibold">{{ bulletin.cumuls.mensuel.heures_jours }} {{ contrat?.unite_temps === 'Jours' ? 'j' : 'h' }}</td>
              <td class="px-2 py-1.5 text-right font-semibold">{{ formatXOF(bulletin.cumuls.mensuel.salaire_brut) }}</td>
              <td class="px-2 py-1.5 text-right font-semibold">{{ formatXOF(bulletin.cumuls.mensuel.brut_cnps) }}</td>
              <td class="px-2 py-1.5 text-right font-semibold">{{ formatXOF(bulletin.cumuls.mensuel.cot_retraite) }}</td>
              <td class="px-2 py-1.5 text-right font-semibold">{{ formatXOF(bulletin.cumuls.mensuel.ibs) }}</td>
              <td class="px-2 py-1.5 text-right font-semibold">{{ formatXOF(bulletin.cumuls.mensuel.cmu) }}</td>
            </tr>
            <tr class="hover:bg-slate-50/50 bg-slate-50/30">
              <td class="px-2 py-1.5 font-sans font-bold text-slate-900">Annuel</td>
              <td class="px-2 py-1.5 text-right font-semibold">{{ bulletin.cumuls.annuel.heures_jours }} {{ contrat?.unite_temps === 'Jours' ? 'j' : 'h' }}</td>
              <td class="px-2 py-1.5 text-right font-semibold">{{ formatXOF(bulletin.cumuls.annuel.salaire_brut) }}</td>
              <td class="px-2 py-1.5 text-right font-semibold">{{ formatXOF(bulletin.cumuls.annuel.brut_cnps) }}</td>
              <td class="px-2 py-1.5 text-right font-semibold">{{ formatXOF(bulletin.cumuls.annuel.cot_retraite) }}</td>
              <td class="px-2 py-1.5 text-right font-semibold">{{ formatXOF(bulletin.cumuls.annuel.ibs) }}</td>
              <td class="px-2 py-1.5 text-right font-semibold">{{ formatXOF(bulletin.cumuls.annuel.cmu) }}</td>
            </tr>
          </tbody>
        </table>
      </div>
    </div>

    <!-- Congés Payés Card -->
    <div class="space-y-2">
      <h4 class="text-xs font-bold text-navy-900 uppercase tracking-wider">Congés Payés</h4>
      <div class="bg-white border-2 border-slate-200 rounded-lg p-3 space-y-1.5 shadow-flat text-[10px] text-slate-650">
        <div class="flex justify-between font-mono font-semibold">
          <span>Droits acquis (Cumul) :</span>
          <span class="font-bold text-slate-900">{{ bulletin.cumuls?.annuel?.conges_acquis?.toFixed(2) }} j</span>
        </div>
        <div class="flex justify-between font-mono font-semibold">
          <span>Pris ce mois :</span>
          <span class="font-bold text-slate-900">{{ bulletin.cumuls?.mensuel?.conges_pris?.toFixed(2) }} j</span>
        </div>
        <div
          v-for="periode in bulletin.cumuls?.conges_par_annee || []"
          :key="periode.libelle"
          class="flex justify-between font-mono font-semibold border-t border-slate-100 pt-1.5"
        >
          <span>{{ periode.libelle }} :</span>
          <span class="text-right">
            {{ periode.droits.toFixed(2) }} − {{ periode.pris.toFixed(2) }} pris =
            <span class="font-bold text-slate-900">{{ periode.solde.toFixed(2) }} j</span>
          </span>
        </div>
        <div class="flex justify-between font-mono border-t border-slate-200 pt-1.5 font-semibold">
          <span>Solde disponible :</span>
          <span class="font-bold text-green-700 text-sm">{{ bulletin.cumuls?.mensuel?.conges_solde?.toFixed(2) }} jours</span>
        </div>
        <!-- Base du calcul : sans elle, un droit nul ne s'explique pas. -->
        <div
          v-if="bulletin.cumuls?.mois_anciennete !== null && bulletin.cumuls?.mois_anciennete !== undefined"
          class="text-slate-500 pt-1 border-t border-slate-100"
        >
          Ancienneté retenue : {{ bulletin.cumuls.mois_anciennete }} mois
          <span v-if="bulletin.cumuls?.debut_anciennete">
            (depuis le {{ new Date(bulletin.cumuls.debut_anciennete).toLocaleDateString('fr-FR') }})
          </span>
        </div>
        <p
          v-if="bulletin.cumuls?.periode_avant_contrat"
          class="bg-amber-50 border-l-2 border-amber-400 text-amber-800 px-2 py-1.5 mt-1"
        >
          Ce bulletin couvre une période antérieure au début du contrat :
          aucun droit à congés n'est encore acquis.
        </p>
      </div>
    </div>

  </div>

</div>
</template>
