package calcul

import (
	"fmt"
	"log/slog"
	"math"
	"strings"
	"time"
	"unicode"

	"golang.org/x/text/unicode/norm"

	pb "payohada/moteur-paie/gen/paie/v1"
)

// ─────────────────────────────────────────────
//  Lignes
// ─────────────────────────────────────────────

// nouvelleLigne crée une ligne dont tous les montants valent 0. Mettre un
// champ à nil signifie « non renseigné » (None côté Python).
func nouvelleLigne(code, libelle string) *pb.Ligne {
	return &pb.Ligne{
		Code: code, Libelle: libelle,
		SalaireBase: ptr(0), BaseS: ptr(0), BaseP: ptr(0), TauxS: ptr(0), TauxP: ptr(0),
		MontantPr: ptr(0), MontantCs: ptr(0), MontantCp: ptr(0),
	}
}

func valeur(p *float64) float64 {
	if p == nil {
		return 0
	}
	return *p
}

// rendreCodesUniques suffixe les doublons (ABS_MALADIE, ABS_MALADIE_2…) : la
// base impose l'unicité de (bulletin, code).
func rendreCodesUniques(lignes []*pb.Ligne) {
	compte := map[string]int{}
	for _, l := range lignes {
		code := l.Code
		if code == "" {
			code = "LIGNE"
		}
		compte[code]++
		if compte[code] > 1 {
			l.Code = fmt.Sprintf("%s_%d", code, compte[code])
		}
	}
}

// ─────────────────────────────────────────────
//  Constantes
// ─────────────────────────────────────────────

type constantes map[string]float64

func (c constantes) val(code string, defaut float64) float64 {
	if v, ok := c[code]; ok {
		return v
	}
	return defaut
}

// ─────────────────────────────────────────────
//  Absences
// ─────────────────────────────────────────────

// heuresParJour : durée d'une journée de travail du contrat (base unique).
func heuresParJour(c *pb.ContratPaie) float64 {
	if c.HoraireTravail != nil || c.HoraireHebdo != nil || c.JoursHebdo != nil {
		jours := c.GetJoursHebdo()
		if jours == 0 {
			jours = 5.0
		}
		if h := c.GetHoraireHebdo(); h != 0 && jours > 0 {
			return Arrondi(h/jours, 4)
		}
		if h := c.GetHoraireTravail(); h != 0 && jours > 0 {
			return Arrondi(float64(h*12)/52/jours, 4)
		}
	}
	return 8.0
}

// codeTypeAbsence normalise un motif (« Congés payés » → « CONGES_PAYES »).
func codeTypeAbsence(motif string) string {
	if motif == "" {
		motif = "ABSENCE"
	}
	var b strings.Builder
	for _, r := range norm.NFD.String(motif) {
		if unicode.Is(unicode.Mn, r) {
			continue
		}
		b.WriteRune(r)
	}
	s := strings.ToUpper(b.String())
	return strings.NewReplacer(" ", "_", "'", "_", "-", "_").Replace(s)
}

