package calcul

import (
	"fmt"
	"math"

	pb "payohada/moteur-paie/gen/paie/v1"
)

// Avantages en nature — barème fiscal ivoirien (note de service DGI du
// 08/07/2024, n° 0053/0001). L'assiette CNPS retient la valeur réelle, saisie
// séparément de la règle fiscale.

// baremeLogement : nb pièces (7 = 7 et plus) → logement, mobilier, électricité, eau.
var baremeLogement = map[int][4]float64{
	1: {60_000, 10_000, 10_000, 10_000},
	2: {80_000, 20_000, 20_000, 15_000},
	3: {160_000, 40_000, 30_000, 20_000},
	4: {300_000, 60_000, 40_000, 30_000},
	5: {480_000, 80_000, 50_000, 40_000},
	6: {600_000, 100_000, 60_000, 50_000},
	7: {800_000, 150_000, 70_000, 60_000},
}

const (
	PiecesMaximumBareme                  = 7
	MontantClimatiseur                   = 20_000.0
	MontantPiscine                       = 30_000.0
	MontantGardien                       = 50_000.0
	MontantEmployeMaison                 = 60_000.0
	MontantCuisinier                     = 90_000.0
	PlafondExonerationRepas              = 30_000.0
	PlafondExonerationTransportCollectif = 30_000.0

	VehiculeFonctionService              = "fonction_service"
	VehiculeTransportCollectifCoutsReels = "transport_collectif_couts_reels"
	VehiculeTransportCollectifForfait    = "transport_collectif_forfait"
	VehiculeAutreTaxable                 = "autre_taxable"
)

var libellesVehicule = map[string]string{
	VehiculeFonctionService:              "Véhicule de fonction / service",
	VehiculeTransportCollectifCoutsReels: "Transport collectif — coûts réels",
	VehiculeTransportCollectifForfait:    "Transport collectif — forfait par salarié",
	VehiculeAutreTaxable:                 "Autre véhicule taxable",
}

// BaremeLogement retourne (logement, mobilier, électricité, eau), borné à 1..7 pièces.
func BaremeLogement(nbPieces int) [4]float64 {
	p := nbPieces
	if p == 0 {
		p = 1
	}
	p = max(1, min(p, PiecesMaximumBareme))
	return baremeLogement[p]
}

// CalculerAvantageVehicule évalue l'avantage véhicule et son traitement fiscal.
func CalculerAvantageVehicule(r *pb.AvantageVehiculeRequest) *pb.ResultatVehicule {
	coutTotal := 0.0
	for _, c := range []float64{r.GetCoutCarburant(), r.GetCoutEntretien(), r.GetCoutAssurance(), r.GetCoutVignette(), r.GetCoutAutres()} {
		coutTotal += c
	}
	beneficiaires := r.GetNombreBeneficiaires()
	if beneficiaires == 0 {
		beneficiaires = 1
	}
	beneficiaires = max(1, beneficiaires)
	participation := math.Max(0, r.GetParticipationSalarie())

	var brut, exoneration float64
	var traitement string
	typ := r.GetTypeMiseADisposition()
	switch typ {
	case VehiculeFonctionService:
		traitement = "Non imposable fiscalement"
	case VehiculeTransportCollectifCoutsReels:
		brut = coutTotal / float64(beneficiaires)
		exoneration = PlafondExonerationTransportCollectif
		traitement = "Transport collectif : exonération plafonnée"
	case VehiculeTransportCollectifForfait:
		brut = math.Max(0, r.GetForfaitMensuelParSalarie())
		exoneration = PlafondExonerationTransportCollectif
		traitement = "Transport collectif : exonération plafonnée"
	default:
		brut = math.Max(0, r.GetValeurReelleMensuelle())
		traitement = "Évaluation à la valeur réelle"
	}

	imposable := 0.0
	if typ != VehiculeFonctionService {
		imposable = math.Max(0, brut-exoneration-participation)
	}
	libelle, ok := libellesVehicule[typ]
	if !ok {
		libelle = typ
	}
	return &pb.ResultatVehicule{
		TypeMiseADisposition:          typ,
		LibelleType:                   libelle,
		CoutTotalMensuel:              Arrondi2(coutTotal),
		NombreBeneficiaires:           beneficiaires,
		ValeurBruteParSalarie:         Arrondi2(brut),
		ExonerationTransportCollectif: Arrondi2(exoneration),
		ParticipationSalarie:          Arrondi2(participation),
		AvantageImposable:             Arrondi2(imposable),
		TraitementFiscal:              traitement,
		ValeurReelleCnps:              Arrondi2(math.Max(0, r.GetValeurReelleCnps())),
	}
}

