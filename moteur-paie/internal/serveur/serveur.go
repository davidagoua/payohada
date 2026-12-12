// Package serveur expose le moteur de calcul en gRPC.
package serveur

import (
	"context"
	"errors"

	"google.golang.org/grpc/codes"
	"google.golang.org/grpc/status"

	pb "payohada/moteur-paie/gen/paie/v1"
	"payohada/moteur-paie/internal/calcul"
)

// Serveur implémente paie.v1.MoteurPaie. Il est sans état : une seule
// instance sert toutes les requêtes en parallèle (gRPC traite chaque appel
// dans sa propre goroutine). Créé par Nouveau.
type Serveur struct {
	pb.UnimplementedMoteurPaieServer
	// jetons borne le nombre de bulletins calculés simultanément.
	jetons chan struct{}
}

func erreur(err error) error {
	var saisie calcul.ErreurSaisie
	if errors.As(err, &saisie) {
		return status.Error(codes.InvalidArgument, saisie.Message)
	}
	return status.Error(codes.InvalidArgument, err.Error())
}

func (s Serveur) CalculerBulletin(ctx context.Context, r *pb.CalculerBulletinRequest) (*pb.CalculerBulletinResponse, error) {
	res := s.calculerUn(ctx, r)
	if b := res.GetBulletin(); b != nil {
		return b, nil
	}
	if err := ctx.Err(); err != nil {
		return nil, status.FromContextError(err).Err()
	}
	return nil, status.Error(codes.InvalidArgument, res.GetErreur())
}

func (Serveur) SimulerBulletin(_ context.Context, r *pb.SimulerBulletinRequest) (*pb.SimulerBulletinResponse, error) {
	res, err := calcul.SimulerBulletin(r)
	if err != nil {
		return nil, erreur(err)
	}
	return res, nil
}

func (Serveur) CalculerIts(_ context.Context, r *pb.CalculerItsRequest) (*pb.CalculerItsResponse, error) {
	ricf := calcul.RicfParPartDefaut
	if r.RicfParPart != nil {
		ricf = *r.RicfParPart
	}
	ibs, parts, applicable := calcul.CalculerIts(r.GetBaseImposable(), r.GetSituationMatrimoniale(), int(r.GetEnfantsCharge()), ricf)
	return &pb.CalculerItsResponse{Ibs: ibs, Parts: parts, RicfApplicable: applicable}, nil
}

func (Serveur) ResoudreBrutEtSursalaire(_ context.Context, r *pb.ResoudreBrutRequest) (*pb.ResoudreBrutResponse, error) {
	brut, base, sur := calcul.ResoudreBrutEtSursalaire(r.GetUnite(), r.GetTypeSalaire(), r.GetBaseStandard(), r.GetMontantSaisi(), r.GetSursalaireContrat())
	return &pb.ResoudreBrutResponse{BrutMensuel: brut, SalaireDeBase: base, Sursalaire: sur}, nil
}

func (Serveur) MajorationHeureSup(_ context.Context, r *pb.MajorationHeureSupRequest) (*pb.MajorationHeureSupResponse, error) {
	return &pb.MajorationHeureSupResponse{Majoration: calcul.MajorationHeureSup(r.GetCode())}, nil
}

func (Serveur) CalculerAvantageVehicule(_ context.Context, r *pb.AvantageVehiculeRequest) (*pb.ResultatVehicule, error) {
	return calcul.CalculerAvantageVehicule(r), nil
}

func (Serveur) CalculerAvantagesNature(_ context.Context, r *pb.AvantagesNatureRequest) (*pb.ResultatAvantagesNature, error) {
	return calcul.CalculerAvantagesNature(r), nil
}

func (Serveur) CalculerIndemniteRupture(_ context.Context, r *pb.IndemniteRuptureRequest) (*pb.ResultatIndemniteRupture, error) {
	return calcul.CalculerIndemniteRupture(r), nil
}

func (Serveur) CalculerIndemniteDeces(_ context.Context, r *pb.IndemniteDecesRequest) (*pb.ResultatIndemniteDeces, error) {
	return calcul.CalculerIndemniteDeces(r), nil
}

func (Serveur) CalculerIndemniteFinCdd(_ context.Context, r *pb.IndemniteFinCddRequest) (*pb.ResultatFinCdd, error) {
	return calcul.CalculerIndemniteFinCdd(r), nil
}

func (Serveur) CalculerCongesPayes(_ context.Context, r *pb.CongesPayesRequest) (*pb.ResultatConges, error) {
	return calcul.CalculerCongesPayes(r), nil
}

func (Serveur) CalculerGratification(_ context.Context, r *pb.GratificationRequest) (*pb.ResultatGratification, error) {
	return calcul.CalculerGratification(r), nil
}
