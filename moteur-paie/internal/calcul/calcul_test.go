package calcul

import (
	"testing"

	pb "payohada/moteur-paie/gen/paie/v1"
)

func TestArrondiCommePython(t *testing.T) {
	cas := []struct {
		x    float64
		n    int
		want float64
	}{
		{2.675, 2, 2.67}, // 2.675 vaut 2.67499999… en binaire
		{0.125, 2, 0.12}, // égalité exacte : vers le pair
		{0.375, 2, 0.38},
		{-1.005, 2, -1.0},
		{1234.5, 0, 1234},
		{1235.5, 0, 1236},
	}
	for _, c := range cas {
		if got := Arrondi(c.x, c.n); got != c.want {
			t.Errorf("Arrondi(%v, %d) = %v, attendu %v", c.x, c.n, got, c.want)
		}
	}
}

func TestFormatsCommePython(t *testing.T) {
	cas := map[string]string{
		FormatMilliers(1234567.5):              "1,234,568",
		FormatMilliers(-950):                   "-950",
		FormatMilliersEspace(30000):            "30 000",
		FormatG(2.5):                           "2.5",
		FormatG(3):                             "3",
		FormatG(1234567):                       "1.23457e+06",
		FormatParts(3):                         "3",
		FormatParts(2.5):                       "2.5",
		FormatDateFr("2026-03-07"):             "07/03/2026",
		FormatDateFr(""):                       "",
		codeTypeAbsence("Congés payés"):        "CONGES_PAYES",
		codeTypeAbsence("Maternité/Paternité"): "MATERNITE/PATERNITE",
	}
	for got, want := range cas {
		if got != want {
			t.Errorf("obtenu %q, attendu %q", got, want)
		}
	}
}

func TestIts(t *testing.T) {
	// 300 000 : 16 % de 75 000 à 240 000, puis 21 % au-delà.
	if got := BaremeIts(300_000); got != 39_000 {
		t.Fatalf("IBS = %v, attendu 39 000", got)
	}
	ibs, parts, ricf := CalculerIts(300_000, "Marié", 2, RicfParPartDefaut)
	if ibs != 39_000 || parts != 3 || ricf != 22_000 {
		t.Fatalf("ITS = (%v, %v, %v), attendu (39000, 3, 22000)", ibs, parts, ricf)
	}
	// La RICF ne dépasse jamais l'impôt brut.
	if _, _, r := CalculerIts(80_000, "Marié", 6, RicfParPartDefaut); r != BaremeIts(80_000) {
		t.Fatalf("RICF non plafonnée à l'IBS : %v", r)
	}
	if p := PartsFamiliales("Célibataire", 9); p != PartsItsMax {
		t.Fatalf("parts non plafonnées : %v", p)
	}
}

func TestMajorationHeureSup(t *testing.T) {
	for code, want := range map[string]float64{"HS15": 1.15, "HS_50": 1.5, "HS-100": 2, "HS30": 1, "": 1, "X": 1} {
		if got := MajorationHeureSup(code); got != want {
			t.Errorf("%q : %v, attendu %v", code, got, want)
		}
	}
}

func bulletinSimple() *pb.CalculerBulletinRequest {
	return &pb.CalculerBulletinRequest{
		Mois: 3, Annee: 2026,
		Contrat: &pb.ContratPaie{UniteTemps: "Heures", TypeSalaire: "Mensuel", SalaireMensuel: 300_000},
		Salarie: &pb.SalariePaie{SituationMatrimoniale: "Marié", EnfantsCharge: 2},
	}
}

func TestBulletinSimple(t *testing.T) {
	res, err := CalculerBulletin(bulletinSimple())
	if err != nil {
		t.Fatal(err)
	}
	// Retraite 6,3 % = 18 900 ; IBS 39 000 ; RICF −22 000 ; CMU 500.
	if res.SalaireBrut != 300_000 || res.CotisationsSalariales != 36_400 || res.NetAPayer != 263_600 {
		t.Fatalf("brut %v, cotisations %v, net %v", res.SalaireBrut, res.CotisationsSalariales, res.NetAPayer)
	}
	if res.NetImposable != 300_000 {
		t.Fatalf("base ITS %v", res.NetImposable)
	}
}

func TestBulletinResolutionNet(t *testing.T) {
	r := bulletinSimple()
	r.Contrat.ModeCalcul = "net"
	r.Contrat.SalaireMensuel = 263_600
	res, err := CalculerBulletin(r)
	if err != nil {
		t.Fatal(err)
	}
	if d := res.NetAPayer - 263_600; d < -0.1 || d > 0.1 {
		t.Fatalf("net %v, attendu 263 600 à 0,1 près", res.NetAPayer)
	}
}

func TestCodesUniques(t *testing.T) {
	r := bulletinSimple()
	r.Absences = []*pb.AbsenceSaisie{
		{Code: "MALADIE", DateDebut: "2026-03-02", DateFin: "2026-03-02", NbrJours: 1},
		{Code: "MALADIE", DateDebut: "2026-03-09", DateFin: "2026-03-09", NbrJours: 1},
	}
	res, _ := CalculerBulletin(r)
	vus := map[string]bool{}
	for _, l := range res.Lignes {
		if vus[l.Code] {
			t.Fatalf("code en double : %s", l.Code)
		}
		vus[l.Code] = true
	}
	if !vus["ABS_MALADIE_2"] {
		t.Fatal("le doublon n'a pas été suffixé")
	}
}

