"""Alignement du schéma sur les modèles SQLAlchemy.

Après cette révision, `alembic check` ne détecte plus aucun écart entre les
modèles et la base : les prochaines évolutions se font par migrations
générées (`alembic revision --autogenerate`).

Toutes les opérations sont défensives : la base de production a été
construite au fil du temps (Supabase, schema.sql, apply_migrations.py) et
peut différer légèrement. Un index absent est créé, un index déjà renommé
est laissé tel quel ; aucune donnée n'est modifiée, sauf les horodatages
vides, renseignés avant de devenir obligatoires.

Revision ID: 0002_alignement
Revises: 0001_reference
"""
from alembic import op

revision = "0002_alignement"
down_revision = "0001_reference"
branch_labels = None
depends_on = None

#: Index existants, renommés selon la convention des modèles (ix_<table>_<colonne>).
RENOMMAGES = [
    ('idx_absences_contrat_periode', 'ix_absences_contrat_periode'),
    ('idx_archivages_documents_salarie', 'ix_archivages_documents_salarie_id'),
    ('idx_bulletin_dossier_periode', 'ix_bulletin_dossier_periode'),
    ('idx_constantes_code', 'ix_constantes_code'),
    ('idx_constantes_pays', 'ix_constantes_pays'),
    ('idx_departements_dossier', 'ix_departements_dossier_id'),
    ('idx_dossiers_siret', 'ix_dossiers_siret'),
    ('idx_entretiens_evaluations_salarie', 'ix_entretiens_evaluations_salarie_id'),
    ('idx_etablissements_siret', 'ix_etablissements_siret'),
    ('ix_etab_modes_paiement_mode', 'ix_etablissements_modes_paiement_mode_paiement_id'),
    ('idx_hs_contrat_periode', 'ix_hs_contrat_periode'),
    ('ix_imports_dossier', 'ix_imports_dossier_id'),
    ('idx_ligne_bulletin_code', 'ix_ligne_bulletin_code'),
    ('ix_lignes_declarations_cnps_declaration', 'ix_lignes_declarations_cnps_declaration_id'),
    ('ix_paiements_cnps_declaration', 'ix_paiements_cotisations_cnps_declaration_id'),
    ('idx_password_reset_tokens_expires', 'ix_password_reset_tokens_expires_at'),
    ('idx_password_reset_tokens_utilisateur', 'ix_password_reset_tokens_utilisateur_id'),
    ('idx_periodes_paie_dossier', 'ix_periodes_paie_dossier_id'),
    ('idx_periodes_paie_dossier_periode', 'ix_periodes_paie_dossier_periode'),
    ('idx_plan_paie_code', 'ix_plan_paie_code'),
    ('idx_plan_paie_pays', 'ix_plan_paie_pays'),
    ('idx_plan_paie_type', 'ix_plan_paie_type'),
    ('idx_postes_categorie', 'ix_postes_salaires_categorie_professionnelle'),
    ('idx_postes_secteur', 'ix_postes_salaires_secteur_id'),
    ('idx_prets_salaries_salarie', 'ix_prets_salaries_salarie_id'),
    ('idx_reclamations_bulletin', 'ix_reclamations_bulletin_id'),
    ('idx_reclamations_salarie', 'ix_reclamations_salarie_id'),
    ('idx_salaries_matricule', 'ix_salaries_matricule'),
    ('idx_salaries_nir', 'ix_salaries_numero_securite_sociale'),
    ('ix_salaries_mode_paiement', 'ix_salaries_mode_paiement_id'),
    ('idx_salaries_absences_salarie', 'ix_salaries_absences_salarie_id'),
    ('idx_salaries_contrats_info_salarie', 'ix_salaries_contrats_info_salarie_id'),
    ('idx_salaries_services_salarie', 'ix_salaries_services_salarie_id'),
    ('idx_suivi_formations_salarie', 'ix_suivi_formations_salarie_id'),
    ('idx_utilisateurs_cabinet_owner', 'ix_utilisateurs_cabinet_owner_id'),
    ('idx_utilisateurs_dossier', 'ix_utilisateurs_dossier_id'),
    ('idx_utilisateurs_role', 'ix_utilisateurs_role'),
    ('ux_utilisateurs_sous_domaine', 'ix_utilisateurs_sous_domaine'),
    ('idx_visites_medicales_salarie', 'ix_visites_medicales_salarie_id'),
]

#: Index redondants : la contrainte d'unicité de la colonne l'indexe déjà.
SUPPRESSIONS = [
    'idx_dossiers_code',
    'idx_password_reset_tokens_hash',
    'idx_utilisateurs_email',
    'idx_utilisateurs_supabase_uid',
    'idx_variables_code',
]

#: Index déclarés par les modèles et absents de la base : (nom, table, colonnes, unique).
CREATIONS = [
    ('ix_avantages_en_nature_contrat_id', 'avantages_en_nature', ['contrat_id'], False),
]