// fusionnerAbsences ajoute aux absences saisies celles de la fiche salarié
// qui chevauchent le mois, sans doublonner une saisie manuelle identique.
func fusionnerAbsences(r *pb.CalculerBulletinRequest) []*pb.AbsenceSaisie {
	absences := append([]*pb.AbsenceSaisie{}, r.GetAbsences()...)
	debutMois := time.Date(int(r.GetAnnee()), time.Month(r.GetMois()), 1, 0, 0, 0, 0, time.UTC)
	finMois := debutMois.AddDate(0, 1, -1)
	hpj := heuresParJour(r.GetContrat())

	for _, a := range r.GetAbsencesRh() {
		debut, ok1 := ParseDate(a.GetDateDebut())
		fin, ok2 := ParseDate(a.GetDateFin())
		if !ok1 || !ok2 || debut.After(finMois) || fin.Before(debutMois) {
			continue
		}
		chevDebut, chevFin := debut, fin
		if chevDebut.Before(debutMois) {
			chevDebut = debutMois
		}
		if chevFin.After(finMois) {
			chevFin = finMois
		}
		jours := int(chevFin.Sub(chevDebut).Hours()/24) + 1
		code := codeTypeAbsence(a.GetTypeAbsence())
		sDebut, sFin := chevDebut.Format("2006-01-02"), chevFin.Format("2006-01-02")

		// Le contrôle porte aussi sur les absences RH déjà retenues : deux
		// fiches identiques ne comptent qu'une fois.
		doublon := false
		for _, s := range absences {
			if s.GetCode() == code && s.GetDateDebut() != "" && s.GetDateFin() != "" &&
				s.GetDateDebut()[:min(10, len(s.GetDateDebut()))] == sDebut &&
				s.GetDateFin()[:min(10, len(s.GetDateFin()))] == sFin {
				doublon = true
				break
			}
		}
		if !doublon {
			absences = append(absences, &pb.AbsenceSaisie{
				Code: code, DateDebut: sDebut, DateFin: sFin,
				NbrHeures: float64(float64(jours) * hpj), NbrJours: float64(jours),
			})
		}
	}
	return absences
}

func periodeAbsence(a *pb.AbsenceSaisie) string {
	return FormatDateFr(a.GetDateDebut()) + "-" + FormatDateFr(a.GetDateFin())
}

// ─────────────────────────────────────────────
//  Avantages en nature
// ─────────────────────────────────────────────

func evaluerAvantagesNature(saisis *pb.AvantagesNatureSaisis, salaireImposable float64) *pb.ResultatAvantagesNature {
	if saisis == nil {
		return nil
	}
	var vehicule *pb.ResultatVehicule
	if v := saisis.GetVehicule(); v != nil && v.GetTypeMiseADisposition() != "" {
		vehicule = CalculerAvantageVehicule(v)
	}
	return CalculerAvantagesNature(&pb.AvantagesNatureRequest{
		SalaireEtPrimesImposables: salaireImposable,
		Parametres:                saisis.GetParametres(),
		Vehicule:                  vehicule,
	})
}

// assietteCnps remplace la part fiscale des avantages par leur valeur réelle ;
// nil lorsque aucune valeur réelle n'est saisie (assiette = brut).
func assietteCnps(brut float64, av *pb.ResultatAvantagesNature) *float64 {
	if av == nil || av.BaseCnpsIndicative == nil {
		return nil
	}
	return ptr(brut - av.AvantageImposable + av.ValeurReelleAvantages)
}

// ─────────────────────────────────────────────
//  Salaire brut
// ─────────────────────────────────────────────

