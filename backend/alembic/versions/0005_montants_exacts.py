"""Montants exacts : colonnes de montants en NUMERIC au lieu de double precision.

Les montants (FCFA) passent en `NUMERIC(14,2)` ; les colonnes mixtes (montant
ou quantité) et le taux horaire en `NUMERIC(16,4)`. Côté Python, ils restent
des `float` (`asdecimal=False`).

**Aucun écart toléré.** Avant toute conversion, chaque valeur existante est
comparée à son arrondi à l'échelle cible : si une seule valeur changerait
(décimales au-delà de l'échelle, dépassement de capacité), la migration
s'arrête sans rien modifier et liste les colonnes en cause. Le bruit binaire
des `double` (1234.5600000000002) n'est pas un écart. Après conversion, le
nombre de valeurs et leur somme exacte sont recomparés colonne par colonne.

Le même contrôle se lance sans rien modifier : `python verifier_montants.py`.

Revision ID: 0005_montants_exacts
Revises: 0004_journal_audit
Create Date: 2026-12-15
"""
from typing import Sequence, Union

from alembic import op

revision: str = "0005_montants_exacts"
down_revision: Union[str, None] = "0004_journal_audit"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

#: (table, colonne, précision, échelle) — figé : ne pas dériver des modèles.
COLONNES = [
    ("avantages_en_nature", "cout_mensuel_repas", 14, 2),
    ("avantages_en_nature", "autres_avantages_cout_reel", 14, 2),
    ("avantages_en_nature", "participation_salarie_hors_vehicule", 14, 2),
    ("avantages_en_nature", "vehicule_carburant", 14, 2),
    ("avantages_en_nature", "vehicule_entretien", 14, 2),
    ("avantages_en_nature", "vehicule_assurance", 14, 2),
    ("avantages_en_nature", "vehicule_vignette", 14, 2),
    ("avantages_en_nature", "vehicule_autres", 14, 2),
    ("avantages_en_nature", "vehicule_forfait_mensuel", 14, 2),
    ("avantages_en_nature", "vehicule_valeur_reelle", 14, 2),
    ("avantages_en_nature", "vehicule_participation", 14, 2),
    ("avantages_en_nature", "vehicule_valeur_reelle_cnps", 14, 2),
    ("avantages_en_nature", "valeur_reelle_hors_vehicule_cnps", 14, 2),
    ("bulletins_paies", "salaire_brut", 14, 2),
    ("bulletins_paies", "cotisations_salariales", 14, 2),
    ("bulletins_paies", "cotisations_patronales", 14, 2),
    ("bulletins_paies", "net_a_payer", 14, 2),
    ("bulletins_paies", "net_imposable", 14, 2),
    ("contrats", "salaire_mensuel", 14, 2),
    ("contrats", "salaire_horaire", 16, 4),
    ("contrats", "sursalaire", 14, 2),
    ("contrats", "indemnite_transport", 14, 2),
    ("contrats", "dotation_telephonique", 14, 2),
    ("contrats", "smhc_mensuel", 14, 2),
    ("demandes_acomptes", "montant", 14, 2),
    ("dsns", "masse_salariale", 14, 2),
    ("dsns", "total_cotisations", 14, 2),
    ("lignes_bulletins_paies", "salaire_base", 14, 2),
    ("lignes_bulletins_paies", "base_s", 16, 4),
    ("lignes_bulletins_paies", "base_p", 16, 4),
    ("lignes_bulletins_paies", "montant_pr", 14, 2),
    ("lignes_bulletins_paies", "montant_cs", 14, 2),
    ("lignes_bulletins_paies", "montant_cp", 14, 2),
    ("lignes_declarations_cnps", "salaire_brut", 14, 2),
    ("lignes_declarations_cnps", "base_retraite", 14, 2),
    ("lignes_declarations_cnps", "base_pf_at_am", 14, 2),
    ("lignes_declarations_cnps", "cotisation_retraite", 14, 2),
    ("lignes_declarations_cnps", "cotisation_pf", 14, 2),
    ("lignes_declarations_cnps", "cotisation_at", 14, 2),
    ("lignes_declarations_cnps", "cotisation_am", 14, 2),
    ("paiements_cotisations_cnps", "montant", 14, 2),
    ("prets_salaries", "montant_pret", 14, 2),
    ("prets_salaries", "montant_mensualite", 14, 2),
    ("prets_salaries", "reste_a_rembourser", 14, 2),
    ("primes", "montant", 14, 2),
    ("primes", "base", 14, 2),
    ("soldes_tout_compte", "indemnite_licenciement", 14, 2),
    ("soldes_tout_compte", "indemnite_conges_payes", 14, 2),
    ("soldes_tout_compte", "indemnite_preavis", 14, 2),
    ("soldes_tout_compte", "indemnite_autre", 14, 2),
    ("soldes_tout_compte", "indemnite_fin_cdd", 14, 2),
    ("soldes_tout_compte", "indemnite_deces", 14, 2),
    ("soldes_tout_compte", "frais_funeraires", 14, 2),
    ("soldes_tout_compte", "gratification", 14, 2),
    ("soldes_tout_compte", "total", 14, 2),
]


def ecarts(executer) -> list[str]:
    """Valeurs qui changeraient à la conversion (vide : aucune).

    `executer(sql)` renvoie la première ligne du résultat.
    """
    problemes = []
    for table, colonne, precision, echelle in COLONNES:
        limite = 10 ** (precision - echelle)
        nombre, exemple = executer(f"""
            select count(*), min({colonne})
            from (
                select {colonne} from {table}
                where {colonne} is not null and (
                    {colonne} = 'NaN'::double precision
                    or abs({colonne}) >= {limite}
                    or abs({colonne} - round({colonne}::numeric, {echelle})::double precision)
                       > 1e-9 + abs({colonne}) * 1e-13
                )
            ) as e
        """)
        if nombre:
            problemes.append(
                f"{table}.{colonne} : {nombre} valeur(s) hors de NUMERIC({precision},{echelle}), ex. {exemple!r}"
            )
    return problemes


def _premiere_ligne(sql: str):
    return op.get_bind().exec_driver_sql(sql).first()


def upgrade() -> None:
    if op.get_bind().dialect.name != "postgresql":
        return
    problemes = ecarts(_premiere_ligne)
    if problemes:
        raise RuntimeError(
            "Conversion des montants refusée : des valeurs seraient modifiées.\n  "
            + "\n  ".join(problemes)
            + "\nCorriger ces valeurs (ou élargir l'échelle de la colonne) puis relancer."
        )

    avant = {}
    for table, colonne, _, echelle in COLONNES:
        avant[(table, colonne)] = tuple(_premiere_ligne(
            f"select count({colonne}), sum(round({colonne}::numeric, {echelle})) from {table}"
        ))
    for table, colonne, precision, echelle in COLONNES:
        op.execute(
            f"alter table {table} alter column {colonne} type numeric({precision},{echelle}) "
            f"using round({colonne}::numeric, {echelle})"
        )
    for table, colonne, _, _ in COLONNES:
        apres = tuple(_premiere_ligne(f"select count({colonne}), sum({colonne}) from {table}"))
        if apres != avant[(table, colonne)]:
            raise RuntimeError(
                f"Contrôle après conversion en échec sur {table}.{colonne} : "
                f"avant {avant[(table, colonne)]}, après {apres}."
            )


def downgrade() -> None:
    if op.get_bind().dialect.name != "postgresql":
        return
    for table, colonne, _, _ in COLONNES:
        op.execute(f"alter table {table} alter column {colonne} type double precision using {colonne}::double precision")