func TestAbsencesRhDoublonnees(t *testing.T) {
	r := bulletinSimple()
	r.AbsencesRh = []*pb.AbsenceRh{
		{TypeAbsence: "Maladie", DateDebut: "2026-02-20", DateFin: "2026-03-03"},
		{TypeAbsence: "Maladie", DateDebut: "2026-02-25", DateFin: "2026-03-03"},
	}
	if n := len(fusionnerAbsences(r)); n != 1 {
		t.Fatalf("%d absences retenues, attendu 1 (même chevauchement)", n)
	}
}

func TestIndemniteRupture(t *testing.T) {
	salaires := make([]*pb.ValeurOptionnelle, 12)
	for i := range salaires {
		v := 300_000.0
		salaires[i] = &pb.ValeurOptionnelle{Valeur: &v}
	}
	res := CalculerIndemniteRupture(&pb.IndemniteRuptureRequest{Salaires_12Mois: salaires, AncienneteMois: 132})
	// 5 ans à 30 %, 5 ans à 35 %, 1 an à 40 % : 300 000 × (1,5 + 1,75 + 0,4).
	if !res.Eligible || res.Montant != 1_095_000 {
		t.Fatalf("montant %v (éligible %v)", res.Montant, res.Eligible)
	}
	if r := CalculerIndemniteRupture(&pb.IndemniteRuptureRequest{Salaires_12Mois: salaires, AncienneteMois: 11}); r.Eligible {
		t.Fatal("moins d'un an : ne doit pas être éligible")
	}
}

func TestSimulationCibleInvalide(t *testing.T) {
	_, err := SimulerBulletin(&pb.SimulerBulletinRequest{ModeCalcul: "net", TypeSalaire: "Mensuel"})
	if _, ok := err.(ErreurSaisie); !ok {
		t.Fatalf("erreur de saisie attendue, obtenu %v", err)
	}
}

// Mode net : l'avantage en nature, compris dans le brut puis retiré du net, ne
// doit pas faire manquer la cible.
func TestResolutionNetAvecAvantageEnNature(t *testing.T) {
	r := bulletinSimple()
	r.Contrat.ModeCalcul = "net"
	r.Contrat.SalaireMensuel = 263_600
	r.AvantagesNature = &pb.AvantagesNatureSaisis{Parametres: &pb.ParametresAvantages{LogementFourni: true, NombrePieces: 3}}
	res, err := CalculerBulletin(r)
	if err != nil {
		t.Fatal(err)
	}
	retenue := 0.0
	for _, l := range res.Lignes {
		if l.Code == "RETENUE_AVANTAGES_NATURE" {
			retenue = l.GetMontantCs()
		}
	}
	if retenue <= 0 {
		t.Fatal("aucun avantage en nature retenu : le test ne vérifie rien")
	}
	if d := res.NetAPayer - 263_600; d < -0.11 || d > 0.11 {
		t.Fatalf("net %v, attendu 263 600 (avantage %v)", res.NetAPayer, retenue)
	}
}

// Mode net : acomptes et autres retenues se déduisent du net négocié sans
// relever le brut (l'employeur ne les paie pas une seconde fois).
func TestResolutionNetRetenuesSurSalarie(t *testing.T) {
	const cible, retenue = 263_600.0, 50_000.0
	base := func() *pb.CalculerBulletinRequest {
		r := bulletinSimple()
		r.Contrat.ModeCalcul = "net"
		r.Contrat.SalaireMensuel = cible
		return r
	}
	temoin, err := CalculerBulletin(base())
	if err != nil {
		t.Fatal(err)
	}
	cas := map[string]struct {
		prepare  func(*pb.CalculerBulletinRequest)
		retenues float64
	}{
		"acompte saisi":  {func(r *pb.CalculerBulletinRequest) { r.AcompteSaisi = retenue }, retenue},
		"acompte validé": {func(r *pb.CalculerBulletinRequest) { r.AcomptesValides = retenue }, retenue},
		"autre retenue": {func(r *pb.CalculerBulletinRequest) {
			r.Options = []*pb.OptionPaie{{Code: "AUTRE_RETENUE", ValeurNumerique: retenue}}
		}, retenue},
		"acompte + retenue": {func(r *pb.CalculerBulletinRequest) {
			r.AcompteSaisi = retenue
			r.Options = []*pb.OptionPaie{{Code: "AUTRE_RETENUE", ValeurNumerique: retenue}}
		}, 2 * retenue},
	}
	for nom, c := range cas {
		r := base()
		c.prepare(r)
		res, err := CalculerBulletin(r)
		if err != nil {
			t.Fatal(err)
		}
		if res.SalaireBrut != temoin.SalaireBrut {
			t.Errorf("%s : brut %v, attendu %v", nom, res.SalaireBrut, temoin.SalaireBrut)
		}
		if d := res.NetAPayer - (cible - c.retenues); d < -0.11 || d > 0.11 {
			t.Errorf("%s : net %v, attendu %v", nom, res.NetAPayer, cible-c.retenues)
		}
	}
}

func TestSimulationNetAvecAcompte(t *testing.T) {
	simuler := func(acompte float64) *pb.SimulerBulletinResponse {
		res, err := SimulerBulletin(&pb.SimulerBulletinRequest{
			ModeCalcul: "net", TypeSalaire: "Mensuel", SalaireMensuel: 263_600, Acompte: acompte,
			SituationMatrimoniale: "Marié", EnfantsCharge: 2,
		})
		if err != nil {
			t.Fatal(err)
		}
		return res
	}
	sans, avec := simuler(0), simuler(50_000)
	if avec.SalaireBrut != sans.SalaireBrut {
		t.Fatalf("brut %v avec acompte, %v sans", avec.SalaireBrut, sans.SalaireBrut)
	}
	if d := avec.NetAPayer - 213_600; d < -0.11 || d > 0.11 {
		t.Fatalf("net %v, attendu 213 600", avec.NetAPayer)
	}
}
