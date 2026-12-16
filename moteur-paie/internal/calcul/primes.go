package calcul

import (
	"math"
	"strings"
	"time"

	pb "payohada/moteur-paie/gen/paie/v1"
)

// Régime fiscal et social des primes (Côte d'Ivoire).
//
// Par défaut une prime est soumise en totalité à l'ITS et à la CNPS. Les
// exceptions sont réglées par rubrique dans le plan de paie :
//
//   - frais d'emploi (article 116-1° du CGI) : exonérés d'ITS dans la limite de
//     10 % de la rémunération totale, tous forfaits confondus, et seulement
//     s'ils sont justifiés ;
//   - franchises CNPS (panier, salissure, tenue, outillage) : seule la part
//     au-dessus de n fois le SMIG horaire est cotisée ;
//   - frais réels : remboursements sur pièces, hors des deux bases ;
//   - transport : hors du brut et de toutes les bases, au bas du bulletin.
const (
	itsForfait    = "FORFAIT_10"
	cnpsFranchise = "FRANCHISE"
	fraisReels    = "FRAIS_REELS"
	transport     = "TRANSPORT"

	heuresMensuelles   = 173.33
	joursOuvrablesMois = 26.0
)

func codePrime(p *pb.Prime) string {
	return strings.ToUpper(strings.TrimSpace(p.GetCode()))
}

// separerAcomptes retire des primes les acomptes saisis avec elles (espace
// entreprise, import Excel) : déjà versés, ils se retiennent sur le net alors
// qu'une prime augmente le brut.
func separerAcomptes(primes []*pb.Prime) (gains []*pb.Prime, acomptes float64) {
	for _, p := range primes {
		switch codePrime(p) {
		case "AVANCE_ACOMPTE", "ACOMPTE":
			acomptes += math.Abs(p.GetMontant())
		default:
			gains = append(gains, p)
		}
	}
	return gains, acomptes
}

// separerTransport isole les primes de transport : code contenant
// « TRANSPORT », ou rubrique que le plan de paie classe en transport.
func separerTransport(primes []*pb.Prime) (autres, primesTransport []*pb.Prime) {
	for _, p := range primes {
		if strings.Contains(codePrime(p), transport) || p.GetRegime().GetIts() == transport {
			primesTransport = append(primesTransport, p)
		} else {
			autres = append(autres, p)
		}
	}
	return autres, primesTransport
}

// lignesTransport : lignes à porter au bas du bulletin, et leur total. Le
// montant du contrat vaut pour 26 jours ouvrables et se verse au prorata des
// jours travaillés ; une prime de transport est due telle que saisie.
func lignesTransport(mensuel float64, primes []*pb.Prime, jours float64) (lignes []*pb.Ligne, total float64) {
	if mensuel > 0 {
		taux := mensuel / joursOuvrablesMois
		montant := Arrondi2(float64(taux * jours))
		l := nouvelleLigne("TRANSPORT", "Indemnité de transport")
		l.BaseS, l.TauxS, l.MontantPr = ptr(jours), ptr(Arrondi2(taux)), ptr(montant)
		lignes = append(lignes, l)
		total += montant
	}
	somme := 0.0
	for _, p := range primes {
		somme += p.GetMontant()
	}
	if somme != 0 {
		libelle := ""
		if len(primes) == 1 {
			libelle = primes[0].GetLibelle()
		}
		l := nouvelleLigne("TRANSPORT_PRIME", libelleOu(libelle, "Indemnité de transport exceptionnelle"))
		l.BaseS, l.TauxS, l.MontantPr = nil, nil, ptr(Arrondi2(somme))
		lignes = append(lignes, l)
		total += Arrondi2(somme)
	}
	return lignes, total
}