func calculerBrut(r *pb.CalculerBulletinRequest, absences []*pb.AbsenceSaisie, primes []*pb.Prime, override *float64, av *pb.ResultatAvantagesNature) ([]*pb.Ligne, float64) {
	c := r.GetContrat()
	unite := c.GetUniteTemps()
	if unite == "" {
		unite = "Heures"
	}

	var baseStandard, montant float64
	if unite == "Jours" {
		baseStandard = 30.0
		montant = c.GetSalaireMensuel()
	} else {
		baseStandard = 173.33
		if h := c.GetHoraireTravail(); h != 0 {
			baseStandard = h
		}
		if c.GetTypeSalaire() == "Mensuel" {
			montant = c.GetSalaireMensuel()
		} else {
			montant = c.GetSalaireHoraire()
		}
	}
	if override != nil {
		montant = *override
	}

	brutRef, baseBrut, surBrut := ResoudreBrutEtSursalaire(unite, c.GetTypeSalaire(), baseStandard, montant, c.GetSursalaire())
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

	hpj := heuresParJour(c)
	for _, a := range absences {
		var quantite, taux float64
		if unite == "Jours" {
			switch {
			case a.GetNbrJours() > 0:
				quantite = a.GetNbrJours()
			case a.GetNbrHeures() > 0:
				quantite = a.GetNbrHeures() / hpj
			}
			taux = brutRef / 30.0
		} else {
			switch {
			case a.GetNbrHeures() > 0:
				quantite = a.GetNbrHeures()
			case a.GetNbrJours() > 0:
				quantite = float64(a.GetNbrJours() * hpj)
			}
			taux = tauxBase
		}
		deduction := float64(quantite * taux)
		periode := periodeAbsence(a)

		if estCongeRemunere(a.GetCode()) {
			libelle := "Heures congés pris " + periode
			if unite == "Jours" {
				libelle = "Jours congés pris " + periode
			}
			pris := nouvelleLigne("CONGES_PRIS", libelle)
			pris.SalaireBase, pris.BaseS, pris.TauxS, pris.MontantPr = ptr(Arrondi2(deduction)), ptr(quantite), ptr(Arrondi2(taux)), ptr(Arrondi2(deduction))
			lignes = append(lignes, pris)

			abs := nouvelleLigne("ABS_"+a.GetCode(), "Absences congés pris "+periode)
			abs.SalaireBase, abs.BaseS, abs.TauxS, abs.MontantPr = ptr(-Arrondi2(deduction)), ptr(quantite), ptr(Arrondi2(taux)), ptr(-Arrondi2(deduction))
			lignes = append(lignes, abs)
		} else {
			abs := nouvelleLigne("ABS_"+a.GetCode(), "Absence non rémunérée "+periode)
			abs.SalaireBase, abs.BaseS, abs.TauxS, abs.MontantPr = ptr(-Arrondi2(deduction)), ptr(quantite), ptr(Arrondi2(taux)), ptr(-Arrondi2(deduction))
			lignes = append(lignes, abs)
		}
	}

	for _, hs := range r.GetHeuresSup() {
		maj := MajorationHeureSup(hs.GetCode())
		tauxHs := float64(tauxBase * maj)
		gain := float64(hs.GetNombre() * tauxHs)
		l := nouvelleLigne(hs.GetCode(), fmt.Sprintf("Heures supplémentaires majorées à %d%%", ArrondiEntier(float64((maj-1)*100))))
		l.SalaireBase, l.BaseS, l.TauxS, l.MontantPr = ptr(Arrondi2(gain)), ptr(hs.GetNombre()), ptr(Arrondi2(tauxHs)), ptr(Arrondi2(gain))
		lignes = append(lignes, l)
	}

	for _, p := range primes {
		lignes = append(lignes, lignePrime(p, p.GetCode()))
	}

	for _, o := range r.GetOptions() {
		if strings.HasPrefix(o.GetCode(), "AVANTAGE_") || o.GetCode() == "AUTRE_GAIN" {
			v := o.GetValeurNumerique()
			l := nouvelleLigne(o.GetCode(), libelleOu(o.GetLibelle(), "Option "+o.GetCode()))
			l.SalaireBase, l.MontantPr = ptr(Arrondi2(v)), ptr(Arrondi2(v))
			lignes = append(lignes, l)
		}
	}

	if av != nil {
		for _, comp := range av.GetComposantes() {
			if comp.GetMontant() == 0 {
				continue
			}
			l := nouvelleLigne(comp.GetCode(), comp.GetLibelle())
			l.SalaireBase, l.MontantPr = ptr(Arrondi2(comp.GetMontant())), ptr(Arrondi2(comp.GetMontant()))
			lignes = append(lignes, l)
		}
	}

	brut := 0.0
	for _, l := range lignes {
		brut += valeur(l.MontantPr)
	}
	return lignes, brut
}

func libelleOu(libelle, defaut string) string {
	if libelle == "" {
		return defaut
	}
	return libelle
}

