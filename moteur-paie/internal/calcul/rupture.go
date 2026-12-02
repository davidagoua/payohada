package calcul

import (
	"fmt"
	"math"

	pb "payohada/moteur-paie/gen/paie/v1"
)

// Indemnités de rupture et de décès.
//
// * Décret n° 2017-210 du 30 mars 2017 : un an de service minimum, absence
//   de faute lourde ; barème 30 % (≤ 5 ans), 35 % (6-10 ans), 40 % (> 10 ans)
//   sur le salaire global mensuel moyen des 12 derniers mois ; frais
//   funéraires 3, 4 ou 6 × le SMHC.
// * Code du travail, art. 15.8 : indemnité de fin de CDD de 3 %.

type trancheRupture struct {
	borne int // 0 = pas de borne (dernière tranche)
	taux  float64
}

var baremeRupture = []trancheRupture{{60, 0.30}, {120, 0.35}, {0, 0.40}}

var libellesTranches = []string{"1re à 5e année", "6e à 10e année", "Au-delà de 10 ans"}

const (
	AncienneteMinimumMois         = 12
	LimiteFraisFunerairesTranche1 = 60
	LimiteFraisFunerairesTranche2 = 120
	TauxFinCdd                    = 0.03
)

// Motifs de fin de CDD, dans l'ordre de priorité du calcul.
var (
	motifsFinCddDue = map[string]string{
		"terme_normal_sans_cdi": "Terme normal du contrat, sans conclusion d'un CDI",
	}
	motifsExclusionFinCdd = map[string]string{
		"refus_cdi_equivalent":       "Refus d'un CDI pour le même emploi ou un emploi similaire à rémunération au moins équivalente",
		"rupture_initiative_salarie": "Rupture anticipée à l'initiative du salarié",
		"faute_lourde":               "Rupture consécutive à une faute lourde du salarié",
		"cdi_conclu":                 "Un CDI a été conclu à l'issue du CDD",
	}
	motifsFinCddAVerifier = map[string]string{
		"autre": "Situation particulière à vérifier juridiquement",
	}
)

// SalaireGlobalMoyen retourne (moyenne, total, nombre) des mois renseignés.
func SalaireGlobalMoyen(salaires []*pb.ValeurOptionnelle) (float64, float64, int) {
	total, n := 0.0, 0
	for _, s := range salaires {
		if s != nil && s.Valeur != nil {
			total += *s.Valeur
			n++
		}
	}
	if n == 0 {
		return 0, 0, 0
	}
	return total / float64(n), total, n
}

// CalculerIndemniteRupture : licenciement (art. 4) ou départ à la retraite (art. 5).
func CalculerIndemniteRupture(r *pb.IndemniteRuptureRequest) *pb.ResultatIndemniteRupture {
	moyenne, total, nombre := SalaireGlobalMoyen(r.GetSalaires_12Mois())
	mois := max(0, int(r.GetAncienneteMois()))
	minimumRequis := r.AncienneteMinimumRequise == nil || *r.AncienneteMinimumRequise

	res := &pb.ResultatIndemniteRupture{
		AncienneteMois:        int32(mois),
		AncienneteAnnees:      Arrondi(float64(mois)/12, 4),
		SalaireGlobalMoyen:    Arrondi2(moyenne),
		TotalSalairesRetenus:  Arrondi2(total),
		NombreSalairesRetenus: int32(nombre),
	}
	motif := func(m string) *pb.ResultatIndemniteRupture {
		res.MotifIneligibilite = &m
		return res
	}

	if r.GetFauteLourde() {
		return motif("Faute lourde retenue : aucune indemnité n'est due (art. 2).")
	}
	if minimumRequis && mois < AncienneteMinimumMois {
		return motif(fmt.Sprintf("Ancienneté de %d mois inférieure au minimum d'un an (art. 2).", mois))
	}
	if !minimumRequis && mois <= 0 {
		return motif("Aucune ancienneté acquise.")
	}

	precedente := 0
	montantTotal := 0.0
	for i, t := range baremeRupture {
		var moisTranche int
		if t.borne == 0 {
			moisTranche = max(0, mois-precedente)
		} else {
			moisTranche = max(0, min(mois, t.borne)-precedente)
			precedente = t.borne
		}
		annees := float64(moisTranche) / 12.0
		montant := float64(float64(annees*t.taux) * moyenne)
		montantTotal += montant
		res.Tranches = append(res.Tranches, &pb.TrancheIndemnite{
			Libelle:            libellesTranches[i],
			MoisRetenus:        float64(moisTranche),
			AnneesEquivalentes: Arrondi(annees, 4),
			Taux:               t.taux,
			SalaireReference:   Arrondi2(moyenne),
			Montant:            Arrondi2(montant),
		})
	}
	res.Eligible = true
	res.Montant = Arrondi2(montantTotal)
	return res
}

