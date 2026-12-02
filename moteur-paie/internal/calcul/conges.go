package calcul

import (
	"math"

	pb "payohada/moteur-paie/gen/paie/v1"
)

// Congés payés et gratification annuelle.
//
// * Code du travail art. 25.1 : 2,2 jours ouvrables par mois (minimum légal) ;
//   la convention collective en accorde 2,5, plus favorable, qui fait foi.
// * Convention collective art. 71-72 : salaire journalier = mensuel moyen / 30,
//   indemnité sur les jours calendaires.
// * Décret n° 98-39 art. 12, 14, 16 : allocation principale = 1/12 de la
//   rémunération totale de la période de référence.
// * Convention collective art. 53 : gratification ≥ 3/4 du SMHC, proratisée
//   sur une année de 360 jours.

const (
	JoursCongesParMois              = 2.5
	DiviseurSalaireJournalier       = 30.0
	CoefficientOuvrablesCalendaires = 1.25
	FractionAllocationPrincipale    = 1.0 / 12.0
	MethodeConventionnelle          = "conventionnelle"
	MethodeDecret                   = "decret"
	TauxGratificationMinimum        = 0.75
	BaseAnnuelleJours               = 360.0
)

type majorationAnciennete struct {
	plafond int // 0 = pas de plafond
	jours   int
}

var majorationsAnciennete = []majorationAnciennete{
	{5, 0}, {10, 1}, {15, 2}, {20, 3}, {25, 5}, {30, 7}, {0, 8},
}

// MajorationAnciennete : jours de congés supplémentaires selon l'ancienneté.
func MajorationAnciennete(anneesRevolues float64) int {
	annees := math.Max(0, anneesRevolues)
	for _, m := range majorationsAnciennete {
		if m.plafond == 0 || annees < float64(m.plafond) {
			return m.jours
		}
	}
	return 0
}

// CalculerCongesPayes : droits acquis et indemnité (méthodes conventionnelle et décret).
func CalculerCongesPayes(r *pb.CongesPayesRequest) *pb.ResultatConges {
	total, nombre := 0.0, 0
	for _, v := range r.GetRemunerations() {
		if v != nil && v.Valeur != nil {
			total += *v.Valeur
			nombre++
		}
	}
	moyenne := 0.0
	if nombre > 0 {
		moyenne = total / float64(nombre)
	}
	journalier := 0.0
	if moyenne != 0 {
		journalier = moyenne / DiviseurSalaireJournalier
	}

	mois := math.Max(0, r.GetMoisService())
	principaux := float64(mois * JoursCongesParMois)
	supplementaires := math.Max(0, r.GetJoursSupplementaires())
	totalAcquis := principaux + supplementaires
	pris := math.Max(0, r.GetJoursPris())
	soldeOuvrables := math.Max(0, totalAcquis-pris)
	soldeCalendaires := float64(soldeOuvrables * CoefficientOuvrablesCalendaires)

	montantConventionnel := float64(journalier * soldeCalendaires)
	allocation := float64(total * FractionAllocationPrincipale)
	montantDecret := 0.0
	if principaux > 0 {
		montantDecret = float64((allocation / principaux) * soldeOuvrables)
	}

	var comparaison string
	switch {
	case montantConventionnel > montantDecret:
		comparaison = "Méthode conventionnelle supérieure dans cette saisie"
	case montantDecret > montantConventionnel:
		comparaison = "Méthode du décret supérieure dans cette saisie"
	default:
		comparaison = "Montants identiques"
	}

	methode := r.GetMethode()
	if methode != MethodeConventionnelle && methode != MethodeDecret {
		methode = MethodeConventionnelle
	}
	retenu := montantDecret
	switch {
	case r.MontantManuel != nil:
		retenu = *r.MontantManuel
	case methode == MethodeConventionnelle:
		retenu = montantConventionnel
	}

	var alertes []string
	if nombre == 0 {
		alertes = append(alertes, "Aucune rémunération saisie sur la période de référence.")
	}
	if mois <= 0 {
		alertes = append(alertes, "Le nombre de mois de service ouvrant droit au congé doit être renseigné.")
	}
	if journalier <= 0 {
		alertes = append(alertes, "Le salaire journalier est nul : vérifiez les rémunérations saisies.")
	}

	return &pb.ResultatConges{
		RemunerationTotale:        Arrondi2(total),
		NombreMoisRemuneres:       int32(nombre),
		SalaireMensuelMoyen:       Arrondi2(moyenne),
		SalaireJournalier:         Arrondi2(journalier),
		MoisService:               Arrondi2(mois),
		JoursPrincipauxAcquis:     Arrondi2(principaux),
		JoursSupplementaires:      Arrondi2(supplementaires),
		TotalJoursAcquis:          Arrondi2(totalAcquis),
		JoursPris:                 Arrondi2(pris),
		SoldeJoursOuvrables:       Arrondi2(soldeOuvrables),
		SoldeJoursCalendaires:     Arrondi2(soldeCalendaires),
		JoursAncienneteIndicatifs: int32(MajorationAnciennete(r.GetAncienneteAnnees())),
		MontantConventionnel:      Arrondi2(montantConventionnel),
		MontantDecret:             Arrondi2(montantDecret),
		MethodeRetenue:            methode,
		MontantRetenu:             Arrondi2(retenu),
		AllocationPrincipale:      Arrondi2(allocation),
		Comparaison:               comparaison,
		Alertes:                   alertes,
	}
}

// CalculerGratification : minimum conventionnel (75 % du SMHC proratisé) ou
// avantage d'entreprise, le plus favorable au salarié.
func CalculerGratification(r *pb.GratificationRequest) *pb.ResultatGratification {
	smhc := math.Max(0, r.GetSmhcMensuel())
	jours := math.Max(0, r.GetJoursService()-math.Max(0, r.GetJoursADeduire()))
	jours = math.Min(jours, BaseAnnuelleJours)
	prorata := jours / BaseAnnuelleJours

	minimumPlein := float64(smhc * TauxGratificationMinimum)
	minimumProratise := float64(minimumPlein * prorata)

	taux := math.Max(0, r.GetTauxEntreprise())
	montantTaux := 0.0
	if taux > 0 {
		montantTaux = float64(float64(smhc*taux) * prorata)
	}
	montantFixe := float64(math.Max(0, r.GetMontantFixeAnnuelEntreprise()) * prorata)
	meilleur := math.Max(montantTaux, montantFixe)

	var alertes []string
	if smhc <= 0 {
		alertes = append(alertes, "Renseignez le salaire minimum conventionnel mensuel (SMHC) de la "+
			"catégorie : la gratification ne peut pas être calculée sans lui.")
	}
	if jours <= 0 {
		alertes = append(alertes, "Aucun temps de service retenu sur l'année de référence.")
	}

	return &pb.ResultatGratification{
		SmhcMensuel:                    Arrondi2(smhc),
		JoursService:                   Arrondi2(jours),
		Prorata:                        Arrondi(prorata, 6),
		MinimumAnnuelTempsPlein:        Arrondi2(minimumPlein),
		MinimumConventionnelProratise:  Arrondi2(minimumProratise),
		MontantParTauxEntreprise:       Arrondi2(montantTaux),
		MontantFixeEntrepriseProratise: Arrondi2(montantFixe),
		MeilleurMontantEntreprise:      Arrondi2(meilleur),
		GratificationRetenue:           Arrondi2(math.Max(minimumProratise, meilleur)),
		Alertes:                        alertes,
	}
}
