# Référentiel des calculs réglementaires — Côte d'Ivoire

Ce document décrit les règles implémentées dans `backend/app/services/` et les
textes sur lesquels elles s'appuient. Il sert de référence pour vérifier un
calcul et pour préparer une mise à jour réglementaire.

> Toutes les valeurs paramétrables sont regroupées en tête de chaque module
> afin d'être ajustées sans toucher à la logique. Les montants doivent être
> validés par un professionnel avant usage en production.

---

## 1. Indemnité de licenciement et de départ à la retraite

**Textes** : décret n° 2017-210 du 30 mars 2017 (abrogeant le décret n° 96-201
du 7 mars 1996), articles 2, 4 et 5.

| Élément | Règle |
|---|---|
| Conditions (art. 2) | Au moins **1 an de service effectif** et **absence de faute lourde** |
| Salaire de référence (art. 4) | **Salaire global mensuel moyen des 12 derniers mois** |
| Barème (art. 4) | **30 %** de la 1re à la 5e année · **35 %** de la 6e à la 10e · **40 %** au-delà |
| Fractions d'année | Retenues en **mois complets**, arrondies au mois inférieur |
| Départ à la retraite (art. 5) | Calculé dans les **mêmes conditions** que le licenciement |

Formule : `indemnité = Σ (mois de la tranche / 12) × taux × salaire mensuel moyen`

**Exemple** — 104 mois d'ancienneté, 12 salaires de 300 000 F :
`60/12 × 30 % × 300 000 = 450 000` + `44/12 × 35 % × 300 000 ≈ 385 000` = **835 000 F**

Module : `app/services/indemnites_rupture.py`
Fonctions : `calculer_indemnite_rupture()`, `anciennete_en_mois()`

---

## 2. Indemnité de décès et frais funéraires

**Texte** : décret n° 2017-210 (droits des ayants droit).

| Élément | Règle |
|---|---|
| Indemnité | **Équivalente à l'indemnité de licenciement** (barème 30/35/40 %) |
| Éligibilité | **≥ 12 mois d'ancienneté** *ou* conditions de départ à la retraite remplies |
| Frais funéraires | **3 ×** le SMHC mensuel jusqu'à 5 ans · **4 ×** de 6 à 10 ans · **6 ×** au-delà |

Les frais funéraires sont dus **même lorsque l'indemnité ne l'est pas**.

**Exemple** — 72 mois, salaire moyen 350 000 F, SMHC 125 000 F :
indemnité `5 × 30 % × 350 000 + 1 × 35 % × 350 000 = 647 500` ; frais `4 × 125 000 = 500 000` → **1 147 500 F**

Module : `app/services/indemnites_rupture.py`
Fonctions : `calculer_indemnite_deces()`, `multiplicateur_frais_funeraire()`

---

## 3. Indemnité de fin de CDD

**Texte** : article 15.8 du Code du travail (loi n° 2015-532).

| Élément | Règle |
|---|---|
| Montant | **3 %** du total des rémunérations brutes perçues pendant le contrat |
| Versement | Lors du règlement du dernier salaire |

### Cas d'exclusion retenus

- refus d'un CDI pour le même emploi ou un emploi similaire à rémunération au moins équivalente ;
- rupture anticipée à l'initiative du salarié ;
- rupture consécutive à une faute lourde ;
- conclusion effective d'un CDI à l'issue du CDD.

Tout autre motif est marqué **« à vérifier »** : aucun montant n'est attribué
automatiquement.

Module : `app/services/indemnites_rupture.py`
Fonctions : `calculer_indemnite_fin_cdd()`

---

## 4. Gratification annuelle (prime de fin d'année)

**Texte** : article 53 de la Convention collective interprofessionnelle.

| Élément | Règle |
|---|---|
| Base | **Salaire minimum conventionnel mensuel de la catégorie** (SMHC), et non le salaire réellement versé |
| Minimum | **75 %** du SMHC sur une année pleine |
| Prorata | **Année de 360 jours** (12 × 30), bornes incluses |
| Règles d'entreprise | Un taux supérieur ou un montant fixe peut être paramétré ; **le montant le plus favorable est retenu** |

Formule : `gratification = max(SMHC × 75 % × prorata ; SMHC × taux entreprise × prorata ; montant fixe × prorata)`

**Exemple** — SMHC 125 000 F, 270 jours de service :
`125 000 × 75 % = 93 750` → `93 750 × (270/360) =` **70 312,50 F**

Module : `app/services/conges_gratification.py`
Fonctions : `calculer_gratification()`, `jours_service_annuels()`, `jours_service_360()`

---

## 5. Congés payés

**Textes** : Code du travail art. 25.1 et 25.2 ; Convention collective art. 71
et 72 ; décret n° 98-39 du 28 janvier 1998, art. 12, 14 et 16.

| Élément | Règle |
|---|---|
| Acquisition | **2,5 jours ouvrables** par mois de service effectif |
| Majorations d'ancienneté | < 5 ans : 0 · 5 à < 10 : 1 j · 10 à < 15 : 2 j · 15 à < 20 : 3 j · 20 à < 25 : 5 j · 25 à < 30 : 7 j · ≥ 30 : **8 j** |

