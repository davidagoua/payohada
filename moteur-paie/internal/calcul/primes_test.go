package calcul

import (
	"testing"

	pb "payohada/moteur-paie/gen/paie/v1"
)

func TestJoursTravailles(t *testing.T) {
	abs := func(debut, fin string, jours, heures float64) *pb.AbsenceSaisie {
		return &pb.AbsenceSaisie{DateDebut: debut, DateFin: fin, NbrJours: jours, NbrHeures: heures}
	}
	for _, c := range []struct {
		nom      string
		mois     int
		absences []*pb.AbsenceSaisie
		want     float64
	}{
		{"aucune", 6, nil, 26},
		{"dimanche seul", 6, []*pb.AbsenceSaisie{abs("2026-06-07", "2026-06-07", 1, 0)}, 26},
		{"demi-journée", 6, []*pb.AbsenceSaisie{abs("2026-06-01", "2026-06-01", 0.5, 0)}, 25.5},
		{"heures sans date", 6, []*pb.AbsenceSaisie{abs("", "", 0, 4)}, 25.5},
		{"jours sans date", 6, []*pb.AbsenceSaisie{abs("", "", 3, 0)}, 23},
		{"même jour saisi deux fois", 6, []*pb.AbsenceSaisie{abs("2026-06-01", "2026-06-03", 3, 0), abs("2026-06-03", "2026-06-04", 2, 0)}, 22},
		{"à cheval sur deux mois", 6, []*pb.AbsenceSaisie{abs("2026-06-29", "2026-07-10", 12, 0)}, 24},
		{"février entier", 2, []*pb.AbsenceSaisie{abs("2026-02-01", "2026-02-28", 28, 0)}, 0},
		{"juillet entier", 7, []*pb.AbsenceSaisie{abs("2026-07-01", "2026-07-31", 31, 0)}, 0},
	} {
		if got := joursTravailles(c.absences, 2026, c.mois, 8); got != c.want {
			t.Errorf("%s : %v jours, attendu %v", c.nom, got, c.want)
		}
	}
}

func TestCongeRemunere(t *testing.T) {
	for code, want := range map[string]bool{
		"CP": true, "abs_cp": true, "CONGES_ANNUELS": true, "CONGE_SANS_SOLDE": false, "MALADIE": false, "": false,
	} {
		if got := estCongeRemunere(code); got != want {
			t.Errorf("%q : %v, attendu %v", code, got, want)
		}
	}
}
