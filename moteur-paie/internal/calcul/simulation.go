package calcul

import (
	"fmt"
	"math"
	"strings"

	pb "payohada/moteur-paie/gen/paie/v1"
)

// ErreurSaisie signale une saisie invalide (renvoyée en InvalidArgument).
type ErreurSaisie struct{ Message string }

func (e ErreurSaisie) Error() string { return e.Message }

type noyauSimulation struct {
	lignes                     []*pb.Ligne
	brut, cs, cp, net          float64
	netImposable               float64
	ibs, ricf, cmuS, retraiteS float64
}

// simulerNoyau reproduit le calcul en mémoire d'un bulletin simulé.
// Ses règles diffèrent volontairement de celles du bulletin réel sur quelques
// points historiques (heures par jour fixes, majorations par sous-chaîne,
// ordre de cumul des cotisations) : elles sont conservées à l'identique.
func simulerNoyau(r *pb.SimulerBulletinRequest, baseVal float64) noyauSimulation {
	unite := r.GetUniteTemps()
	if unite == "" {
		unite = "Heures"
	}
	baseStandard := 30.0
	if unite != "Jours" {
		baseStandard = 173.33
		if h := r.GetHoraireMensuelStandard(); h != 0 {
			baseStandard = h
		}
	}

	brutRef, baseBrut, surBrut := ResoudreBrutEtSursalaire(unite, r.GetTypeSalaire(), baseStandard, baseVal, r.GetSursalaire())
	tauxBase, tauxAffiche := 0.0, 0.0
	if baseStandard > 0 {
		tauxBase = brutRef / baseStandard
		tauxAffiche = baseBrut / baseStandard
	}

	var lignes []*pb.Ligne
	l := nouvelleLigne("BASE", "Salaire de base")
	l.SalaireBase, l.BaseS, l.TauxS, l.MontantPr = ptr(Arrondi2(baseBrut)), ptr(baseStandard), ptr(Arrondi2(tauxAffiche)), ptr(Arrondi2(baseBrut))
	lignes = append(lignes, l)

	if surBrut > 0 {
		l := nouvelleLigne("SURSALAIRE", "Sursalaire")
		l.SalaireBase, l.MontantPr = ptr(Arrondi2(surBrut)), ptr(Arrondi2(surBrut))
		l.BaseS, l.TauxS = nil, nil
		if unite == "Jours" {
			l.BaseS = ptr(30.0)
			if t := surBrut / 30.0; t > 0 {
				l.TauxS = ptr(Arrondi2(t))
			}
		}
		lignes = append(lignes, l)
	}

	for _, a := range r.GetAbsences() {
		var quantite, taux float64
		if unite == "Jours" {
			switch {
			case a.GetNbrJours() > 0:
				quantite = a.GetNbrJours()
			case a.GetNbrHeures() > 0:
				quantite = a.GetNbrHeures() / 7.0
			}
			taux = brutRef / 30.0
		} else {
			switch {
			case a.GetNbrHeures() > 0:
				quantite = a.GetNbrHeures()
			case a.GetNbrJours() > 0:
				quantite = float64(a.GetNbrJours() * 8.0)
			}
			taux = tauxBase
		}
		deduction := float64(quantite * taux)
		code := "ABS_" + strings.ToUpper(a.GetCode())

		if estCongeRemunere(a.GetCode()) {
			libelle := "Heures congés pris"
			if unite == "Jours" {
				libelle = "Jours congés pris"
			}
			pris := nouvelleLigne("CONGES_PRIS", libelle)
			pris.SalaireBase, pris.BaseS, pris.TauxS, pris.MontantPr = ptr(Arrondi2(deduction)), ptr(quantite), ptr(Arrondi2(taux)), ptr(Arrondi2(deduction))
			lignes = append(lignes, pris)
			abs := nouvelleLigne(code, "Absences congés pris")
			abs.SalaireBase, abs.BaseS, abs.TauxS, abs.MontantPr = ptr(-Arrondi2(deduction)), ptr(quantite), ptr(Arrondi2(taux)), ptr(-Arrondi2(deduction))
			lignes = append(lignes, abs)
		} else {
			abs := nouvelleLigne(code, "Absence non rémunérée")
			abs.SalaireBase, abs.BaseS, abs.TauxS, abs.MontantPr = ptr(-Arrondi2(deduction)), ptr(quantite), ptr(Arrondi2(taux)), ptr(-Arrondi2(deduction))
			lignes = append(lignes, abs)
		}
	}

	for _, hs := range r.GetHeuresSup() {
		code := hs.GetCode()
		maj := 1.0
		switch {
		case strings.Contains(code, "15"):
			maj = 1.15
		case strings.Contains(code, "25"):
			maj = 1.25
		case strings.Contains(code, "50"):
			maj = 1.50
		}
		tauxHs := float64(tauxBase * maj)
		gain := float64(hs.GetNombre() * tauxHs)
		pct := ArrondiEntier(float64((maj - 1) * 100))
		libelle := fmt.Sprintf("Heures supplémentaires majorées à %d%%", pct)
		if strings.Contains(code, "15") {
			libelle = fmt.Sprintf("Heures supplémentaires à %d%%", pct)
		}
		l := nouvelleLigne(strings.ToUpper(code), libelle)
		l.SalaireBase, l.BaseS, l.TauxS, l.MontantPr = ptr(Arrondi2(gain)), ptr(hs.GetNombre()), ptr(Arrondi2(tauxHs)), ptr(Arrondi2(gain))
		lignes = append(lignes, l)
	}

	// Absences sans dates en simulation : les jours saisis sont retirés tels quels.
	joursAbsents := 0.0
	for _, a := range r.GetAbsences() {
		if a.GetNbrJours() > 0 {
			joursAbsents += a.GetNbrJours()
		} else {
			joursAbsents += math.Max(0, a.GetNbrHeures()) / 8.0
		}
	}
	primes, primesTransport := separerTransport(r.GetPrimes())
	lignesTransp, transport := lignesTransport(
		r.GetIndemniteTransport(), primesTransport, Arrondi2(math.Max(0, joursOuvrablesMois-joursAbsents)),
	)
	for _, p := range primes {
		lignes = append(lignes, lignePrime(p, strings.ToUpper(p.GetCode())))
	}

	brut := 0.0
	for _, l := range lignes {
		brut += valeur(l.MontantPr)
	}

	k := constantes(r.GetConstantes())
	cs, cp := 0.0, 0.0
	tauxAt := 2.0
	if r.TauxAt != nil && *r.TauxAt > 0 {
		tauxAt = *r.TauxAt
	}
	pfPlafond := k.val("CNPS_PF_PLAFOND", 75000.0)
	pfTauxP := k.val("CNPS_PF_TAUX_P", 5.0)
	retPlafond := k.val("CNPS_RETRAITE_PLAFOND", 3375000.0)
	retTauxS := k.val("CNPS_RETRAITE_TAUX_S", 6.3)
	retTauxP := k.val("CNPS_RETRAITE_TAUX_P", 7.7)
	atPlafond := k.val("CNPS_AT_PLAFOND", 75000.0)
	matPlafond := k.val("CNPS_MATERNITE_PLAFOND", 75000.0)
	matTauxP := k.val("CNPS_MATERNITE_TAUX_P", 0.75)
	cmuS := k.val("CMU_MONTANT_S", 500.0)
	cmuP := k.val("CMU_MONTANT_P", 500.0)
	ricfParPart := math.Abs(k.val("RICF_MONTANT", -11000.0))

	// Mêmes règles que le bulletin ; transport et téléphone hors bases.
	ajustIts, ajustCnps := ajusterBases(brut, 0, primes, k)
	netImposable := math.Max(0, brut+ajustIts)
	assietteCnps := math.Max(0, brut+ajustCnps)
	ibs, parts, ricfApplicable := CalculerIts(netImposable, r.GetSituationMatrimoniale(), int(r.GetEnfantsCharge()), ricfParPart)
	ricf := -ricfApplicable

	cnTauxP := k.val("CN_TAUX_P_LOC", 1.5)
	if r.GetExpatrie() {
		cnTauxP = k.val("CN_TAUX_P_EXP", 8.0)
	}
	taTauxP := k.val("TA_TAUX_P", 0.4)
	tfcTauxP := k.val("TFC_TAUX_P", 0.6)

	l = nouvelleLigne("IBS", "Impôt brut sur salaire")
	l.BaseS, l.TauxS, l.MontantCs = ptr(Arrondi2(netImposable)), ptr(0), ptr(Arrondi2(ibs))
	lignes = append(lignes, l)
	cs += ibs

	lignes = append(lignes, ligneRicf(netImposable, parts, ricfApplicable))
	cs += ricf

	plafonne := func(plafond float64) float64 { return math.Min(assietteCnps, plafond) }
	baseRetraite := plafonne(retPlafond)
	retS := float64(baseRetraite * (retTauxS / 100.0))
	retP := float64(baseRetraite * (retTauxP / 100.0))
	cs += retS
	cp += retP
	l = nouvelleLigne("CNPS_RETRAITE", "CNPS - Retraite")
	l.BaseS, l.BaseP, l.TauxS, l.TauxP = ptr(Arrondi2(baseRetraite)), ptr(Arrondi2(baseRetraite)), ptr(retTauxS), ptr(retTauxP)
	l.MontantCs, l.MontantCp = ptr(Arrondi2(retS)), ptr(Arrondi2(retP))
	lignes = append(lignes, l)

	l = nouvelleLigne("CMU_S", "Cotisation CMU part salariale")
	l.BaseS, l.TauxS, l.MontantCs = ptr(500.0), ptr(100.0), ptr(Arrondi2(cmuS))
	lignes = append(lignes, l)
	cs += cmuS

	for _, t := range []struct {
		code, libelle string
		taux          float64
	}{
		{"CN", "Contribution nationale", cnTauxP},
		{"TA", "Taxe d'apprentissage", taTauxP},
		{"TFC", "Taxe Formation continue", tfcTauxP},
	} {
		m := float64(netImposable * (t.taux / 100.0))
		cp += m
		l := nouvelleLigne(t.code, t.libelle)
		l.BaseP, l.TauxP, l.MontantCp = ptr(Arrondi2(netImposable)), ptr(t.taux), ptr(Arrondi2(m))
		lignes = append(lignes, l)
	}
	for _, t := range []struct {
		code, libelle string
		plafond, taux float64
	}{
		{"CNPS_PF", "CNPS - Prestations Familiales", pfPlafond, pfTauxP},
		{"CNPS_AT", "CNPS - Accidents du Travail et Maladies Pro.", atPlafond, tauxAt},
		{"CNPS_MATERNITE", "CNPS - Assurance Maternité", matPlafond, matTauxP},
	} {
		base := plafonne(t.plafond)
		m := float64(base * (t.taux / 100.0))
		cp += m
		l := nouvelleLigne(t.code, t.libelle)
		l.BaseP, l.TauxP, l.MontantCp = ptr(Arrondi2(base)), ptr(t.taux), ptr(Arrondi2(m))
		lignes = append(lignes, l)
	}

	l = nouvelleLigne("CMU_P", "Cotisation CMU part patronale")
	l.BaseP, l.TauxP, l.MontantCp = ptr(500.0), ptr(100.0), ptr(Arrondi2(cmuP))
	lignes = append(lignes, l)
	cp += cmuP

	acompte := r.GetAcompte()
	if acompte > 0 {
		l := nouvelleLigne("ACOMPTE", "Retenues divers services ex : acomptes")
		l.MontantCs = ptr(Arrondi2(acompte))
		lignes = append(lignes, l)
	}

	// Hors bases : tout au bas, comme sur le bulletin.
	lignes = append(lignes, lignesTransp...)
	telephone := r.GetDotationTelephonique()
	if telephone > 0 {
		l := nouvelleLigne("TELEPHONE", "Dotation téléphonique")
		l.MontantPr = ptr(Arrondi2(telephone))
		lignes = append(lignes, l)
	}

	return noyauSimulation{
		lignes: lignes, brut: brut, cs: cs, cp: cp,
		net: brut - cs - acompte + transport + telephone, netImposable: netImposable,
		ibs: ibs, ricf: ricf, cmuS: cmuS, retraiteS: retS,
	}
}