// joursTravailles : jours ouvrables travaillés dans le mois, sur une base de 26.
//
// Toute absence retire ses jours, rémunérée (congés payés) ou non. Les
// dimanches d'une absence datée ne comptent pas, et un même jour couvert par
// deux saisies n'est retiré qu'une fois.
func joursTravailles(absences []*pb.AbsenceSaisie, annee, mois int, heuresParJour float64) float64 {
	debutMois := time.Date(annee, time.Month(mois), 1, 0, 0, 0, 0, time.UTC)
	finMois := debutMois.AddDate(0, 1, -1)
	ouvrables := 0
	for j := debutMois; !j.After(finMois); j = j.AddDate(0, 0, 1) {
		if j.Weekday() != time.Sunday {
			ouvrables++
		}
	}

	var parJour [32]float64
	absents := 0.0
	for _, a := range absences {
		saisis := a.GetNbrJours()
		if saisis <= 0 && heuresParJour > 0 {
			saisis = a.GetNbrHeures() / heuresParJour
		}
		debut, ok1 := ParseDate(a.GetDateDebut())
		fin, ok2 := ParseDate(a.GetDateFin())
		if !ok1 || !ok2 {
			absents += math.Max(0, saisis)
			continue
		}
		if debut.Before(debutMois) {
			debut = debutMois
		}
		if fin.After(finMois) {
			fin = finMois
		}
		var jours []int
		for j := debut; !j.After(fin); j = j.AddDate(0, 0, 1) {
			if j.Weekday() != time.Sunday {
				jours = append(jours, j.Day())
			}
		}
		// Moins de jours saisis que la période n'en couvre : demi-journées.
		part := 1.0
		if len(jours) > 0 && saisis > 0 {
			part = math.Min(1, saisis/float64(len(jours)))
		}
		for _, j := range jours {
			parJour[j] = math.Max(parJour[j], part)
		}
	}
	for _, part := range parJour {
		absents += part
	}
	if absents >= float64(ouvrables) { // mois entier, même s'il compte moins de 26 jours
		return 0
	}
	return Arrondi2(math.Max(0, joursOuvrablesMois-absents))
}

// estCongeRemunere : l'absence est payée comme un congé, sans perte de salaire.
// Un congé sans solde reste déduit.
func estCongeRemunere(code string) bool {
	motif := strings.ToUpper(code)
	switch strings.TrimSpace(motif) {
	case "CONGES", "CONGES_PAYES", "CP", "ABS_CP", "ABS_CONGES":
		return true
	}
	return strings.Contains(motif, "CONGE") && !strings.Contains(motif, "SANS")
}

// ajusterBases : écarts à ajouter au brut pour obtenir les bases de l'ITS et de
// la CNPS. `brut` comprend les primes et les avantages en nature, mais ni le
// transport ni la dotation téléphonique, hors de toutes les bases.
func ajusterBases(brut, avantagesEnNature float64, primes []*pb.Prime, k constantes) (its, cnps float64) {
	type cumul struct {
		regime          *pb.RegimePrime
		montant, nombre float64
	}
	var forfaits, reelsIts, reelsCnps float64
	// Franchise mensuelle : une seule par rubrique, même saisie en plusieurs fois.
	parRubrique := map[string]*cumul{}
	var ordre []string

	for _, p := range primes {
		regime := p.GetRegime()
		if regime == nil {
			continue
		}
		montant := math.Max(0, p.GetMontant())
		justifie := p.GetFraisJustifies()

		if justifie && regime.GetIts() == itsForfait {
			forfaits += montant
		} else if justifie && regime.GetIts() == fraisReels {
			reelsIts += montant
		}
		if justifie && regime.GetCnps() == fraisReels {
			reelsCnps += montant
		} else if regime.GetCnps() == cnpsFranchise {
			code := codePrime(p)
			c := parRubrique[code]
			if c == nil {
				c = &cumul{regime: regime}
				parRubrique[code] = c
				ordre = append(ordre, code)
			}
			c.montant += montant
			c.nombre += math.Max(0, p.GetNombre())
		}
	}

	smigHoraire := k.val("SMIG", 75_000.0) / heuresMensuelles
	franchises := 0.0
	for _, code := range ordre {
		c := parRubrique[code]
		unites := 1.0
		if c.regime.GetParUnite() {
			unites = c.nombre
		}
		franchises += math.Min(c.montant, float64(float64(c.regime.GetFranchiseHeures()*smigHoraire)*unites))
	}

	// Rémunération totale en espèces, hors transport, téléphone et remboursements.
	remuneration := math.Max(0, brut-avantagesEnNature-reelsIts)
	exonere := math.Min(forfaits, float64(remuneration*k.val("FRAIS_EMPLOI_TAUX", 10.0))/100.0)
	return -exonere - reelsIts, -franchises - reelsCnps
}

// avantagesDansLeBrut : avantages en nature compris dans le brut, hors
// rémunération en espèces.
func avantagesDansLeBrut(av *pb.ResultatAvantagesNature, options []*pb.OptionPaie) float64 {
	total := 0.0
	for _, o := range options {
		if strings.HasPrefix(o.GetCode(), "AVANTAGE_") {
			total += o.GetValeurNumerique()
		}
	}
	return total + av.GetAvantageImposable()
}
