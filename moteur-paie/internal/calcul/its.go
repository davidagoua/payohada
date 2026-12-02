package calcul

import (
	"log/slog"
	"math"
	"regexp"
	"strconv"
	"strings"
)

// ═══════════════════════════════════════════════════════════════════════
// IMPÔT SUR LES TRAITEMENTS ET SALAIRES (ITS) — Côte d'Ivoire
//
// Ordonnance n° 2023-719 du 13 septembre 2023, applicable au 1er janvier
// 2024 : impôt unique progressif assis sur le brut imposable, sans abattement
// de 20 %, avec une réduction d'impôt pour charges de famille (RICF).
// ═══════════════════════════════════════════════════════════════════════

type trancheIts struct{ basse, haute, taux float64 }

// TranchesIts est le barème mensuel progressif.
var TranchesIts = []trancheIts{
	{0, 75_000, 0},
	{75_000, 240_000, 0.16},
	{240_000, 800_000, 0.21},
	{800_000, 2_400_000, 0.24},
	{2_400_000, 8_000_000, 0.28},
	{8_000_000, math.Inf(1), 0.32},
}

// PartsItsMax est le nombre de parts maximal retenu pour la RICF (art. 120 CGI).
const PartsItsMax = 5.0

// RicfParPartDefaut est la réduction par part au-delà de la première.
const RicfParPartDefaut = 11_000.0

// BaremeIts calcule l'impôt brut sur salaire (IBS), tranche par tranche.
func BaremeIts(baseImposable float64) float64 {
	total := 0.0
	base := math.Max(0, baseImposable)
	for _, t := range TranchesIts {
		if base > t.basse {
			portion := math.Min(base, t.haute) - t.basse
			if portion > 0 {
				total += float64(portion * t.taux)
			}
		}
	}
	return total
}

// PartsFamiliales retourne le nombre de parts fiscales, plafonné à 5.
func PartsFamiliales(situation string, enfantsCharge int) float64 {
	s := strings.ToLower(strings.TrimSpace(situation))
	enfants := float64(max(0, enfantsCharge))
	var parts float64
	switch {
	case strings.Contains(s, "mari"):
		parts = 2.0 + float64(enfants*0.5)
	case strings.Contains(s, "veuf") || strings.Contains(s, "veuve"):
		if enfants == 0 {
			parts = 1.0
		} else {
			parts = 2.0 + float64(enfants*0.5)
		}
	case enfants == 0:
		parts = 1.0
	case enfants == 1:
		parts = 2.0
	default:
		parts = 2.0 + float64((enfants-1)*0.5)
	}
	return math.Min(PartsItsMax, parts)
}

// CalculerIts retourne (ibs, parts, ricfApplicable). La RICF imputable ne
// dépasse jamais l'impôt brut : l'ITS ne peut pas être négatif.
func CalculerIts(baseImposable float64, situation string, enfantsCharge int, ricfParPart float64) (float64, float64, float64) {
	ibs := BaremeIts(baseImposable)
	parts := PartsFamiliales(situation, enfantsCharge)
	plafond := float64((PartsItsMax - 1.0) * ricfParPart)
	ricf := math.Min(math.Max(0, float64((parts-1.0)*ricfParPart)), plafond)
	return ibs, parts, math.Min(ricf, ibs)
}

// HsMajorations : 15 %, 25 %, 50 %, 75 % (nuit/dimanche/férié), 100 %.
var HsMajorations = map[int]float64{15: 1.15, 25: 1.25, 50: 1.50, 75: 1.75, 100: 2.00}

var reChiffres = regexp.MustCompile(`\d+`)

// MajorationHeureSup déduit la majoration d'un code (HS15, HS_15, HS-15…).
// Un code inconnu est payé au taux de base **et journalisé**.
func MajorationHeureSup(code string) float64 {
	if code == "" {
		slog.Warn("Code d'heure supplémentaire vide : majoration nulle appliquée.")
		return 1.0
	}
	m := reChiffres.FindString(code)
	if m == "" {
		slog.Warn("Code d'heure supplémentaire non reconnu : majoration nulle.", "code", code)
		return 1.0
	}
	taux, err := strconv.Atoi(m)
	if err != nil {
		return 1.0
	}
	maj, ok := HsMajorations[taux]
	if !ok {
		slog.Warn("Majoration inconnue : taux de base appliqué.", "code", code)
		return 1.0
	}
	return maj
}

// ResoudreBrutEtSursalaire décompose le brut porté au contrat.
//
// Le montant saisi **est** le salaire brut ; le sursalaire en est une
// composante et n'y est jamais ajouté. Retourne (brut, base, sursalaire) avec
// base + sursalaire == brut. Sur un contrat horaire, montant et sursalaire
// sont des taux horaires ramenés au mois.
func ResoudreBrutEtSursalaire(unite, typeSalaire string, baseStandard, montantSaisi, sursalaireContrat float64) (float64, float64, float64) {
	montant := math.Max(0, montantSaisi)
	surSaisi := math.Max(0, sursalaireContrat)
	var brut, sur float64
	if unite == "Jours" || typeSalaire == "Mensuel" {
		brut, sur = montant, surSaisi
	} else {
		brut, sur = float64(montant*baseStandard), float64(surSaisi*baseStandard)
	}
	sur = math.Min(sur, brut)
	return brut, math.Max(0, brut-sur), sur
}