// dichotomie recherche le montant contractuel dont `mesure` atteint `cible`.
func dichotomie(cible float64, mesure func(float64) float64) float64 {
	bas, haut := 0.0, float64(cible*5.0)
	if haut < 1_000_000.0 {
		haut = 5_000_000.0
	}
	for range 50 {
		milieu := (bas + haut) / 2.0
		v := mesure(milieu)
		if math.Abs(v-cible) < 0.1 {
			return milieu
		}
		if v < cible {
			bas = milieu
		} else {
			haut = milieu
		}
	}
	return (bas + haut) / 2.0
}

// SimulerBulletin simule un bulletin en mémoire. En mode `net` ou `brut`, le
// montant de base est recherché par dichotomie jusqu'à atteindre la cible.
func SimulerBulletin(r *pb.SimulerBulletinRequest) (*pb.SimulerBulletinResponse, error) {
	unite := r.GetUniteTemps()
	if unite == "" {
		unite = "Heures"
	}
	baseStandard := 173.33
	if h := r.GetHoraireMensuelStandard(); h != 0 {
		baseStandard = h
	}
	cible := r.GetSalaireHoraire()
	if r.GetTypeSalaire() == "Mensuel" {
		cible = r.GetSalaireMensuel()
	}

	var baseVal float64
	switch r.GetModeCalcul() {
	case "net":
		if cible <= 0 {
			return nil, ErreurSaisie{"Le salaire net cible doit être supérieur à 0."}
		}
		// L'acompte se déduit du net négocié : il ne doit pas relever le brut.
		baseVal = dichotomie(cible, func(m float64) float64 { return simulerNoyau(r, m).net + r.GetAcompte() })
	case "brut":
		if cible <= 0 {
			return nil, ErreurSaisie{"Le salaire brut cible doit être supérieur à 0."}
		}
		baseVal = dichotomie(cible, func(m float64) float64 { return simulerNoyau(r, m).brut })
	default:
		baseVal = cible
	}

	n := simulerNoyau(r, baseVal)

	joursAbsences, heuresSupp := 0.0, 0.0
	var brutCnps *float64
	for _, l := range n.lignes {
		if strings.HasPrefix(l.Code, "ABS_") && l.BaseS != nil {
			joursAbsences += *l.BaseS
		}
		if strings.HasPrefix(l.Code, "HS_") && l.BaseS != nil {
			heuresSupp += *l.BaseS
		}
		if brutCnps == nil && l.Code == "CNPS_RETRAITE" && l.BaseS != nil {
			brutCnps = l.BaseS
		}
	}
	heuresJours := baseStandard - joursAbsences + heuresSupp
	if unite == "Jours" {
		heuresJours = 30.0 - joursAbsences
	}
	cnps := n.brut
	if brutCnps != nil {
		cnps = *brutCnps
	}

	return &pb.SimulerBulletinResponse{
		SalaireBrut:           Arrondi2(n.brut),
		CotisationsSalariales: Arrondi2(n.cs),
		CotisationsPatronales: Arrondi2(n.cp),
		NetAPayer:             Arrondi2(n.net),
		NetImposable:          Arrondi2(n.netImposable),
		Lignes:                n.lignes,
		Cumuls: &pb.CumulSimulation{
			HeuresJours:   Arrondi2(heuresJours),
			HeuresSupp:    Arrondi2(heuresSupp),
			JoursAbsences: Arrondi2(joursAbsences),
			SalaireBrut:   Arrondi2(n.brut),
			BrutImposable: Arrondi2(n.netImposable),
			BrutCnps:      Arrondi2(cnps),
			BrutConges:    Arrondi2(n.brut),
			Ibs:           Arrondi2(n.ibs),
			Ricf:          Arrondi2(math.Abs(n.ricf)),
			Cmu:           Arrondi2(n.cmuS),
			CotRetraite:   Arrondi2(n.retraiteS),
		},
	}, nil
}
