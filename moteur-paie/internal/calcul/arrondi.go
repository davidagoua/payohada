// Package calcul implémente les règles de paie ivoiriennes.
//
// Toutes les fonctions sont pures : aucune entrée/sortie, aucune horloge,
// aucun état global. Les résultats doivent être identiques au centime près à
// ceux de l'ancien moteur Python ; les arrondis et les formats de libellés
// reproduisent donc fidèlement la sémantique Python (`round`, f-strings).
//
// Deux règles de flottants à respecter dans tout le paquet :
//
//   - tout produit qui alimente une addition est écrit `float64(a * b)` : sans
//     cette conversion explicite, le compilateur peut fusionner `a*b + c` en
//     une instruction FMA (arm64 notamment), au résultat différent d'un ulp de
//     celui de Python, qui arrondit chaque opération ;
//   - les sommes sont des boucles naïves de gauche à droite, comme `sum()` en
//     Python 3.11 (version de production). Python 3.12+ compense la somme
//     (Neumaier) : ne pas s'étonner d'écarts d'un ulp avec un Python local récent.
package calcul

import (
	"fmt"
	"math"
	"strconv"
	"strings"
	"time"
)

// Arrondi reproduit `round(x, n)` de Python : arrondi au plus proche de la
// valeur décimale exacte du flottant, égalité vers le chiffre pair.
// strconv applique exactement cette règle (formatage correctement arrondi).
func Arrondi(x float64, n int) float64 {
	if math.IsNaN(x) || math.IsInf(x, 0) {
		return x
	}
	v, _ := strconv.ParseFloat(strconv.FormatFloat(x, 'f', n, 64), 64)
	return v
}

// Arrondi2 est le cas courant des montants en FCFA (deux décimales).
func Arrondi2(x float64) float64 { return Arrondi(x, 2) }

// ArrondiEntier reproduit `int(round(x))` (égalité vers le pair).
func ArrondiEntier(x float64) int { return int(math.RoundToEven(x)) }

// separerMilliers insère `sep` tous les trois chiffres de la partie entière.
func separerMilliers(entier string, sep string) string {
	signe := ""
	if strings.HasPrefix(entier, "-") {
		signe, entier = "-", entier[1:]
	}
	if len(entier) <= 3 {
		return signe + entier
	}
	var b strings.Builder
	tete := len(entier) % 3
	if tete > 0 {
		b.WriteString(entier[:tete])
	}
	for i := tete; i < len(entier); i += 3 {
		if b.Len() > 0 {
			b.WriteString(sep)
		}
		b.WriteString(entier[i : i+3])
	}
	return signe + b.String()
}

// FormatMilliers reproduit `f"{x:,.0f}"` (virgule comme séparateur).
func FormatMilliers(x float64) string {
	return separerMilliers(strconv.FormatFloat(x, 'f', 0, 64), ",")
}

// FormatMilliersEspace reproduit `f"{x:,.0f}".replace(",", " ")`.
func FormatMilliersEspace(x float64) string {
	return separerMilliers(strconv.FormatFloat(x, 'f', 0, 64), " ")
}

// FormatG reproduit `f"{x:g}"` (6 chiffres significatifs, zéros retirés).
func FormatG(x float64) string {
	s := fmt.Sprintf("%.6g", x)
	// Go conserve les zéros de queue d'une mantisse exponentielle ; Python
	// les retire (« 1.5e+06 » et non « 1.50000e+06 »).
	if i := strings.IndexAny(s, "eE"); i >= 0 {
		mantisse, exp := s[:i], s[i:]
		if strings.Contains(mantisse, ".") {
			mantisse = strings.TrimRight(strings.TrimRight(mantisse, "0"), ".")
		}
		return mantisse + exp
	}
	return s
}

// FormatParts reproduit `f"{parts:.1f}".rstrip('0').rstrip('.')`.
func FormatParts(parts float64) string {
	s := strconv.FormatFloat(parts, 'f', 1, 64)
	return strings.TrimRight(strings.TrimRight(s, "0"), ".")
}

// ParseDate lit une date ISO (seuls les 10 premiers caractères comptent).
// Retourne ok=false pour une chaîne vide ou invalide.
func ParseDate(s string) (time.Time, bool) {
	if len(s) < 10 {
		return time.Time{}, false
	}
	t, err := time.Parse("2006-01-02", s[:10])
	if err != nil {
		return time.Time{}, false
	}
	return t, true
}

// FormatDateFr reproduit `strftime('%d/%m/%Y')`, ou "" si la date est absente.
func FormatDateFr(s string) string {
	t, ok := ParseDate(s)
	if !ok {
		return ""
	}
	return t.Format("02/01/2006")
}

func ptr(x float64) *float64 { return &x }