> **Taux d'acquisition retenu : 2,5 jours par mois.**
> Le minimum légal est de 2,2 jours (Code du travail, art. 25.1). La convention
> collective applicable en accorde 2,5 : une disposition plus favorable au
> salarié, qui prévaut sur le minimum. Le taux n'existe qu'à un seul endroit du
> code (`JOURS_CONGES_PAR_MOIS`, dans `app/services/conges_gratification.py`) et
> est importé par le calcul du bulletin comme par l'estimation du solde au
> départ. Le minimum légal est conservé sous `JOURS_CONGES_PAR_MOIS_LEGAL`, et
> un test vérifie que le taux retenu ne lui est jamais inférieur.
| Salaire journalier | Salaire mensuel moyen **/ 30** (art. 71) |
| Conversion ouvrables → calendaires | Coefficient **1,25** (24 j ouvrables = 30 j calendaires) |

### Deux méthodes de valorisation

1. **Conventionnelle** (art. 71-72) : `salaire journalier × jours calendaires`
2. **Décret n° 98-39** (art. 12) : allocation principale = `rémunération totale × 1/12`, puis `(allocation principale / jours principaux acquis) × solde`

Les deux montants sont calculés et comparés ; la méthode retenue est
paramétrable. Un montant validé par le gestionnaire peut être saisi directement.

**Exemple** — 12 mois à 350 000 F, 12 mois de service, 15 jours pris :
droits `12 × 2,5 = 30 j` ; solde `15 j ouvrables = 18,75 j calendaires` ;
conventionnelle `11 666,67 × 18,75 =` **218 750 F** ; décret `(350 000/30) × 15 = 175 000 F`.

Module : `app/services/conges_gratification.py`
Fonctions : `calculer_conges_payes()`, `droits_conges_acquis()`, `majoration_anciennete()`

---

## 6. Avantages en nature

**Source** : note de service DGI du 08/07/2024 (n° 0053/0001).

### Barème logement (montants mensuels en F CFA)

| Pièces | Logement | Mobilier | Électricité | Eau |
|---:|---:|---:|---:|---:|
| 1 | 60 000 | 10 000 | 10 000 | 10 000 |
| 2 | 80 000 | 20 000 | 20 000 | 15 000 |
| 3 | 160 000 | 40 000 | 30 000 | 20 000 |
| 4 | 300 000 | 60 000 | 40 000 | 30 000 |
| 5 | 480 000 | 80 000 | 50 000 | 40 000 |
| 6 | 600 000 | 100 000 | 60 000 | 50 000 |
| 7 et + | 800 000 | 150 000 | 70 000 | 60 000 |

### Autres composantes

| Élément | Montant |
|---|---|
| Climatiseur / pièce climatisée | 20 000 par unité |
| Piscine | 30 000 forfait mensuel |
| Gardien / jardinier | 50 000 par personne |
| Employé de maison | 60 000 par personne |
| Cuisinier | 90 000 par personne |
| Repas | Coût réel − **30 000** d'exonération si applicable |
| Autres avantages | Coût réel supporté par l'employeur |

### Véhicule

| Mise à disposition | Traitement fiscal |
|---|---|
| Véhicule de fonction ou de service | **Non imposable** (note DGI du 08/07/2024) |
| Transport collectif — coûts réels | Coût total / nombre de bénéficiaires, **− 30 000** d'exonération, − participation |
| Transport collectif — forfait par salarié | Forfait **− 30 000**, − participation |
| Autre véhicule taxable | Valeur réelle mensuelle |

### Articulation des assiettes

```
Avantage imposable      = Σ composantes − participation du salarié
Salaire brut imposable  = salaire et primes imposables + avantage imposable
Assiette CNPS           = salaire hors avantage + valeur réelle saisie
```

Le **fisc** retient une évaluation forfaitaire, la **CNPS** la valeur réelle :
les deux assiettes sont donc saisies séparément et suivies distinctement.

**Exemple** — salaire 1 000 000 F, logement 3 pièces avec charges, 2 climatiseurs :
`160 000 + 40 000 + 30 000 + 20 000 + 40 000 = 290 000` → brut imposable **1 290 000 F**

Module : `app/services/avantages_nature.py`
Fonctions : `calculer_avantages_nature()`, `calculer_avantage_vehicule()`, `bareme_logement()`

---

## 7. Impôt sur les traitements et salaires (ITS)

**Textes** : ordonnance n° 2023-719 du 13 septembre 2023, applicable au
1er janvier 2024 ; doctrine DGI 2024 (dont la note n° 0026 du 3 janvier 2024).

La réforme a fusionné l'impôt sur les salaires, la contribution nationale et
l'IGR en un impôt unique et progressif. Elle a **supprimé l'abattement
forfaitaire de 20 %** pour frais professionnels et remplacé le quotient
familial par une **réduction d'impôt pour charges de famille (RICF)**.