func lignePrime(p *pb.Prime, code string) *pb.Ligne {
	l := nouvelleLigne(code, libelleOu(p.GetLibelle(), "Prime "+p.GetCode()))
	if p.Base != nil && p.Taux != nil {
		l.SalaireBase = ptr(Arrondi2(*p.Base))
		l.BaseS = ptr(Arrondi2(*p.Base))
		l.TauxS = ptr(Arrondi(*p.Taux, 4))
	} else {
		l.SalaireBase = ptr(Arrondi2(p.GetMontant()))
		l.BaseS, l.TauxS = nil, nil
	}
	l.MontantPr = ptr(Arrondi2(p.GetMontant()))
	return l
}

// ─────────────────────────────────────────────
//  Cotisations et ITS
// ─────────────────────────────────────────────

// calculerCotisations renvoie les lignes, les totaux salarial et patronal, et la
// base de l'ITS. Les primes à régime particulier font diverger les bases du
// brut (voir ajusterBases) ; les taxes patronales suivent la base de l'ITS.
func calculerCotisations(r *pb.CalculerBulletinRequest, brut float64, av *pb.ResultatAvantagesNature, primes []*pb.Prime) ([]*pb.Ligne, float64, float64, float64) {
	k := constantes(r.GetConstantes())
	cs, cp := 0.0, 0.0

	pfPlafond := k.val("CNPS_PF_PLAFOND", 75000.0)
	pfTauxP := k.val("CNPS_PF_TAUX_P", 5.0)
	retPlafond := k.val("CNPS_RETRAITE_PLAFOND", 3375000.0)
	retTauxS := k.val("CNPS_RETRAITE_TAUX_S", 6.3)
	retTauxP := k.val("CNPS_RETRAITE_TAUX_P", 7.7)
	atPlafond := k.val("CNPS_AT_PLAFOND", 75000.0)
	tauxAt := 2.0
	if r.TauxAt != nil && *r.TauxAt > 0 {
		tauxAt = *r.TauxAt
	}
	matPlafond := k.val("CNPS_MATERNITE_PLAFOND", 75000.0)
	matTauxP := k.val("CNPS_MATERNITE_TAUX_P", 0.75)
	cmuS := k.val("CMU_MONTANT_S", 500.0)
	cmuP := k.val("CMU_MONTANT_P", 500.0)
	ricfParPart := math.Abs(k.val("RICF_MONTANT", -11000.0))
	sal := r.GetSalarie()
	cnTauxP := k.val("CN_TAUX_P_LOC", 1.5)
	if sal.GetExpatrie() {
		cnTauxP = k.val("CN_TAUX_P_EXP", 8.0)
	}
	taTauxP := k.val("TA_TAUX_P", 0.4)
	tfcTauxP := k.val("TFC_TAUX_P", 0.6)

	ajustIts, ajustCnps := ajusterBases(brut, avantagesDansLeBrut(av, r.GetOptions()), primes, k)
	assietteSociale := brut
	if assiette := assietteCnps(brut, av); assiette != nil {
		assietteSociale = *assiette
	}
	assietteSociale = math.Max(0, assietteSociale+ajustCnps)
	plafonne := func(plafond float64) float64 {
		if assietteSociale > 0 {
			return math.Min(assietteSociale, plafond)
		}
		return 0
	}

	baseRetraite := plafonne(retPlafond)
	retS := float64(baseRetraite * (retTauxS / 100.0))
	retP := float64(baseRetraite * (retTauxP / 100.0))
	cs += retS
	cp += retP

	// Réforme 2024 : l'ITS est assis sur le brut imposable.
	netImposable := math.Max(0, brut+ajustIts)
	ibs, parts, ricf := CalculerIts(netImposable, sal.GetSituationMatrimoniale(), int(sal.GetEnfantsCharge()), ricfParPart)

	var lignes []*pb.Ligne
	l := nouvelleLigne("IBS", "Impôt brut sur salaire")
	l.BaseS, l.TauxS, l.MontantCs = ptr(Arrondi2(netImposable)), ptr(0), ptr(Arrondi2(ibs))
	lignes = append(lignes, l)
	cs += ibs

	lignes = append(lignes, ligneRicf(netImposable, parts, ricf))
	cs += -ricf

	l = nouvelleLigne("CNPS_RETRAITE", "CNPS - Retraite")
	l.BaseS, l.BaseP, l.TauxS, l.TauxP = ptr(Arrondi2(baseRetraite)), ptr(Arrondi2(baseRetraite)), ptr(retTauxS), ptr(retTauxP)
	l.MontantCs, l.MontantCp = ptr(Arrondi2(retS)), ptr(Arrondi2(retP))
	lignes = append(lignes, l)

	l = nouvelleLigne("CMU_S", "Cotisation CMU part salariale")
	l.BaseS, l.TauxS, l.MontantCs = ptr(Arrondi2(cmuS)), ptr(100.0), ptr(Arrondi2(cmuS))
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
	l.BaseP, l.TauxP, l.MontantCp = ptr(Arrondi2(cmuP)), ptr(100.0), ptr(Arrondi2(cmuP))
	lignes = append(lignes, l)
	cp += cmuP

	return lignes, cs, cp, netImposable
}