#: Horodatages (TimestampMixin) : obligatoires dans les modèles.
HORODATAGES = [
    ('absences', 'created_at'),
    ('absences', 'updated_at'),
    ('acces_dossiers', 'created_at'),
    ('acces_dossiers', 'updated_at'),
    ('archivages_documents', 'created_at'),
    ('archivages_documents', 'updated_at'),
    ('avantages_en_nature', 'created_at'),
    ('avantages_en_nature', 'updated_at'),
    ('bulletins_paies', 'created_at'),
    ('bulletins_paies', 'updated_at'),
    ('caisses_cotisations', 'created_at'),
    ('caisses_cotisations', 'updated_at'),
    ('constantes', 'date_creation'),
    ('constantes', 'date_modification'),
    ('contrats', 'created_at'),
    ('contrats', 'updated_at'),
    ('demandes_acomptes', 'created_at'),
    ('demandes_acomptes', 'updated_at'),
    ('demandes_conges', 'created_at'),
    ('demandes_conges', 'updated_at'),
    ('departements', 'created_at'),
    ('departements', 'updated_at'),
    ('dossiers', 'created_at'),
    ('dossiers', 'updated_at'),
    ('dsns', 'created_at'),
    ('dsns', 'updated_at'),
    ('entretiens_evaluations', 'created_at'),
    ('entretiens_evaluations', 'updated_at'),
    ('etablissements', 'created_at'),
    ('etablissements', 'updated_at'),
    ('heures_supplementaires', 'created_at'),
    ('heures_supplementaires', 'updated_at'),
    ('imports', 'created_at'),
    ('imports', 'updated_at'),
    ('net_entreprises', 'created_at'),
    ('net_entreprises', 'updated_at'),
    ('options', 'created_at'),
    ('options', 'updated_at'),
    ('password_reset_tokens', 'created_at'),
    ('periodes_paie', 'created_at'),
    ('periodes_paie', 'updated_at'),
    ('plan_paie', 'date_creation'),
    ('plan_paie', 'date_modification'),
    ('prets_salaries', 'created_at'),
    ('prets_salaries', 'updated_at'),
    ('primes', 'created_at'),
    ('primes', 'updated_at'),
    ('reclamations', 'created_at'),
    ('reclamations', 'updated_at'),
    ('salaries', 'created_at'),
    ('salaries', 'updated_at'),
    ('salaries_absences', 'created_at'),
    ('salaries_absences', 'updated_at'),
    ('salaries_contrats_info', 'created_at'),
    ('salaries_contrats_info', 'updated_at'),
    ('salaries_services', 'created_at'),
    ('salaries_services', 'updated_at'),
    ('soldes_tout_compte', 'created_at'),
    ('soldes_tout_compte', 'updated_at'),
    ('suivi_formations', 'created_at'),
    ('suivi_formations', 'updated_at'),
    ('utilisateurs', 'created_at'),
    ('utilisateurs', 'updated_at'),
    ('variables_reprise_dossier', 'created_at'),
    ('variables_reprise_dossier', 'updated_at'),
    ('visites_medicales', 'created_at'),
    ('visites_medicales', 'updated_at'),
]


def _index_existe(nom: str) -> bool:
    return op.get_bind().exec_driver_sql(
        "select 1 from pg_indexes where schemaname = current_schema() and indexname = %s", (nom,)
    ).first() is not None


def upgrade() -> None:
    for ancien, nouveau in RENOMMAGES:
        if _index_existe(ancien) and not _index_existe(nouveau):
            op.execute(f'ALTER INDEX "{ancien}" RENAME TO "{nouveau}"')
        elif _index_existe(ancien):
            op.execute(f'DROP INDEX "{ancien}"')
    for nom in SUPPRESSIONS:
        op.execute(f'DROP INDEX IF EXISTS "{nom}"')
    for nom, table, colonnes, unique in CREATIONS:
        cols = ", ".join(f'"{c}"' for c in colonnes)
        op.execute(f'CREATE {"UNIQUE " if unique else ""}INDEX IF NOT EXISTS "{nom}" ON "{table}" ({cols})')
    for table, colonne in HORODATAGES:
        op.execute(f'UPDATE "{table}" SET "{colonne}" = now() WHERE "{colonne}" IS NULL')
        op.execute(f'ALTER TABLE "{table}" ALTER COLUMN "{colonne}" SET NOT NULL')


def downgrade() -> None:
    for table, colonne in HORODATAGES:
        op.execute(f'ALTER TABLE "{table}" ALTER COLUMN "{colonne}" DROP NOT NULL')
    for nom, _table, _colonnes, _unique in CREATIONS:
        op.execute(f'DROP INDEX IF EXISTS "{nom}"')
    for ancien, nouveau in RENOMMAGES:
        if _index_existe(nouveau):
            op.execute(f'ALTER INDEX "{nouveau}" RENAME TO "{ancien}"')
