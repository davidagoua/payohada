"""Commentaires des tables et colonnes PostgreSQL.

Ils documentent le schéma dans la base elle-même (\\d+ dans psql). Ils sont
portés ici, et non dans chaque `Column`, pour garder les modèles lisibles ;
`appliquer` les rattache aux métadonnées, ce qui permet à Alembic de les créer
et de vérifier qu'ils sont à jour (`alembic check`).
"""
from sqlalchemy import MetaData

TABLES: dict[str, str] = {
    'acces_dossiers': 'Sociétés confiées à un gestionnaire de paie (rôle gestionnaire_paie)',
    'avantages_en_nature': 'Avantages en nature par salarié et par mois (barème DGI du 08/07/2024)',
    'constantes': 'Table des constantes de paie par pays',
    'demandes_acomptes': "Demandes d'acompte, retenues sur le bulletin du mois après validation",
    'demandes_conges': 'Demandes de congés : en_attente | validee | refusee (validation = entreprise)',
    'imports': "Jobs d'import Excel/CSV (établissements, salariés, contrats)",
    'modes_paiement': "Modes de versement des salaires, gérés par l'administrateur plateforme",
    'password_reset_tokens': 'Jetons de réinitialisation de mot de passe (usage unique, hachés, périssables)',
    'plan_paie': 'Plan comptable des postes de paie par pays',
}

COLONNES: dict[str, dict[str, str]] = {
    'avantages_en_nature': {
        'vehicule_type': 'fonction_service | transport_collectif_couts_reels | transport_collectif_forfait | autre_taxable',
        'valeur_reelle_hors_vehicule_cnps': "Valeur réelle pour l'assiette CNPS, distincte de l'évaluation fiscale",
    },
    'constantes': {
        'id': 'Identifiant unique de la constante',
        'code': 'Code unique de la constante (ex: SMIG, TAUX_AV)',
        'description': 'Description détaillée de la constante',
        'montant': 'Valeur numérique de la constante',
        'unite': 'Unité de mesure (ex: FCFA, %, heures)',
        'pays': "Pays de référence (ex: CI pour Côte d'Ivoire)",
        'est_actif': 'Indique si la constante est active ou non',
        'date_creation': "Date de création de l'enregistrement",
        'date_modification': 'Date de dernière modification',
    },
    'contrats': {
        'smhc_mensuel': 'Salaire minimum conventionnel mensuel de la catégorie (gratification, frais funéraires)',
    },
    'demandes_conges': {
        'absence_id': 'Absence créée à la validation, celle que consomme le calcul du bulletin',
    },
    'departs_salaries': {
        'motif_fin_contrat': 'licenciement | retraite | deces | fin_cdd | demission | rupture',
        'sous_motif_fin_cdd': 'terme_normal_sans_cdi | refus_cdi_equivalent | rupture_initiative_salarie | faute_lourde | cdi_conclu',
        'conditions_retraite_remplies': "Ouvre le droit à l'indemnité de décès sans condition d'ancienneté",
    },
    'dossiers': {
        'rccm': 'Numéro RCCM de la société (identifiant ivoirien, remplace le SIRET)',
        'jour_virement': 'Jour du mois (1-31) où les salaires sont virés, récurrent',
        'logo': "Logo de l'entreprise (PNG, JPEG ou WebP) ; format dans logo_type",
    },
    'etablissements': {
        'dfe_regime_imposition': "RNI | RSI | IM | TEE (régime d'imposition porté par le DFE)",
        'dfe_obligations_fiscales': 'Obligations fiscales cochées sur le DFE, séparées par des virgules',
    },
    'horaires': {
        'horaire_travail': 'Heures mensuelles légales (173.33 pour 40 h/semaine)',
        'horaire_hebdo': "Heures hebdomadaires légales (40 h en Côte d'Ivoire)",
    },
    'password_reset_tokens': {
        'token_hash': "Condensat SHA-256 du jeton ; le jeton en clair n'est jamais stocké",
        'used_at': "Renseigné lors de la consommation : un jeton ne sert qu'une fois",
    },
    'plan_paie': {
        'id': 'Identifiant unique du poste de paie',
        'type': 'Type de poste (B=Brut, I=Impôt/Cotisation, NS=Non-Salarial, C=Charge patronale, A=Avantage)',
        'code': 'Code du poste de paie (ex: 1001, 4011)',
        'libelle': 'Libellé du poste de paie (ex: Salaire de base)',
        'mode_calcul': 'Mode de calcul (Auto, Sémi-auto, Manuel)',
        'sens': 'Sens du poste (Gain, Retenue)',
        'masque_si_nul': 'Masquer le poste si le montant est nul',
        'imprimable': 'Poste imprimable sur le bulletin de paie',
        'compte_debit': 'Compte comptable de débit (ex: 661200)',
        'compte_credit': 'Compte comptable de crédit (ex: 447210)',
        'pays': "Pays de référence (ex: CI pour Côte d'Ivoire)",
        'est_actif': 'Indique si le poste est actif ou non',
        'date_creation': "Date de création de l'enregistrement",
        'date_modification': 'Date de dernière modification',
    },
    'soldes_tout_compte': {
        'indemnite_fin_cdd': 'Indemnité de fin de CDD : 3 % du brut du contrat (art. 15.8)',
        'indemnite_deces': 'Indemnité de décès versée aux ayants droit (décret n° 2017-210)',
        'frais_funeraires': 'Participation aux frais funéraires : 3, 4 ou 6 × le SMHC mensuel',
        'gratification': "Gratification annuelle / prime de fin d'année (art. 53)",
        'detail_calcul': 'Détail JSON du calcul : traçabilité des montants et des paramètres',
    },
    'utilisateurs': {
        'must_change_password': 'Le mot de passe provisoire doit être remplacé à la première connexion',
        'cabinet_owner_id': 'Propriétaire du cabinet pour un membre ; NULL pour le propriétaire',
        'cabinet_suspendu': 'Cabinet suspendu par la plateforme : connexion et API bloquées pour tous ses membres',
        'type_cabinet': 'cabinet : plusieurs sociétés ; entreprise : une seule société, créée avec le compte',
    },
}


def appliquer(metadata: MetaData) -> None:
    for table, commentaire in TABLES.items():
        metadata.tables[table].comment = commentaire
    for table, colonnes in COLONNES.items():
        for colonne, commentaire in colonnes.items():
            metadata.tables[table].c[colonne].comment = commentaire