func ligneRicf(netImposable, parts, ricf float64) *pb.Ligne {
	pluriel := ""
	if parts > 1 {
		pluriel = "s"
	}
	l := nouvelleLigne("RICF", fmt.Sprintf("Réduction d'impôt charge familiale (%s part%s)", FormatParts(parts), pluriel))
	l.BaseS, l.TauxS, l.MontantCs = ptr(Arrondi2(netImposable)), ptr(0), ptr(Arrondi2(-ricf))
	return l
}

// ─────────────────────────────────────────────
//  Bulletin complet
// ─────────────────────────────────────────────

type optionsNet struct{ gains, retenues float64 }

// ventilerOptions : options qui entrent dans la résolution net → brut. Les
// sommes récupérées sur le salarié (AUTRE_RETENUE, comme les acomptes et les
// prêts) en sont exclues : elles se déduisent ensuite du net négocié.
func ventilerOptions(options []*pb.OptionPaie) optionsNet {
	var o optionsNet
	for _, opt := range options {
		v := opt.GetValeurNumerique()
		switch {
		case strings.HasPrefix(opt.GetCode(), "AVANTAGE_"):
			o.retenues += v
		case opt.GetCode() == "FRAIS_PROFESSIONNELS":
			o.gains += v
		}
	}
	return o
}

// netPourBrut : net à payer obtenu pour un montant contractuel donné (sert à
// la résolution net → brut, sans solde de tout compte).
//
// Les acomptes, prêts et autres retenues sont exclus : ils se déduisent du net
// négocié. Les compter ferait monter le brut pour les compenser, aux frais de
// l'employeur. Les avantages en nature, eux, sont retirés comme sur le
// bulletin final : compris dans le brut, ils sont déjà fournis en nature.
//
// `transport` est celui d'un mois complet : le salaire ne doit pas monter pour
// compenser le transport des jours non travaillés.
func netPourBrut(r *pb.CalculerBulletinRequest, absences []*pb.AbsenceSaisie, primes []*pb.Prime, transport, montant float64) float64 {
	c := r.GetContrat()
	av := evaluerAvantagesNature(r.AvantagesNature, c.GetSalaireMensuel())
	_, brut := calculerBrut(r, absences, primes, &montant, av)
	_, cs, _, _ := calculerCotisations(r, brut, av, primes)
	opt := ventilerOptions(r.GetOptions())
	return brut - cs + transport + c.GetDotationTelephonique() + opt.gains - opt.retenues - av.GetAvantageImposable()
}

