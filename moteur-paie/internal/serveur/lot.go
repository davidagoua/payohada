package serveur

import (
	"context"
	"fmt"
	"log/slog"
	"runtime"
	"runtime/debug"
	"sync"

	"google.golang.org/grpc/codes"
	"google.golang.org/grpc/status"

	pb "payohada/moteur-paie/gen/paie/v1"
	"payohada/moteur-paie/internal/calcul"
)

// MaxBulletinsParLot borne la taille d'un lot (protection mémoire).
const MaxBulletinsParLot = 10_000

// Nouveau crée le serveur. `parallelisme` est le nombre maximal de bulletins
// calculés en même temps, tous lots confondus ; 0 ou moins = GOMAXPROCS.
func Nouveau(parallelisme int) Serveur {
	if parallelisme <= 0 {
		parallelisme = runtime.GOMAXPROCS(0)
	}
	return Serveur{jetons: make(chan struct{}, parallelisme)}
}

// Parallelisme renvoie le nombre de calculs simultanés autorisés.
func (s Serveur) Parallelisme() int { return cap(s.jetons) }

// CalculerBulletins calcule un lot de bulletins dans des goroutines.
//
// Chaque bulletin est indépendant (le moteur est pur) : un pool de goroutines
// les traite en parallèle, et un sémaphore partagé par toutes les requêtes
// borne le nombre de calculs simultanés pour ne pas saturer les cœurs quand
// plusieurs dossiers sont calculés en même temps. Les résultats sont rangés à
// l'index de leur requête : l'ordre est conservé sans tri. Une erreur de
// saisie (ou une panique) n'affecte que son bulletin.
func (s Serveur) CalculerBulletins(ctx context.Context, r *pb.CalculerBulletinsRequest) (*pb.CalculerBulletinsResponse, error) {
	requetes := r.GetBulletins()
	if len(requetes) > MaxBulletinsParLot {
		return nil, status.Errorf(codes.InvalidArgument, "lot trop volumineux : %d bulletins (maximum %d)", len(requetes), MaxBulletinsParLot)
	}
	resultats := make([]*pb.ResultatBulletinLot, len(requetes))

	travailleurs := min(s.Parallelisme(), len(requetes))
	indices := make(chan int)
	var wg sync.WaitGroup
	for range travailleurs {
		wg.Add(1)
		go func() {
			defer wg.Done()
			for i := range indices {
				resultats[i] = s.calculerUn(ctx, requetes[i])
			}
		}()
	}

distribution:
	for i := range requetes {
		select {
		case indices <- i:
		case <-ctx.Done():
			break distribution
		}
	}
	close(indices)
	wg.Wait()

	if err := ctx.Err(); err != nil {
		return nil, status.FromContextError(err).Err()
	}
	return &pb.CalculerBulletinsResponse{Resultats: resultats}, nil
}

// calculerUn calcule un bulletin en tenant un jeton du sémaphore global.
func (s Serveur) calculerUn(ctx context.Context, r *pb.CalculerBulletinRequest) (res *pb.ResultatBulletinLot) {
	select {
	case s.jetons <- struct{}{}:
		defer func() { <-s.jetons }()
	case <-ctx.Done():
		return &pb.ResultatBulletinLot{Resultat: &pb.ResultatBulletinLot_Erreur{Erreur: "calcul annulé"}}
	}
	// Une panique dans une goroutine arrêterait tout le processus : elle est
	// convertie en erreur sur ce seul bulletin.
	defer func() {
		if p := recover(); p != nil {
			slog.Error("panique pendant le calcul d'un bulletin", "panique", p, "pile", string(debug.Stack()))
			res = &pb.ResultatBulletinLot{Resultat: &pb.ResultatBulletinLot_Erreur{Erreur: fmt.Sprintf("erreur interne du moteur : %v", p)}}
		}
	}()
	bulletin, err := calcul.CalculerBulletin(r)
	if err != nil {
		return &pb.ResultatBulletinLot{Resultat: &pb.ResultatBulletinLot_Erreur{Erreur: status.Convert(erreur(err)).Message()}}
	}
	return &pb.ResultatBulletinLot{Resultat: &pb.ResultatBulletinLot_Bulletin{Bulletin: bulletin}}
}