// MultiplicateurFraisFuneraires : 3 × jusqu'à 5 ans, 4 × de 6 à 10 ans, 6 × au-delà.
func MultiplicateurFraisFuneraires(ancienneteMois int) int {
	switch {
	case ancienneteMois <= LimiteFraisFunerairesTranche1:
		return 3
	case ancienneteMois <= LimiteFraisFunerairesTranche2:
		return 4
	default:
		return 6
	}
}

// CalculerIndemniteDeces : indemnité équivalente au licenciement et frais funéraires.
func CalculerIndemniteDeces(r *pb.IndemniteDecesRequest) *pb.ResultatIndemniteDeces {
	mois := max(0, int(r.GetAncienneteMois()))
	retraite := r.GetConditionsRetraiteRemplies()
	minimumRequis := !retraite
	rupture := CalculerIndemniteRupture(&pb.IndemniteRuptureRequest{
		Salaires_12Mois:          r.GetSalaires_12Mois(),
		AncienneteMois:           int32(mois),
		AncienneteMinimumRequise: &minimumRequis,
	})

	eligible := mois >= AncienneteMinimumMois || (retraite && mois > 0)
	var motif string
	switch {
	case eligible && retraite && mois < AncienneteMinimumMois:
		motif = "Conditions de départ à la retraite remplies"
	case eligible:
		motif = fmt.Sprintf("Ancienneté de %d mois (≥ 12 mois)", mois)
	default:
		motif = fmt.Sprintf("Ancienneté de %d mois inférieure à 12 mois et conditions de retraite non remplies", mois)
	}

	mult := MultiplicateurFraisFuneraires(mois)
	frais := float64(math.Max(0, r.GetSmhcMensuel()) * float64(mult))
	indemnite := 0.0
	var tranches []*pb.TrancheIndemnite
	if eligible {
		indemnite = rupture.Montant
		tranches = rupture.Tranches
	}
	return &pb.ResultatIndemniteDeces{
		AncienneteMois:                int32(mois),
		SalaireGlobalMoyen:            rupture.SalaireGlobalMoyen,
		Eligible:                      eligible,
		MotifEligibilite:              motif,
		IndemniteRupture:              indemnite,
		Tranches:                      tranches,
		MultiplicateurFraisFuneraires: int32(mult),
		SmhcMensuel:                   Arrondi2(r.GetSmhcMensuel()),
		FraisFuneraires:               Arrondi2(frais),
		Total:                         Arrondi2(indemnite + frais),
	}
}

// CalculerIndemniteFinCdd : 3 % du total brut du CDD selon le motif de fin.
func CalculerIndemniteFinCdd(r *pb.IndemniteFinCddRequest) *pb.ResultatFinCdd {
	total := math.Max(0, r.GetTotalBrutCdd())
	theorique := Arrondi2(float64(total * TauxFinCdd))
	res := &pb.ResultatFinCdd{TotalBrutCdd: Arrondi2(total), Taux: TauxFinCdd, IndemniteTheorique: theorique}
	m := r.GetMotifFin()
	if libelle, ok := motifsFinCddDue[m]; ok {
		res.Eligible, res.Motif, res.IndemniteDue = true, libelle, theorique
		return res
	}
	if libelle, ok := motifsExclusionFinCdd[m]; ok {
		res.Motif = libelle
		return res
	}
	if libelle, ok := motifsFinCddAVerifier[m]; ok {
		res.Motif = libelle
	} else {
		res.Motif = fmt.Sprintf("Motif « %s » non reconnu : vérification juridique requise", m)
	}
	return res
}