// CalculerBulletin produit les lignes et totaux d'un bulletin mensuel.
func CalculerBulletin(r *pb.CalculerBulletinRequest) (*pb.CalculerBulletinResponse, error) {
	if r.GetMois() < 1 || r.GetMois() > 12 {
		return nil, fmt.Errorf("mois invalide : %d", r.GetMois())
	}
	if r.GetContrat() == nil {
		return nil, fmt.Errorf("contrat manquant")
	}
	c := r.GetContrat()
	absences := fusionnerAbsences(r)
	// Les acomptes validés et ceux des variables du mois s'ajoutent à la part
	// saisie à la main.
	primes, acomptesVariables := separerAcomptes(r.GetPrimes())
	primes, primesTransport := separerTransport(primes)
	acompte := Arrondi2(r.GetAcompteSaisi() + acomptesVariables + r.GetAcomptesValides())
	jours := joursTravailles(absences, int(r.GetAnnee()), int(r.GetMois()), heuresParJour(c))
	lignesTransp, transport := lignesTransport(c.GetIndemniteTransport(), primesTransport, jours)
	_, transportMoisComplet := lignesTransport(c.GetIndemniteTransport(), primesTransport, joursOuvrablesMois)
	telephone := c.GetDotationTelephonique()

	// Solde de tout compte du mois de sortie.
	var stcCongesBrut, stcGainsNet float64
	var lignesStc []*pb.Ligne
	if stc := r.SoldeToutCompte; stc != nil && stc.GetDateSortie() != "" {
		sortie, ok := ParseDate(stc.GetDateSortie())
		if !ok {
			slog.Error("Date de sortie illisible pour le solde de tout compte.", "date_sortie", stc.GetDateSortie())
		} else if sortie.Year() == int(r.GetAnnee()) && int(sortie.Month()) == int(r.GetMois()) {
			if stc.GetIndemniteCongesPayes() > 0 {
				stcCongesBrut = stc.GetIndemniteCongesPayes()
			}
			for _, ind := range []struct {
				montant       float64
				code, libelle string
			}{
				{stc.GetIndemniteLicenciement(), "INDEMNITE_LICENCIEMENT", "Indemnité de licenciement / rupture"},
				{stc.GetIndemnitePreavis(), "INDEMNITE_PREAVIS", "Indemnité compensatrice de préavis"},
				{stc.GetIndemniteAutre(), "INDEMNITE_AUTRE", "Autre indemnité de rupture / départ"},
			} {
				if ind.montant > 0 {
					stcGainsNet += ind.montant
					l := nouvelleLigne(ind.code, ind.libelle)
					l.MontantPr = ptr(Arrondi2(ind.montant))
					lignesStc = append(lignesStc, l)
				}
			}
		}
	}

	// Résolution net → brut par dichotomie.
	var override *float64
	cible := c.GetSalaireHoraire()
	if c.GetTypeSalaire() == "Mensuel" {
		cible = c.GetSalaireMensuel()
	}
	if cible > 0 && c.GetModeCalcul() == "net" {
		bas, haut := 0.0, float64(cible*5.0)
		if haut < 1_000_000.0 {
			haut = 5_000_000.0
		}
		trouve := false
		for range 50 {
			milieu := (bas + haut) / 2.0
			net := netPourBrut(r, absences, primes, transportMoisComplet, milieu)
			if stcCongesBrut > 0 {
				net += float64(stcCongesBrut * 0.8) // part nette approximative de l'ICP
			}
			if math.Abs(net-cible) < 0.1 {
				override, trouve = ptr(milieu), true
				break
			}
			if net < cible {
				bas = milieu
			} else {
				haut = milieu
			}
		}
		if !trouve {
			override = ptr((bas + haut) / 2.0)
		}
	}

	av := evaluerAvantagesNature(r.AvantagesNature, c.GetSalaireMensuel())
	lignesBrut, brut := calculerBrut(r, absences, primes, override, av)

	if stcCongesBrut > 0 {
		l := nouvelleLigne("INDEMNITE_CONGES_PAYES", "Indemnité compensatrice de congés payés")
		l.MontantPr = ptr(Arrondi2(stcCongesBrut))
		lignesBrut = append(lignesBrut, l)
		brut += stcCongesBrut
	}

	lignesCot, cs, cp, netImposable := calculerCotisations(r, brut, av, primes)

	var sup []*pb.Ligne
	if acompte > 0 {
		l := nouvelleLigne("ACOMPTE", "Retenues divers services ex : acomptes")
		l.MontantCs = ptr(Arrondi2(acompte))
		sup = append(sup, l)
	}

	var optGains, optRetenues float64
	for _, o := range r.GetOptions() {
		v := o.GetValeurNumerique()
		switch {
		case strings.HasPrefix(o.GetCode(), "AVANTAGE_"):
			optRetenues += v
			l := nouvelleLigne("RET_"+o.GetCode(), "Retenue "+libelleOu(o.GetLibelle(), o.GetCode()))
			l.MontantCs = ptr(Arrondi2(v))
			sup = append(sup, l)
		case o.GetCode() == "FRAIS_PROFESSIONNELS":
			optGains += v
			l := nouvelleLigne(o.GetCode(), libelleOu(o.GetLibelle(), "Remboursement de frais"))
			l.MontantPr = ptr(Arrondi2(v))
			sup = append(sup, l)
		case o.GetCode() == "AUTRE_RETENUE":
			optRetenues += v
			l := nouvelleLigne(o.GetCode(), libelleOu(o.GetLibelle(), "Autre retenue"))
			l.MontantCs = ptr(Arrondi2(v))
			sup = append(sup, l)
		}
	}

	// Retenues sur prêts débloqués au plus tard ce mois.
	prets := 0.0
	periode := int(r.GetAnnee())*12 + int(r.GetMois())
	for _, p := range r.GetPrets() {
		if p.GetResteARembourser() <= 0 {
			continue
		}
		deblocage, ok := ParseDate(p.GetDateDeblocage())
		if !ok || deblocage.Year()*12+int(deblocage.Month()) > periode {
			continue
		}
		mensualite := math.Min(p.GetMontantMensualite(), p.GetResteARembourser())
		if mensualite > 0 {
			prets += mensualite
			l := nouvelleLigne(fmt.Sprintf("RET_PRET_%d", p.GetId()),
				fmt.Sprintf("Retenue sur prêt (Reste: %s F CFA)", FormatMilliers(p.GetResteARembourser()-mensualite)))
			l.MontantCs = ptr(Arrondi2(mensualite))
			id := p.GetId()
			l.PretId = &id
			sup = append(sup, l)
		}
	}

	// Avantages en nature : déjà fournis, retirés du net à payer.
	avImposables := 0.0
	if av != nil {
		avImposables = av.GetAvantageImposable()
	}
	if avImposables > 0 {
		l := nouvelleLigne("RETENUE_AVANTAGES_NATURE", "Retenue avantages en nature (fournis en nature)")
		l.BaseS, l.MontantCs = ptr(Arrondi2(avImposables)), ptr(Arrondi2(avImposables))
		sup = append(sup, l)
	}
	sup = append(sup, lignesStc...)

	// Transport et téléphone : hors bases, tout au bas du bulletin.
	sup = append(sup, lignesTransp...)
	if telephone > 0 {
		l := nouvelleLigne("TELEPHONE", "Dotation téléphonique")
		l.MontantPr = ptr(Arrondi2(telephone))
		sup = append(sup, l)
	}

	net := brut - cs - acompte - prets + transport + telephone + optGains - optRetenues + stcGainsNet - avImposables

	lignes := append(append(lignesBrut, lignesCot...), sup...)
	rendreCodesUniques(lignes)
	return &pb.CalculerBulletinResponse{
		Lignes:                lignes,
		SalaireBrut:           Arrondi2(brut),
		CotisationsSalariales: Arrondi2(cs),
		CotisationsPatronales: Arrondi2(cp),
		NetAPayer:             Arrondi2(net),
		NetImposable:          Arrondi2(netImposable),
	}, nil
}