### Base imposable

Le revenu brut imposable est le **montant total brut** des traitements,
indemnités, émoluments, salaires, primes, heures supplémentaires et avantages
en nature, diminué des seules exonérations légales (indemnité de transport dans
ses limites, indemnités de rupture, etc.).

> **Depuis la réforme, la part salariale CNPS et la CMU ne sont plus déduites
> de la base de l'ITS** : les cotisations et l'impôt se calculent sur le même
> brut. L'ITS ne peut pas être négatif.

### Barème mensuel progressif

| Tranche mensuelle (FCFA) | Taux |
|---|---|
| 0 → 75 000 | 0 % |
| 75 001 → 240 000 | 16 % |
| 240 001 → 800 000 | 21 % |
| 800 001 → 2 400 000 | 24 % |
| 2 400 001 → 8 000 000 | 28 % |
| > 8 000 000 | 32 % |

Chaque tranche n'est imposée que pour la portion qui y tombe.

### Réduction pour charges de famille (RICF)

`RICF = (parts − 1) × 11 000 F`, plafonnée à 4 parts supplémentaires
(44 000 F) et au montant de l'impôt brut.

| Situation | Parts |
|---|---|
| Célibataire, divorcé(e) ou veuf(ve) sans enfant | 1 |
| Marié(e) sans enfant | 2 |
| Célibataire ou divorcé(e) avec 1 enfant | 2 |
| Marié(e) ou veuf(ve) avec 1 enfant | 2,5 |
| Célibataire ou divorcé(e) avec 2 enfants | 2,5 |
| Marié(e) ou veuf(ve) avec 2 enfants | 3 |
| … puis 0,5 part par enfant supplémentaire | plafond **5 parts** |

### Exemple

Brut 300 000 F, 1 part :
`16 % × 165 000 + 21 % × 60 000 = 26 400 + 12 600 = 39 000 F`.
RICF nulle → **ITS = 39 000 F**.

Même brut, marié(e) avec 2 enfants (3 parts) :
`39 000 − (2 × 11 000) = 17 000 F`.

### Implémentation

- `app/services/payroll.py` : `bareme_its()`, `parts_familiales()`,
  `calculer_its()` — fonctions pures partagées par le moteur de bulletin et le
  simulateur, afin que les deux donnent toujours le même résultat.
- La RICF unitaire reste paramétrable par la constante `RICF_MONTANT`
  (écran Administration → Constantes).
- Transport domicile-travail (`app/services/transport.py`) : exonéré par mois
  jusqu'à 30 000 F dans le district d'Abidjan, 24 000 F à Bouaké et 20 000 F
  ailleurs (arrêté n° 2020-012/MEPS/CAB du 30 janvier 2020), selon la ville de
  l'établissement — Abidjan si elle n'est pas renseignée. L'excédent entre dans
  la base de l'ITS, des taxes patronales et de la CNPS. Le transport du contrat
  et les primes dont le code contient `TRANSPORT` partagent un seul plafond.
  Constantes : `TRANSPORT_EXO_ABIDJAN`, `_BOUAKE`, `_AUTRES`.
- Régime des primes (`app/services/regimes_primes.py`), réglé par rubrique dans
  le plan de paie ; sans réglage, une prime est soumise en totalité :
  - frais d'emploi (représentation, déplacement, mission, tenue, outillage…) :
    exonérés d'ITS dans la limite commune de 10 % de la rémunération totale en
    espèces, hors transport exonéré (art. 116-1° du CGI), et seulement si la
    prime est cochée « frais justifiés » ;
  - franchises CNPS en SMIG horaire (SMIG / 173,33) : panier 3 par panier,
    salissure 13, tenue 7, outillage 10 par mois ;
  - frais réels justifiés : hors des deux bases.
  Les primes de panier et de salissure restent imposables à l'ITS en totalité.
- La dotation téléphonique du contrat est soumise à l'ITS et à la CNPS. Un
  téléphone professionnel justifié se saisit en prime `TELEPHONE_PRO`.
- Le champ `bulletins_paie.net_imposable` porte désormais la base retenue
  (le brut imposable) ; il est libellé « Brut imposable (ITS) » dans l'IHM et
  les états.

---

## Points de vigilance

1. **Le SMHC est indispensable** à la gratification et aux frais funéraires. Il
   est lu sur le contrat (`contrats.smhc_mensuel`) ou, à défaut, sur la grille du
   poste de salaire rattaché. S'il est absent, un avertissement est remis plutôt
   qu'un montant erroné.
2. **Les barèmes sont forfaitaires** : une convention collective ou un accord
   d'entreprise plus favorable doit primer.
3. **Le salaire de référence** (12 derniers mois) est repris des bulletins
   existants ; il peut être transmis explicitement lorsqu'un mois doit être
   écarté (prime exceptionnelle, rappel).
4. **Les indemnités de rupture sont exonérées d'ITS** dans les limites légales :
   elles sont intégrées au solde de tout compte, pas au brut du bulletin.
