/**
 * Régimes ITS et CNPS d'une prime, réglés dans le plan de paie.
 * Miroir de `backend/app/services/regimes_primes.py`.
 */
export interface RubriquePrime {
  code: string
  regime_its?: string | null
  regime_cnps?: string | null
  franchise_cnps_heures?: number | null
  franchise_cnps_par_unite?: boolean | null
}

export const REGIMES_ITS = [
  { label: 'Imposable en totalité', value: 'IMPOSABLE' },
  { label: 'Frais d\'emploi (plafond commun de 10 %)', value: 'FORFAIT_10' },
  { label: 'Frais réels exonérés', value: 'FRAIS_REELS' },
  { label: 'Transport (hors base, bas du bulletin)', value: 'TRANSPORT' }
]

export const REGIMES_CNPS = [
  { label: 'Soumis en totalité', value: 'SOUMIS' },
  { label: 'Franchise en SMIG horaire', value: 'FRANCHISE' },
  { label: 'Frais réels exclus', value: 'FRAIS_REELS' },
  { label: 'Transport (hors base, bas du bulletin)', value: 'TRANSPORT' }
]

/** L'exonération dépend-elle de justificatifs ? */
export const demandeJustificatif = (r?: RubriquePrime | null) =>
  ['FORFAIT_10', 'FRAIS_REELS'].includes(r?.regime_its || '') || r?.regime_cnps === 'FRAIS_REELS'

/** La franchise se compte-t-elle par unité (paniers) ? */
export const demandeNombre = (r?: RubriquePrime | null) =>
  r?.regime_cnps === 'FRANCHISE' && !!r?.franchise_cnps_par_unite

/** Résumé court pour les listes : « ITS 10 % · CNPS 3 × SMIG h/unité ». */
export const resumeRegime = (r?: RubriquePrime | null) => {
  const its = { FORFAIT_10: '10 %', FRAIS_REELS: 'frais réels', TRANSPORT: 'hors base' }[r?.regime_its || ''] || '100 %'
  const cnps = r?.regime_cnps === 'FRANCHISE'
    ? `au-delà de ${r.franchise_cnps_heures || 0} × SMIG h${r.franchise_cnps_par_unite ? ' / unité' : ''}`
    : { FRAIS_REELS: 'frais réels', TRANSPORT: 'hors base' }[r?.regime_cnps || ''] || '100 %'
  return `ITS ${its} · CNPS ${cnps}`
}