// CalculerAvantagesNature assemble les composantes d'avantages d'un mois.
func CalculerAvantagesNature(r *pb.AvantagesNatureRequest) *pb.ResultatAvantagesNature {
	p := r.GetParametres()
	if p == nil {
		p = &pb.ParametresAvantages{}
	}
	res := &pb.ResultatAvantagesNature{}
	ajouter := func(code, libelle, base string, montant float64) {
		res.Composantes = append(res.Composantes, &pb.ComposanteAvantage{
			Code: code, Libelle: libelle, BaseCalcul: base, Montant: montant,
		})
	}

	nbPieces := int(p.GetNombrePieces())
	bareme := BaremeLogement(nbPieces)
	if p.GetLogementFourni() {
		piecesAffichees := nbPieces
		if piecesAffichees == 0 {
			piecesAffichees = 1
		}
		ajouter("AN_LOGEMENT", "Avantage logement", fmt.Sprintf("Barème %d pièce(s)", max(1, piecesAffichees)), bareme[0])
	}
	if p.GetMobilierFourni() {
		ajouter("AN_MOBILIER", "Avantage mobilier", "Barème logement", bareme[1])
	}
	if p.GetElectricitePriseEnCharge() {
		ajouter("AN_ELECTRICITE", "Avantage électricité", "Barème logement", bareme[2])
	}
	if p.GetEauPriseEnCharge() {
		ajouter("AN_EAU", "Avantage eau", "Barème logement", bareme[3])
	}

	if nbClim := math.Max(0, p.GetNombreClimatiseurs()); nbClim > 0 {
		ajouter("AN_CLIMATISATION", "Avantage climatisation",
			fmt.Sprintf("%s × %s F", FormatG(nbClim), FormatMilliersEspace(MontantClimatiseur)),
			float64(nbClim*MontantClimatiseur))
	}
	if p.GetPiscine() {
		ajouter("AN_PISCINE", "Avantage piscine", "Forfait mensuel", MontantPiscine)
	}

	domesticite := []struct {
		nombre, montant float64
		code, libelle   string
	}{
		{p.GetNombreGardiens(), MontantGardien, "AN_GARDIEN", "gardien / jardinier"},
		{p.GetNombreEmployesMaison(), MontantEmployeMaison, "AN_EMPLOYE_MAISON", "employé de maison"},
		{p.GetNombreCuisiniers(), MontantCuisinier, "AN_CUISINIER", "cuisinier"},
	}
	for _, d := range domesticite {
		if q := math.Max(0, d.nombre); q > 0 {
			ajouter(d.code, "Avantage "+d.libelle, FormatG(q)+" personne(s)", float64(q*d.montant))
		}
	}

	if coutRepas := math.Max(0, p.GetCoutMensuelRepas()); coutRepas > 0 {
		montant, base := coutRepas, "Coût réel"
		if p.GetExonerationRepasApplicable() {
			montant = math.Max(0, coutRepas-PlafondExonerationRepas)
			base = fmt.Sprintf("Coût %s − exonération %s F", FormatMilliersEspace(coutRepas), FormatMilliersEspace(PlafondExonerationRepas))
		}
		ajouter("AN_REPAS", "Avantage repas", base, montant)
	}

	if autres := math.Max(0, p.GetAutresAvantagesCoutReel()); autres > 0 {
		ajouter("AN_AUTRES", "Autres avantages en nature", "Coût réel supporté par l'employeur", autres)
	}

	v := r.Vehicule
	if v != nil {
		ajouter("AN_VEHICULE", "Avantage véhicule — "+v.GetLibelleType(), v.GetTraitementFiscal(), v.GetAvantageImposable())
	}

	total := 0.0
	for _, c := range res.Composantes {
		total += c.Montant
	}
	participation := math.Max(0, p.GetParticipationSalarieHorsVehicule())
	imposable := math.Max(0, total-participation)
	salaire := math.Max(0, r.GetSalaireEtPrimesImposables())

	res.TotalAvantParticipation = Arrondi2(total)
	res.ParticipationSalarie = Arrondi2(participation)
	res.AvantageImposable = Arrondi2(imposable)
	res.SalaireImposable = Arrondi2(salaire)
	res.SalaireBrutImposable = Arrondi2(salaire + imposable)

	if p.ValeurReelleAvantagesHorsVehiculeCnps != nil || (v != nil && v.GetValeurReelleCnps() != 0) {
		reelHors := p.GetValeurReelleAvantagesHorsVehiculeCnps()
		reelVeh := 0.0
		if v != nil {
			reelVeh = v.GetValeurReelleCnps()
		}
		res.ValeurReelleAvantages = Arrondi2(reelHors + reelVeh)
		res.BaseCnpsIndicative = ptr(Arrondi2(salaire + reelHors + reelVeh))
		res.EcartFiscalCnps = ptr(Arrondi2(reelHors + reelVeh - total))
	}

	for _, c := range res.Composantes {
		if c.Montant < 0 {
			res.Alertes = append(res.Alertes, fmt.Sprintf("Le montant de « %s » est négatif.", c.Libelle))
		}
	}
	if p.GetLogementFourni() && nbPieces > PiecesMaximumBareme {
		res.Alertes = append(res.Alertes, fmt.Sprintf(
			"Nombre de pièces plafonné à %d par le barème (ligne « 7 pièces et + »).", PiecesMaximumBareme))
	}
	return res
}
