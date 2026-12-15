const MOIS = [
  'Janvier', 'Février', 'Mars', 'Avril', 'Mai', 'Juin',
  'Juillet', 'Août', 'Septembre', 'Octobre', 'Novembre', 'Décembre'
]

/** Libellé d'une période de paie : `libellePeriode(3, 2025)` → « Mars 2025 ». */
export const libellePeriode = (mois: number | string, annee: number | string): string =>
  `${MOIS[Number(mois) - 1]} ${annee}`
