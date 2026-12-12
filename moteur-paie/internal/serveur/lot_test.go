package serveur

import (
	"context"
	"testing"

	"google.golang.org/grpc/codes"
	"google.golang.org/grpc/status"
	"google.golang.org/protobuf/proto"

	pb "payohada/moteur-paie/gen/paie/v1"
)

func requete(salaire float64) *pb.CalculerBulletinRequest {
	return &pb.CalculerBulletinRequest{
		Mois: 3, Annee: 2026,
		Contrat: &pb.ContratPaie{UniteTemps: "Heures", TypeSalaire: "Mensuel", SalaireMensuel: salaire},
		Salarie: &pb.SalariePaie{SituationMatrimoniale: "Marié", EnfantsCharge: 2},
	}
}

func TestLotOrdreConserveEtIdentiqueAuCalculUnitaire(t *testing.T) {
	s := Nouveau(4)
	var lot []*pb.CalculerBulletinRequest
	for i := range 500 {
		lot = append(lot, requete(100_000+float64(i)*1_237))
	}
	res, err := s.CalculerBulletins(context.Background(), &pb.CalculerBulletinsRequest{Bulletins: lot})
	if err != nil {
		t.Fatal(err)
	}
	if len(res.Resultats) != len(lot) {
		t.Fatalf("%d résultats pour %d requêtes", len(res.Resultats), len(lot))
	}
	for i, r := range lot {
		seul, err := s.CalculerBulletin(context.Background(), r)
		if err != nil {
			t.Fatal(err)
		}
		if !proto.Equal(seul, res.Resultats[i].GetBulletin()) {
			t.Fatalf("bulletin %d différent du calcul unitaire", i)
		}
	}
}

func TestLotErreurIsolee(t *testing.T) {
	invalide := requete(300_000)
	invalide.Mois = 13
	res, err := Nouveau(2).CalculerBulletins(context.Background(), &pb.CalculerBulletinsRequest{
		Bulletins: []*pb.CalculerBulletinRequest{requete(300_000), invalide, {Mois: 3, Annee: 2026}, requete(250_000)},
	})
	if err != nil {
		t.Fatal(err)
	}
	attendu := []string{"", "mois invalide : 13", "contrat manquant", ""}
	for i, r := range res.Resultats {
		if r.GetErreur() != attendu[i] || (attendu[i] == "") != (r.GetBulletin() != nil) {
			t.Fatalf("résultat %d : %v", i, r)
		}
	}
	if res.Resultats[0].GetBulletin().NetAPayer != 263_600 {
		t.Fatalf("net %v", res.Resultats[0].GetBulletin().NetAPayer)
	}
}

func TestLotVide(t *testing.T) {
	res, err := Nouveau(0).CalculerBulletins(context.Background(), &pb.CalculerBulletinsRequest{})
	if err != nil || len(res.Resultats) != 0 {
		t.Fatalf("%v %v", res, err)
	}
}

func TestLotAnnule(t *testing.T) {
	ctx, annuler := context.WithCancel(context.Background())
	annuler()
	lot := make([]*pb.CalculerBulletinRequest, 100)
	for i := range lot {
		lot[i] = requete(300_000)
	}
	_, err := Nouveau(2).CalculerBulletins(ctx, &pb.CalculerBulletinsRequest{Bulletins: lot})
	if status.Code(err) != codes.Canceled {
		t.Fatalf("Canceled attendu, obtenu %v", err)
	}
}

func TestLotTropVolumineux(t *testing.T) {
	lot := make([]*pb.CalculerBulletinRequest, MaxBulletinsParLot+1)
	_, err := Nouveau(1).CalculerBulletins(context.Background(), &pb.CalculerBulletinsRequest{Bulletins: lot})
	if status.Code(err) != codes.InvalidArgument {
		t.Fatalf("InvalidArgument attendu, obtenu %v", err)
	}
}

func TestUnitaireErreurDeSaisie(t *testing.T) {
	_, err := Nouveau(1).CalculerBulletin(context.Background(), &pb.CalculerBulletinRequest{Mois: 3})
	if status.Code(err) != codes.InvalidArgument || status.Convert(err).Message() != "contrat manquant" {
		t.Fatalf("%v", err)
	}
}

func TestPaniqueConvertieEnErreur(t *testing.T) {
	// Une requête nil fait paniquer le calcul : seule cette requête échoue.
	res := Nouveau(1).calculerUn(context.Background(), nil)
	if res.GetBulletin() != nil || res.GetErreur() == "" {
		t.Fatalf("erreur attendue, obtenu %v", res)
	}
}

func BenchmarkLot(b *testing.B) {
	lot := make([]*pb.CalculerBulletinRequest, 1000)
	for i := range lot {
		lot[i] = requete(150_000 + float64(i)*997)
	}
	for _, p := range []int{1, 0} {
		s := Nouveau(p)
		b.Run("parallelisme="+map[int]string{1: "1", 0: "GOMAXPROCS"}[p], func(b *testing.B) {
			for b.Loop() {
				if _, err := s.CalculerBulletins(context.Background(), &pb.CalculerBulletinsRequest{Bulletins: lot}); err != nil {
					b.Fatal(err)
				}
			}
		})
	}
}
