// Commande moteur-paie : sidecar gRPC de calcul de paie.
//
// Usage :
//
//	moteur-paie          démarre le serveur
//	moteur-paie sante    vérifie qu'un serveur local répond (healthcheck Docker)
//
// Variables d'environnement :
//
//	MOTEUR_PAIE_ADDR  adresse d'écoute (défaut « :50051 »)
//	MOTEUR_PAIE_PARALLELISME  bulletins calculés simultanément (défaut GOMAXPROCS)
//	LOG_LEVEL         debug | info (défaut) | warn | error
package main

import (
	"context"
	"log/slog"
	"net"
	"os"
	"os/signal"
	"strconv"
	"syscall"
	"time"

	"google.golang.org/grpc"
	"google.golang.org/grpc/credentials/insecure"
	"google.golang.org/grpc/health"
	healthpb "google.golang.org/grpc/health/grpc_health_v1"
	"google.golang.org/grpc/reflection"

	pb "payohada/moteur-paie/gen/paie/v1"
	"payohada/moteur-paie/internal/serveur"
)

func main() {
	niveau := new(slog.LevelVar)
	_ = niveau.UnmarshalText([]byte(envOu("LOG_LEVEL", "info")))
	slog.SetDefault(slog.New(slog.NewJSONHandler(os.Stdout, &slog.HandlerOptions{Level: niveau})))

	addr := envOu("MOTEUR_PAIE_ADDR", ":50051")
	if len(os.Args) > 1 && os.Args[1] == "sante" {
		os.Exit(verifierSante(addr))
	}
	lis, err := net.Listen("tcp", addr)
	if err != nil {
		slog.Error("écoute impossible", "addr", addr, "err", err)
		os.Exit(1)
	}

	parallelisme, _ := strconv.Atoi(os.Getenv("MOTEUR_PAIE_PARALLELISME"))
	moteur := serveur.Nouveau(parallelisme)
	srv := grpc.NewServer(
		grpc.ChainUnaryInterceptor(journaliser),
		// Un lot de plusieurs milliers de bulletins dépasse les 4 Mo par défaut.
		grpc.MaxRecvMsgSize(64<<20),
		grpc.MaxSendMsgSize(64<<20),
	)
	pb.RegisterMoteurPaieServer(srv, moteur)
	sante := health.NewServer()
	healthpb.RegisterHealthServer(srv, sante)
	sante.SetServingStatus(pb.MoteurPaie_ServiceDesc.ServiceName, healthpb.HealthCheckResponse_SERVING)
	reflection.Register(srv)

	ctx, stop := signal.NotifyContext(context.Background(), syscall.SIGINT, syscall.SIGTERM)
	defer stop()
	go func() {
		<-ctx.Done()
		slog.Info("arrêt demandé")
		sante.Shutdown()
		arret := make(chan struct{})
		go func() { srv.GracefulStop(); close(arret) }()
		select {
		case <-arret:
		case <-time.After(10 * time.Second):
			srv.Stop()
		}
	}()

	// La ligne « prêt » est attendue par le harnais de tests Python.
	slog.Info("moteur de paie prêt", "addr", lis.Addr().String(), "parallelisme", moteur.Parallelisme())
	if err := srv.Serve(lis); err != nil {
		slog.Error("serveur arrêté", "err", err)
		os.Exit(1)
	}
}

func journaliser(ctx context.Context, req any, info *grpc.UnaryServerInfo, handler grpc.UnaryHandler) (any, error) {
	debut := time.Now()
	res, err := handler(ctx, req)
	attrs := []any{"methode", info.FullMethod, "duree_ms", time.Since(debut).Milliseconds()}
	if err != nil {
		slog.Warn("appel en erreur", append(attrs, "err", err)...)
	} else {
		slog.Debug("appel", attrs...)
	}
	return res, err
}

func envOu(cle, defaut string) string {
	if v := os.Getenv(cle); v != "" {
		return v
	}
	return defaut
}

// verifierSante interroge le service de santé gRPC du serveur local.
func verifierSante(addr string) int {
	if len(addr) > 0 && addr[0] == ':' {
		addr = "127.0.0.1" + addr
	}
	ctx, annuler := context.WithTimeout(context.Background(), 3*time.Second)
	defer annuler()
	conn, err := grpc.NewClient(addr, grpc.WithTransportCredentials(insecure.NewCredentials()))
	if err != nil {
		return 1
	}
	defer conn.Close()
	res, err := healthpb.NewHealthClient(conn).Check(ctx, &healthpb.HealthCheckRequest{Service: pb.MoteurPaie_ServiceDesc.ServiceName})
	if err != nil || res.GetStatus() != healthpb.HealthCheckResponse_SERVING {
		return 1
	}
	return 0
}
