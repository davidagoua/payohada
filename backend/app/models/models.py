"""
Modèles de base de données inspirés de l'API OpenPaye.
Architecture : Dossier > Etablissement > Salarié > Contrat > (Bulletins, Absences, HS, Primes...)
"""

from sqlalchemy import (
    Column, Integer, String, Boolean, Float, DateTime,
    ForeignKey, Text, Enum, UniqueConstraint, Index, Numeric,
    Date, Table, LargeBinary, JSON
)
from sqlalchemy.orm import deferred, object_session, relationship
from sqlalchemy.sql import func

#: Montants en FCFA : décimal exact au centime en base (plus d'erreurs
#: d'arrondi binaire dans les sommes), lus en `float` côté Python, comme le
#: moteur de paie les manipule (asdecimal=False).
Montant = Numeric(14, 2, asdecimal=False)
#: Colonnes mixtes (montant ou quantité : heures, jours) et taux horaire :
#: 4 décimales.
MontantPrecis = Numeric(16, 4, asdecimal=False)
from app.database import Base
import calendar
import enum
from datetime import date


# ─────────────────────────────────────────
#  ENUMS
# ─────────────────────────────────────────

class TypeSalaireEnum(str, enum.Enum):
    MENSUEL = "Mensuel"
    HORAIRE = "Horaire"


class TypeCotisationEnum(str, enum.Enum):
    RETRAITE_COMPLEMENTAIRE = "retraite_complementaire"
    PREVOYANCE = "prevoyance"
    MUTUELLE = "mutuelle"
    URSSAF = "urssaf"
    POLE_EMPLOI = "pole_emploi"
    AUTRE = "autre"


class StatutContratEnum(str, enum.Enum):
    ACTIF = "actif"
    SUSPENDU = "suspendu"
    TERMINE = "termine"


# ─────────────────────────────────────────
#  MIXIN TIMESTAMPS
# ─────────────────────────────────────────

class TimestampMixin:
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)


# ─────────────────────────────────────────
#  UTILISATEURS (multi-tenant)
# ─────────────────────────────────────────

class Utilisateur(TimestampMixin, Base):
    __tablename__ = "utilisateurs"

    id = Column(Integer, primary_key=True)
    email = Column(String(150), unique=True, nullable=False)
    nom = Column(String(100), nullable=True)
    prenom = Column(String(100), nullable=True)
    hashed_password = Column(String(255), nullable=True)
    supabase_uid = Column(String(255), unique=True, nullable=False)
    is_active = Column(Boolean, default=True)
    #: Passe à True lorsque le mot de passe a été généré par un tiers (compte
    #: créé par le cabinet) : l'utilisateur doit le remplacer à la 1re connexion.
    must_change_password = Column(Boolean, default=False, nullable=False, server_default="false")
    role = Column(String(20), default="cabinet", nullable=False, index=True) # "cabinet", "client", "salarie"
    dossier_id = Column(Integer, ForeignKey("dossiers.id", ondelete="SET NULL"), nullable=True, index=True)
    salarie_id = Column(Integer, ForeignKey("salaries.id", ondelete="CASCADE"), nullable=True)
    # Informations du cabinet (pour le rôle "cabinet")
    cabinet_nom = Column(String(200), nullable=True)
    cabinet_telephone = Column(String(30), nullable=True)
    cabinet_ville = Column(String(100), nullable=True)
    #: Propriétaire du cabinet pour un membre (gestionnaire ou co-administrateur).
    #: `NULL` pour le propriétaire lui-même et pour les autres rôles.
    cabinet_owner_id = Column(
        Integer, ForeignKey("utilisateurs.id", ondelete="SET NULL"), nullable=True,
        index=True,
    )
    #: Le cabinet est suspendu : aucun membre ne peut se connecter ni utiliser
    #: l'API. Porté par le propriétaire.
    cabinet_suspendu = Column(Boolean, default=False, nullable=False)
    #: `cabinet` (plusieurs sociétés) ou `entreprise` (une seule société, créée
    #: avec le compte). Porté par le propriétaire ; les membres en héritent.
    type_cabinet = Column(String(20), default="cabinet", nullable=False, server_default="cabinet")

    # Relations
    dossiers = relationship("Dossier", back_populates="proprietaire", foreign_keys="[Dossier.utilisateur_id]")
    dossier_client = relationship("Dossier", foreign_keys=[dossier_id], backref="comptes_clients")
    salarie = relationship("Salarie", back_populates="utilisateur", uselist=False)



# ─────────────────────────────────────────
#  PÉRIODES DE PAIE & TRANSMISSION VARIABLES
# ─────────────────────────────────────────

class PeriodePaie(TimestampMixin, Base):
    """
    Suivi du statut de la paie pour un dossier et un mois donné :
    - 'saisie_en_cours' : l'entreprise cliente saisit ses variables (heures sup, congés, absences, primes).
    - 'transmis' : l'entreprise a validé et transmis sa saisie au cabinet.
    - 'calcule' : le cabinet a calculé les bulletins pour ce mois.
    - 'valide' : la période est validée et clôturée.
    """
    __tablename__ = "periodes_paie"

    id = Column(Integer, primary_key=True)
    dossier_id = Column(Integer, ForeignKey("dossiers.id", ondelete="CASCADE"), nullable=False, index=True)
    mois = Column(Integer, nullable=False) # 1-12
    annee = Column(String(4), nullable=False)
    statut = Column(String(50), default="saisie_en_cours")
    date_transmission = Column(DateTime(timezone=True), nullable=True)
    transmis_par_id = Column(Integer, ForeignKey("utilisateurs.id", ondelete="SET NULL"), nullable=True)
    notes_client = Column(Text, nullable=True)
    notes_cabinet = Column(Text, nullable=True)

    # Relations
    dossier = relationship("Dossier", backref="periodes_paie")
    transmis_par = relationship("Utilisateur", foreign_keys=[transmis_par_id])

    __table_args__ = (
        UniqueConstraint("dossier_id", "annee", "mois", name="uk_periodes_paie_dossier_periode"),
        Index("ix_periodes_paie_dossier_periode", "dossier_id", "annee", "mois"),
    )




# ─────────────────────────────────────────
#  SECTEURS & GRILLES DE POSTES
# ─────────────────────────────────────────

#: Modes de paiement acceptés par un établissement (référentiel plateforme).
etablissements_modes_paiement = Table(
    "etablissements_modes_paiement",
    Base.metadata,
    Column("etablissement_id", Integer, ForeignKey("etablissements.id", ondelete="CASCADE"), primary_key=True),
    Column("mode_paiement_id", Integer, ForeignKey("modes_paiement.id"), index=True, primary_key=True),
)


class ModePaiement(TimestampMixin, Base):
    """Mode de versement du salaire (virement, mobile money, espèces…).

    Référentiel géré par l'administrateur plateforme. Chaque établissement
    choisit ceux qu'il accepte ; chaque salarié est payé par l'un d'eux.
    """
    __tablename__ = "modes_paiement"

    id = Column(Integer, primary_key=True)
    code = Column(String(30), nullable=False, unique=True)
    libelle = Column(String(100), nullable=False)
    description = Column(String(255))
    est_actif = Column(Boolean, default=True, nullable=False)
    ordre = Column(Integer, default=0, nullable=False)


class Secteur(Base):
    __tablename__ = "secteurs"

    id = Column(Integer, primary_key=True)
    nom = Column(String(255), nullable=False, unique=True)


class PosteSalaire(Base):
    __tablename__ = "postes_salaires"

    id = Column(Integer, primary_key=True)
    secteur_id = Column(Integer, ForeignKey("secteurs.id", ondelete="CASCADE"), nullable=False, index=True)
    categorie_professionnelle = Column(String(100), nullable=False, index=True)
    echelon_categorie = Column(String(100), nullable=False)
    salaire_mensuel_fcfa = Column(Integer, nullable=True)
    taux_horaire_fcfa = Column(Numeric(6, 2), nullable=True)
    details_poste = Column(Text, nullable=True)

    secteur = relationship("Secteur")


# ─────────────────────────────────────────
#  DOSSIER (entité cliente / entreprise)
# ─────────────────────────────────────────

class Dossier(TimestampMixin, Base):
    """
    Un dossier représente une entreprise cliente.
    Un gestionnaire de paie peut gérer plusieurs dossiers.
    """
    __tablename__ = "dossiers"

    id = Column(Integer, primary_key=True)
    code = Column(String(10), unique=True, nullable=False)
    # L'index sur `siret` est déclaré explicitement dans __table_args__ ;
    # ne pas ajouter index=True ici (cela produisait deux DDL du même nom et
    # faisait échouer Base.metadata.create_all sur une base vierge).
    siret = Column(String(255))
    #: Identifiant ivoirien de la société, saisi à la création (le SIRET reste
    #: en base pour les dossiers anciens, mais n'est plus proposé à la saisie).
    rccm = Column(String(100))
    #: Jour du mois où les salaires sont virés (1-31), récurrent.
    jour_virement = Column(Integer)
    nom_dossier = Column(String(50), nullable=False)
    adresse_email = Column(String(150))
    telephone = Column(String(15))
    nom_contact = Column(String(100))
    qualite = Column(Integer)         # Code qualité du contact
    annee = Column(String(4))         # Année courante de gestion
    pays = Column(String(100), default="Côte d'Ivoire")
    #: Logo de l'entreprise, stocké en base : le disque des conteneurs est
    #: effacé à chaque déploiement. Chargé à la demande (`deferred`) pour ne
    #: pas alourdir les listes de dossiers.
    logo = deferred(Column(LargeBinary, nullable=True))
    logo_type = Column(String(50), nullable=True)

    # Clé étrangère vers le propriétaire/gestionnaire
    utilisateur_id = Column(Integer, ForeignKey("utilisateurs.id", ondelete="CASCADE"), nullable=False)

    # Relations
    @property
    def a_logo(self) -> bool:
        return bool(self.logo_type)

    proprietaire = relationship("Utilisateur", back_populates="dossiers", foreign_keys=[utilisateur_id])
    etablissements = relationship("Etablissement", back_populates="dossier", cascade="all, delete-orphan")
    net_entreprise = relationship("NetEntreprise", back_populates="dossier", uselist=False)
    departements = relationship("Departement", back_populates="dossier", cascade="all, delete-orphan")

    __table_args__ = (
        Index("ix_dossiers_siret", "siret"),
        Index("ix_dossiers_rccm", "rccm"),
    )


# ─────────────────────────────────────────
#  NET ENTREPRISE (déclaration DSN)
# ─────────────────────────────────────────

class NetEntreprise(TimestampMixin, Base):
    __tablename__ = "net_entreprises"

    id = Column(Integer, primary_key=True)
    dossier_id = Column(Integer, ForeignKey("dossiers.id", ondelete="CASCADE"), nullable=False, unique=True)
    parametrage_domaine = Column(Boolean, default=False)
    nom = Column(String(100), nullable=False)
    prenom = Column(String(100), nullable=False)
    siret = Column(String(14), nullable=False)
    civilite = Column(String(10))        # M., MME
    email = Column(String(150))
    telephone = Column(String(15))

    # Relations
    dossier = relationship("Dossier", back_populates="net_entreprise")


# ─────────────────────────────────────────
#  ETABLISSEMENT
# ─────────────────────────────────────────

class AdresseEtablissement(Base):
    """Adresse physique d'un établissement (table embarquée via FK)."""
    __tablename__ = "adresses_etablissements"

    id = Column(Integer, primary_key=True)
    etablissement_id = Column(Integer, ForeignKey("etablissements.id", ondelete="CASCADE"), unique=True, nullable=False)
    adresse_postale = Column(String(200))
    adresse_postale2 = Column(String(200))
    complement_adresse = Column(String(200))
    code_postal = Column(String(10))
    ville = Column(String(100))
    code_insee = Column(String(10))
    code_distribution_etranger = Column(String(20))
    pays = Column(String(100), default="France")

    etablissement = relationship("Etablissement", back_populates="adresse")


class GestionCongesPayes(Base):
    __tablename__ = "gestion_conges_payes"

    id = Column(Integer, primary_key=True)
    etablissement_id = Column(Integer, ForeignKey("etablissements.id", ondelete="CASCADE"), unique=True, nullable=False)
    mois_cloture_droits_cp = Column(Integer, default=5)   # Mai par défaut
    report_automatique = Column(Boolean, default=True)
    gestion_absences_heures_bulletins = Column(Boolean, default=True)
    decompte_conges_payes = Column(String(50))             # ex: "ouvrables", "ouvres"
    valorisation_conges_payes = Column(String(50))         # ex: "maintien", "1/10"
    bloquer_gestion_cp = Column(Boolean, default=False)
    affilie_caisse_conges_payes = Column(Boolean, default=False)

    etablissement = relationship("Etablissement", back_populates="gestion_conges")


class BanqueEtablissement(Base):
    __tablename__ = "banques_etablissements"

    id = Column(Integer, primary_key=True)
    etablissement_id = Column(Integer, ForeignKey("etablissements.id", ondelete="CASCADE"), unique=True, nullable=False)
    virement = Column(Boolean, default=False)
    code_bic = Column(String(11))
    iban = Column(String(34))

    etablissement = relationship("Etablissement", back_populates="banque")


class Etablissement(TimestampMixin, Base):
    __tablename__ = "etablissements"

    id = Column(Integer, primary_key=True)
    dossier_id = Column(Integer, ForeignKey("dossiers.id", ondelete="CASCADE"), nullable=False)
    code = Column(String(15), nullable=False)
    raison_sociale = Column(String(200), nullable=False)
    etablissement_principal = Column(Boolean, default=False)
    siret = Column(String(14), index=True)
    forme_juridique = Column(Integer)        # Code forme juridique
    civilite = Column(String(10))
    activite = Column(String(200))
    ape = Column(String(5))                  # Code APE (5 caractères)
    libelle_ape = Column(String(200))
    ccn = Column(Integer)                    # Convention collective 1
    ccn2 = Column(Integer)
    ccn3 = Column(Integer)
    ccn4 = Column(Integer)
    ccn5 = Column(Integer)
    avenant = Column(Boolean, default=False)
    numero_cotisant = Column(String(18))
    date_radiation = Column(DateTime(timezone=True))
    code_risque_at = Column(String(20))
    taux_at = Column(Float, default=0.0)
    is_taux_versement_transport = Column(Boolean, default=False)
    taux_versement_transport = Column(Float, default=0.0)

    # Champs CNPS
    cnps_matricule = Column(String(50))
    cnps_code_activite = Column(String(50))
    cnps_code_agence = Column(String(50))
    cnps_code_etablissement = Column(String(50))
    cnps_agence_rattachement = Column(String(150))
    cnps_periodicite_paiement = Column(String(50))
    cmu_periodicite_paiement = Column(String(50))

    # Champs DGI
    dgi_compte_contribuable = Column(String(50))
    dgi_centre_impots = Column(String(150))
    dgi_periodicite_declaration = Column(String(50))
    dgi_regime_fiscal = Column(String(150))

    # Champs DFE (Document Fiscal d'Entreprise, liasse DGI)
    dfe_code_cdi = Column(String(10))
    dfe_code_activite = Column(String(20))
    dfe_regime_imposition = Column(String(20))       # RNI | RSI | IM | TEE
    dfe_est_employeur = Column(Boolean, default=False)
    #: Obligations fiscales cochées, séparées par des virgules (comme `tags`).
    dfe_obligations_fiscales = Column(Text)

    secteur_id = Column(Integer, ForeignKey("secteurs.id", ondelete="SET NULL"), nullable=True)

    # Nouveaux champs d'identification et d'adresse
    sigle = Column(String(50))
    numero_rccm = Column(String(100))
    date_creation = Column(Date)
    
    adresse_pays = Column(String(100), default="COTE D'IVOIRE")
    adresse_commune = Column(String(100))
    adresse_quartier = Column(String(100))
    adresse_rue = Column(String(150))
    adresse_ilot = Column(String(50))
    adresse_lot = Column(String(50))
    adresse_localisation = Column(Text)
    
    adresse_postale = Column(String(255))
    telephone = Column(String(100))
    fax = Column(String(50))
    email = Column(String(150))
    site_web = Column(String(255))
    
    adresse_bulletin_paie = Column(Text)
    
    mode_decompte_anciennete = Column(String(100), default="Date anniversaire de la date d'entrée")
    conges_periode_reference_mois = Column(Integer, default=12)
    conges_mode_gestion_solde = Column(String(50), default="Jours calendaires")
    
    matricule_generation_auto = Column(Boolean, default=True)
    matricule_prefixe = Column(String(20))
    matricule_suffixe = Column(String(20))
    matricule_numero_sequentiel = Column(String(20), default="001")

    # Relations
    dossier = relationship("Dossier", back_populates="etablissements")
    secteur = relationship("Secteur")
    adresse = relationship("AdresseEtablissement", back_populates="etablissement", uselist=False, cascade="all, delete-orphan")
    banque = relationship("BanqueEtablissement", back_populates="etablissement", uselist=False, cascade="all, delete-orphan")
    gestion_conges = relationship("GestionCongesPayes", back_populates="etablissement", uselist=False, cascade="all, delete-orphan")
    salaries = relationship("Salarie", back_populates="etablissement")
    caisses_cotisations = relationship("CaisseCotisation", back_populates="etablissement", cascade="all, delete-orphan")
    modes_paiement = relationship(
        "ModePaiement",
        secondary=etablissements_modes_paiement,
        order_by="(ModePaiement.ordre, ModePaiement.libelle)",
    )

    __table_args__ = (
        UniqueConstraint("dossier_id", "code", name="uq_etablissement_dossier_code"),
    )


# ─────────────────────────────────────────
#  CAISSE DE COTISATIONS
# ─────────────────────────────────────────

class CaisseCotisation(TimestampMixin, Base):
    __tablename__ = "caisses_cotisations"

    id = Column(Integer, primary_key=True)
    etablissement_id = Column(Integer, ForeignKey("etablissements.id", ondelete="CASCADE"))
    nom_caisse = Column(String(200))
    code_dsn = Column(String(50))
    adresse_caisse = Column(Text)
    type_cotisation = Column(String(50), nullable=False)
    exclus_de_calcul_dsn = Column(Boolean, default=False)
    numero_affiliation = Column(String(20))
    type_paiement = Column(String(50))
    periodicite_paiement = Column(String(50))
    date_paiement = Column(String(20))
    iban = Column(String(34))
    bic = Column(String(11))

    # Relations
    etablissement = relationship("Etablissement", back_populates="caisses_cotisations")


# ─────────────────────────────────────────
#  SALARIÉ
# ─────────────────────────────────────────

class Salarie(TimestampMixin, Base):
    __tablename__ = "salaries"

    id = Column(Integer, primary_key=True)
    etablissement_id = Column(Integer, ForeignKey("etablissements.id", ondelete="CASCADE"), nullable=False)
    matricule = Column(String(50), nullable=False, index=True)
    nom = Column(String(100), nullable=False)
    prenom = Column(String(100), nullable=False)
    nom_usage = Column(String(100))
    civilite = Column(String(10))           # M., MME
    date_naissance = Column(DateTime(timezone=True))
    lieu_naissance = Column(String(100))
    departement_naissance = Column(String(5))
    pays_naissance = Column(String(100))
    nationalite = Column(String(100))
    numero_securite_sociale = Column(String(15), index=True)
    adresse = Column(String(200))
    adresse2 = Column(String(200))
    code_postal = Column(String(10))
    ville = Column(String(100))
    pays = Column(String(100), default="France")
    email = Column(String(150))
    telephone = Column(String(15))
    iban = Column(String(34))
    bic = Column(String(11))
    #: Mode de versement du salaire, parmi ceux acceptés par l'établissement.
    mode_paiement_id = Column(Integer, ForeignKey("modes_paiement.id", ondelete="SET NULL"), nullable=True, index=True)
    is_active = Column(Boolean, default=True)
    expatrie = Column(Boolean, default=False)
    situation_matrimoniale = Column(String(50), nullable=True)
    enfants_charge = Column(Integer, default=0, nullable=True)

    # Relations
    etablissement = relationship("Etablissement", back_populates="salaries")
    mode_paiement = relationship("ModePaiement")
    contrats = relationship("Contrat", back_populates="salarie", cascade="all, delete-orphan")
    utilisateur = relationship("Utilisateur", back_populates="salarie", uselist=False, cascade="all, delete-orphan")
    reclamations = relationship("Reclamation", back_populates="salarie", cascade="all, delete-orphan")
    entretiens = relationship("EntretienEvaluation", back_populates="salarie", cascade="all, delete-orphan")
    visites_medicales = relationship("VisiteMedicale", back_populates="salarie", cascade="all, delete-orphan")
    formations = relationship("SuiviFormation", back_populates="salarie", cascade="all, delete-orphan")
    absences_hr = relationship("SalarieAbsence", back_populates="salarie", cascade="all, delete-orphan")
    prets = relationship("PretSalarie", back_populates="salarie", cascade="all, delete-orphan")
    contrats_hr = relationship("SalarieContratInfo", back_populates="salarie", cascade="all, delete-orphan")
    services = relationship("SalarieService", back_populates="salarie", cascade="all, delete-orphan")
    archivages = relationship("ArchivageDocument", back_populates="salarie", cascade="all, delete-orphan")

    __table_args__ = (
        UniqueConstraint("etablissement_id", "matricule", name="uq_salarie_etablissement_matricule"),
    )


# ─────────────────────────────────────────
#  CONTRAT
# ─────────────────────────────────────────

class JoursHebdomadaires(Base):
    __tablename__ = "jours_hebdomadaires"

    id = Column(Integer, primary_key=True)
    contrat_id = Column(Integer, ForeignKey("contrats.id", ondelete="CASCADE"), unique=True, nullable=False)
    jours_hebdo = Column(Float, default=5.0)
    jour_lundi = Column(Float, default=1.0)
    jour_mardi = Column(Float, default=1.0)
    jour_mercredi = Column(Float, default=1.0)
    jour_jeudi = Column(Float, default=1.0)
    jour_vendredi = Column(Float, default=1.0)
    jour_samedi = Column(Float, default=0.0)
    jour_dimanche = Column(Float, default=0.0)

    contrat = relationship("Contrat", back_populates="jours_hebdomadaires")


class Horaires(Base):
    __tablename__ = "horaires"

    id = Column(Integer, primary_key=True)
    contrat_id = Column(Integer, ForeignKey("contrats.id", ondelete="CASCADE"), unique=True, nullable=False)
    # Défauts alignés sur le droit du travail ivoirien / UEMOA :
    # 40 heures par semaine, soit 173,33 heures par mois.
    horaire_travail = Column(Float, default=173.33)   # heures/mois légal
    horaire_hebdo = Column(Float, default=40.0)
    horaire_lundi = Column(Float, default=7.0)
    horaire_mardi = Column(Float, default=7.0)
    horaire_mercredi = Column(Float, default=7.0)
    horaire_jeudi = Column(Float, default=7.0)
    horaire_vendredi = Column(Float, default=7.0)
    horaire_samedi = Column(Float, default=0.0)
    horaire_dimanche = Column(Float, default=0.0)

    contrat = relationship("Contrat", back_populates="horaires")


class DepartSalarie(Base):
    """Informations de sortie/départ d'un salarié."""
    __tablename__ = "departs_salaries"

    id = Column(Integer, primary_key=True)
    contrat_id = Column(Integer, ForeignKey("contrats.id", ondelete="CASCADE"), unique=True, nullable=False)
    date_sortie = Column(String(20))
    bulletin_post_contrat = Column(Boolean, default=False)
    bulletin_post_contrat_du = Column(String(20))
    bulletin_post_contrat_au = Column(String(20))
    motif_sortie = Column(Integer)          # Code motif de sortie
    #: Motif normalisé utilisé par les calculateurs (licenciement, retraite,
    #: deces, fin_cdd, demission, rupture) : pilote les règles d'éligibilité.
    motif_fin_contrat = Column(String(40), nullable=True)
    #: Sous-motif de fin de CDD (art. 15.8) : terme_normal_sans_cdi,
    #: refus_cdi_equivalent, rupture_initiative_salarie, faute_lourde, cdi_conclu.
    sous_motif_fin_cdd = Column(String(40), nullable=True)
    #: Conditions de départ à la retraite remplies : ouvre le droit à
    #: l'indemnité de décès sans condition d'ancienneté.
    conditions_retraite_remplies = Column(Boolean, default=False)
    date_notification_rupture = Column(String(20))
    date_notification_signature = Column(String(20))
    date_engagement_procedure = Column(String(20))
    maintien_affiliation = Column(Boolean, default=False)
    transaction_en_cours = Column(Boolean, default=False)
    dernier_jour_travaille = Column(String(20))
    statut_particulier = Column(Integer)
    # Préavis 1
    type_paiement_preavis01 = Column(Integer)
    preavis_de01 = Column(String(20))
    preavis_au01 = Column(String(20))
    # Préavis 2
    type_paiement_preavis02 = Column(Integer)
    preavis_de02 = Column(String(20))
    preavis_au02 = Column(String(20))
    # Préavis 3
    type_paiement_preavis03 = Column(Integer)
    preavis_de03 = Column(String(20))
    preavis_au03 = Column(String(20))

    contrat = relationship("Contrat", back_populates="depart_salarie")


class MoisAExclure(Base):
    """Mois à exclure du calcul de paie pour un contrat."""
    __tablename__ = "mois_a_exclure"

    id = Column(Integer, primary_key=True)
    contrat_id = Column(Integer, ForeignKey("contrats.id", ondelete="CASCADE"), unique=True, nullable=False)
    exclure_janvier = Column(Boolean, default=False)
    exclure_fevrier = Column(Boolean, default=False)
    exclure_mars = Column(Boolean, default=False)
    exclure_avril = Column(Boolean, default=False)
    exclure_mai = Column(Boolean, default=False)
    exclure_juin = Column(Boolean, default=False)
    exclure_juillet = Column(Boolean, default=False)
    exclure_aout = Column(Boolean, default=False)
    exclure_septembre = Column(Boolean, default=False)
    exclure_octobre = Column(Boolean, default=False)
    exclure_novembre = Column(Boolean, default=False)
    exclure_decembre = Column(Boolean, default=False)

    contrat = relationship("Contrat", back_populates="mois_a_exclure")


class Contrat(TimestampMixin, Base):
    __tablename__ = "contrats"

    id = Column(Integer, primary_key=True)
    dossier_id = Column(Integer, ForeignKey("dossiers.id", ondelete="CASCADE"), nullable=False)
    salarie_id = Column(Integer, ForeignKey("salaries.id", ondelete="CASCADE"), nullable=False)
    etablissement_id = Column(Integer, ForeignKey("etablissements.id"), nullable=False)

    # Identifiants métiers
    code_etablissement = Column(String(15), nullable=False)
    matricule_salarie = Column(String(50), nullable=False)
    numero_contrat = Column(String(50), nullable=False)
    ancien_numero_contrat_dsn = Column(String(50))

    # Classification
    emploi_conventionnel = Column(Integer)
    ccn = Column(Integer)
    idcc = Column(Integer)
    emploi = Column(String(200))
    type_contrat_travail = Column(Integer, nullable=False)   # CDI=10, CDD=29, etc.
    type_contrat_temps_partiel = Column(Integer)
    statut_professionnel = Column(Integer, nullable=False)
    regime_retraite = Column(Integer)
    cas_particuliers = Column(Integer)

    # Rémunération
    salaire_mensuel = Column(Montant, default=0.0)
    salaire_horaire = Column(MontantPrecis, default=0.0)
    type_salaire = Column(String(10), default="Mensuel")   # Mensuel | Horaire
    nbr_heures_travail_mensuel_majorees = Column(Float, default=0.0)

    # Dates
    date_debut_contrat = Column(String(20))
    date_fin_previsionnelle_contrat = Column(String(20))
    date_anciennete = Column(String(20))

    # Options
    salarie_temps_partiel = Column(Boolean, default=False)
    forfait_jour = Column(Boolean, default=False)
    ne_pas_calculer_premier_bulletin = Column(Boolean, default=False)
    nbr_jour_annuels_prevus = Column(Float, default=218.0)
    tags = Column(Text)             # Séparé par ","
    statut = Column(String(20), default="actif")
    unite_temps = Column(String(10), default="Heures")
    sursalaire = Column(Montant, default=0.0)
    indemnite_transport = Column(Montant, default=0.0)
    dotation_telephonique = Column(Montant, default=0.0)
    mode_calcul = Column(String(10), default="brut")
    poste_salaire_id = Column(Integer, ForeignKey("postes_salaires.id", ondelete="SET NULL"), nullable=True)
    #: Salaire minimum conventionnel mensuel de la catégorie. Sert de base à la
    #: gratification annuelle (art. 53) et aux frais funéraires. Laisser à 0
    #: pour utiliser la grille du poste de salaire rattaché.
    smhc_mensuel = Column(Montant, default=0.0)
    #: Type de salarié déclaré à la CNPS : M (mensuel), J (journalier) ou
    #: H (horaire). Vide : déduit du type de salaire (`type_salarie_cnps`).
    cnps_type_salarie = Column(String(1), nullable=True)
    #: Branches cotisées : 1 retraite, 2 accidents du travail et maladies
    #: professionnelles, 3 prestations familiales et assurance maternité.
    cnps_branches = Column(String(3), default="123", nullable=False, server_default="123")

    # Relations
    dossier = relationship("Dossier")
    poste_salaire = relationship("PosteSalaire")

    @property
    def type_salarie_cnps(self) -> str:
        """Type de salarié déclaré : choisi sur le contrat, sinon déduit du salaire."""
        if self.cnps_type_salarie:
            return self.cnps_type_salarie
        return "M" if (self.type_salaire or "Mensuel") == "Mensuel" else "H"

    @property
    def smhc_reference(self) -> float | None:
        """Salaire minimum de la catégorie retenu : celui du contrat, sinon la grille du poste."""
        if self.smhc_mensuel and self.smhc_mensuel > 0:
            return float(self.smhc_mensuel)
        poste = self.poste_salaire
        if poste is not None and poste.salaire_mensuel_fcfa:
            return float(poste.salaire_mensuel_fcfa)
        return None
    salarie = relationship("Salarie", back_populates="contrats")
    etablissement = relationship("Etablissement")
    jours_hebdomadaires = relationship("JoursHebdomadaires", back_populates="contrat", uselist=False, cascade="all, delete-orphan")
    horaires = relationship("Horaires", back_populates="contrat", uselist=False, cascade="all, delete-orphan")
    depart_salarie = relationship("DepartSalarie", back_populates="contrat", uselist=False, cascade="all, delete-orphan")
    mois_a_exclure = relationship("MoisAExclure", back_populates="contrat", uselist=False, cascade="all, delete-orphan")
    absences = relationship("Absence", back_populates="contrat", cascade="all, delete-orphan")
    heures_supplementaires = relationship("HeureSupplementaire", back_populates="contrat", cascade="all, delete-orphan")
    primes = relationship("Prime", back_populates="contrat", cascade="all, delete-orphan")
    options = relationship("Option", back_populates="contrat", cascade="all, delete-orphan")
    bulletins_paies = relationship("BulletinPaie", back_populates="contrat", cascade="all, delete-orphan")
    variables_reprise = relationship("VariableRepriseDossier", back_populates="contrat", cascade="all, delete-orphan")
    avantages_nature = relationship("AvantageEnNature", back_populates="contrat", cascade="all, delete-orphan")

    __table_args__ = (
        UniqueConstraint("dossier_id", "numero_contrat", name="uq_contrat_dossier_numero"),
    )


# ─────────────────────────────────────────
#  ÉLÉMENTS VARIABLES
# ─────────────────────────────────────────

class Absence(TimestampMixin, Base):
    __tablename__ = "absences"

    id = Column(Integer, primary_key=True)
    contrat_id = Column(Integer, ForeignKey("contrats.id", ondelete="CASCADE"), nullable=False)
    code = Column(String(50))              # Code type d'absence (CP, MAL, AT, etc.)
    date_debut = Column(DateTime(timezone=True))
    date_fin = Column(DateTime(timezone=True))
    nbr_heure_by_user = Column(Float, default=0.0)
    nbr_jour_by_user = Column(Float, default=0.0)
    mois = Column(Integer)                  # 1-12
    annee = Column(String(4))

    contrat = relationship("Contrat", back_populates="absences")

    __table_args__ = (
        Index("ix_absences_contrat_periode", "contrat_id", "annee", "mois"),
    )


class HeureSupplementaire(TimestampMixin, Base):
    __tablename__ = "heures_supplementaires"

    id = Column(Integer, primary_key=True)
    contrat_id = Column(Integer, ForeignKey("contrats.id", ondelete="CASCADE"), nullable=False)
    code = Column(String(50))              # Code type HS (HS25, HS50, etc.)
    nombre = Column(Float, nullable=False)
    mois = Column(Integer)                  # 1-12
    annee = Column(String(4))

    contrat = relationship("Contrat", back_populates="heures_supplementaires")

    __table_args__ = (
        Index("ix_hs_contrat_periode", "contrat_id", "annee", "mois"),
    )


class Prime(TimestampMixin, Base):
    __tablename__ = "primes"

    id = Column(Integer, primary_key=True)
    contrat_id = Column(Integer, ForeignKey("contrats.id", ondelete="CASCADE"), nullable=False)
    code = Column(String(50))              # Code prime (PRIME13, PRIMEX, etc.)
    montant = Column(Montant, nullable=False)
    mois = Column(Integer)
    annee = Column(String(4))
    libelle = Column(String(200))
    base = Column(Montant, nullable=True)
    taux = Column(Float, nullable=True)
    est_persistant = Column(Boolean, default=False)
    #: Frais réellement engagés et justifiés : condition de toute exonération.
    frais_justifies = Column(Boolean, default=False)
    #: Nombre d'unités (paniers), pour une franchise due par unité.
    nombre = Column(Float, nullable=True)

    contrat = relationship("Contrat", back_populates="primes")


class Option(TimestampMixin, Base):
    """Options spécifiques du bulletin (avantages en nature, frais pro, etc.)."""
    __tablename__ = "options"

    id = Column(Integer, primary_key=True)
    contrat_id = Column(Integer, ForeignKey("contrats.id", ondelete="CASCADE"), nullable=False)
    code = Column(String(50), nullable=False)
    valeur = Column(String(200))
    valeur_numerique = Column(Float)
    mois = Column(Integer)
    annee = Column(String(4))
    libelle = Column(String(200))
    est_persistant = Column(Boolean, default=False)

    contrat = relationship("Contrat", back_populates="options")


# ─────────────────────────────────────────
#  VARIABLES DE REPRISE DOSSIER
# ─────────────────────────────────────────

class VariableRepriseDossier(TimestampMixin, Base):
    """Cumuls de reprise lors d'une migration de dossier."""
    __tablename__ = "variables_reprise_dossier"

    id = Column(Integer, primary_key=True)
    contrat_id = Column(Integer, ForeignKey("contrats.id", ondelete="CASCADE"), nullable=False)
    code = Column(String(50), nullable=False)
    valeur = Column(Float, default=0.0)
    libelle = Column(String(200))
    annee = Column(String(4))

    contrat = relationship("Contrat", back_populates="variables_reprise")


# ─────────────────────────────────────────
#  BULLETIN DE PAIE
# ─────────────────────────────────────────

class BulletinPaie(TimestampMixin, Base):
    __tablename__ = "bulletins_paies"

    id = Column(Integer, primary_key=True)
    contrat_id = Column(Integer, ForeignKey("contrats.id", ondelete="CASCADE"), nullable=False)
    dossier_id = Column(Integer, ForeignKey("dossiers.id"), nullable=False)
    mois = Column(Integer, nullable=False)   # 1-12
    annee = Column(Integer, nullable=False)
    statut = Column(String(30), default="brouillon")  # brouillon | calcule | valide | envoye
    date_paiement = Column(DateTime(timezone=True))
    salaire_brut = Column(Montant, default=0.0)
    cotisations_salariales = Column(Montant, default=0.0)
    cotisations_patronales = Column(Montant, default=0.0)
    net_a_payer = Column(Montant, default=0.0)
    net_imposable = Column(Montant, default=0.0)
    commentaire = Column(Text)
    inclure_document_de_sortie = Column(Boolean, default=False)

    # Relations
    contrat = relationship("Contrat", back_populates="bulletins_paies")
    dossier = relationship("Dossier")
    #: Dans l'ordre du calcul : transport et téléphone restent au bas du bulletin.
    lignes = relationship(
        "LigneBulletinPaie", back_populates="bulletin",
        cascade="all, delete-orphan", order_by="LigneBulletinPaie.id",
    )
    variables_bulletin = relationship("VariableBulletin", back_populates="bulletin", cascade="all, delete-orphan")
    reclamations = relationship("Reclamation", back_populates="bulletin", cascade="all, delete-orphan")

    @property
    def date_versement(self) -> date | None:
        """Date de paiement du salaire imprimée sur le bulletin (« Payé le »).

        Jour de virement du dossier, appliqué au mois du bulletin ; ramené au
        dernier jour du mois s'il le dépasse (un 31 en novembre → le 30).
        `None` tant que le dossier n'a pas de jour de virement.
        """
        jour = getattr(self.dossier, "jour_virement", None)
        if not jour or not self.mois or not self.annee:
            return None
        dernier = calendar.monthrange(int(self.annee), int(self.mois))[1]
        return date(int(self.annee), int(self.mois), min(int(jour), dernier))

    @property
    def acompte_saisi(self) -> float:
        """Part de l'acompte saisie à la main, hors demandes validées.

        C'est elle qu'un recalcul doit reprendre : la ligne ACOMPTE comprend
        déjà les demandes validées, que le moteur ajoute à chaque calcul.
        """
        for variable in self.variables_bulletin:
            if variable.code == "ACOMPTE_SAISI":
                return variable.valeur or 0.0

        # Bulletin calculé avant que cette part soit mémorisée.
        retenu = sum(l.montant_cs or 0.0 for l in self.lignes if l.code == "ACOMPTE")
        session = object_session(self)
        if not retenu or session is None:
            return retenu
        valides = session.query(func.coalesce(func.sum(DemandeAcompte.montant), 0.0)).filter(
            DemandeAcompte.salarie_id == self.contrat.salarie_id,
            DemandeAcompte.mois == self.mois,
            DemandeAcompte.annee == str(self.annee),
            DemandeAcompte.statut == "validee",
        ).scalar()
        return round(max(0.0, retenu - float(valides or 0.0)), 2)

    __table_args__ = (
        UniqueConstraint("contrat_id", "mois", "annee", name="uq_bulletin_contrat_periode"),
        Index("ix_bulletin_dossier_periode", "dossier_id", "annee", "mois"),
    )


class LigneBulletinPaie(Base):
    """
    Chaque ligne du bulletin (cotisation, salaire de base, prime...).
    Correspond au BulletinDetail de l'API OpenPaye.
    """
    __tablename__ = "lignes_bulletins_paies"

    id = Column(Integer, primary_key=True)
    bulletin_id = Column(Integer, ForeignKey("bulletins_paies.id", ondelete="CASCADE"), nullable=False)
    code = Column(String(50), nullable=False)
    libelle = Column(String(200))
    salaire_base = Column(Montant, default=0.0)
    base_s = Column(MontantPrecis, default=0.0)      # Base salarié
    base_p = Column(MontantPrecis, default=0.0)      # Base patronal
    taux_s = Column(Float, default=0.0)      # Taux salarié
    taux_p = Column(Float, default=0.0)      # Taux patronal
    montant_pr = Column(Montant, default=0.0)  # Montant à percevoir
    montant_cs = Column(Montant, default=0.0)  # Montant cotisation salarié
    montant_cp = Column(Montant, default=0.0)  # Montant cotisation patronal
    pret_id = Column(Integer, ForeignKey("prets_salaries.id", ondelete="SET NULL"), nullable=True)

    bulletin = relationship("BulletinPaie", back_populates="lignes")
    pret = relationship("PretSalarie")

    __table_args__ = (
        UniqueConstraint("bulletin_id", "code", name="uq_ligne_bulletin_code"),
        Index("ix_ligne_bulletin_code", "bulletin_id", "code"),
    )


class VariableBulletin(Base):
    """Variables calculées spécifiques au bulletin."""
    __tablename__ = "variables_bulletins"

    id = Column(Integer, primary_key=True)
    bulletin_id = Column(Integer, ForeignKey("bulletins_paies.id", ondelete="CASCADE"), nullable=False)
    code = Column(String(50), nullable=False)
    libelle = Column(String(200))
    valeur = Column(Float, default=0.0)

    bulletin = relationship("BulletinPaie", back_populates="variables_bulletin")


# ─────────────────────────────────────────
#  SOLDE DE TOUT COMPTE
# ─────────────────────────────────────────

class SoldeToutCompte(TimestampMixin, Base):
    __tablename__ = "soldes_tout_compte"

    id = Column(Integer, primary_key=True)
    contrat_id = Column(Integer, ForeignKey("contrats.id", ondelete="CASCADE"), unique=True, nullable=False)
    date_generation = Column(DateTime(timezone=True), server_default=func.now())
    indemnite_licenciement = Column(Montant, default=0.0)
    indemnite_conges_payes = Column(Montant, default=0.0)
    indemnite_preavis = Column(Montant, default=0.0)
    indemnite_autre = Column(Montant, default=0.0)
    #: Indemnité de fin de CDD, 3 % du brut du contrat (art. 15.8).
    indemnite_fin_cdd = Column(Montant, default=0.0)
    #: Indemnité de décès versée aux ayants droit (décret n° 2017-210).
    indemnite_deces = Column(Montant, default=0.0)
    #: Participation aux frais funéraires : 3, 4 ou 6 × le SMHC.
    frais_funeraires = Column(Montant, default=0.0)
    #: Gratification annuelle (prime de fin d'année, art. 53).
    gratification = Column(Montant, default=0.0)
    #: Détail du calcul (JSON) : conserve la traçabilité des montants.
    detail_calcul = Column(Text, nullable=True)
    total = Column(Montant, default=0.0)
    statut = Column(String(30), default="genere")   # genere | valide | envoye
    commentaire = Column(Text)

    contrat = relationship("Contrat")


# ─────────────────────────────────────────
#  RÉFÉRENTIEL VARIABLES (codes disponibles)
# ─────────────────────────────────────────

class Variable(Base):
    """Référentiel des codes variables/rubriques disponibles dans le système."""
    __tablename__ = "variables"

    id = Column(Integer, primary_key=True)
    code = Column(String(50), unique=True, nullable=False)
    libelle = Column(String(200))
    type = Column(String(50))     # absence, hs, prime, option, reprise
    description = Column(Text)
    is_active = Column(Boolean, default=True)


# ─────────────────────────────────────────
#  DSN (Déclaration Sociale Nominative)
# ─────────────────────────────────────────

class DSN(TimestampMixin, Base):
    __tablename__ = "dsns"

    id = Column(Integer, primary_key=True)
    dossier_id = Column(Integer, ForeignKey("dossiers.id", ondelete="CASCADE"), nullable=False)
    etablissement_id = Column(Integer, ForeignKey("etablissements.id"), nullable=False)
    mois = Column(Integer, nullable=False)
    annee = Column(Integer, nullable=False)
    #: Déclaration CNPS : generee (modifiable) | deposee (figée).
    statut = Column(String(30), default="en_attente")
    contenu_txt = Column(Text)
    #: Date de dépôt sur e-CNPS et référence du reçu (n° de dossier).
    date_envoi = Column(DateTime(timezone=True))
    reference_envoi = Column(String(100))
    #: Nature de la déclaration : `cnps_mensuelle` (cotisation nominative).
    type_declaration = Column(String(30), nullable=False, default="cnps_mensuelle", server_default="cnps_mensuelle")
    effectif = Column(Integer, default=0)
    masse_salariale = Column(Montant, default=0.0)
    total_cotisations = Column(Montant, default=0.0)
    #: Totaux par branche figés à la génération (JSON).
    totaux = Column(Text)

    dossier = relationship("Dossier")
    etablissement = relationship("Etablissement")
    lignes = relationship(
        "LigneDeclarationCnps", back_populates="declaration",
        cascade="all, delete-orphan", order_by="LigneDeclarationCnps.ordre",
    )
    paiements = relationship(
        "PaiementCotisationCnps", back_populates="declaration",
        cascade="all, delete-orphan", order_by="PaiementCotisationCnps.date_paiement",
    )

    @property
    def montant_paye(self) -> float:
        return round(sum(p.montant or 0.0 for p in self.paiements), 2)

    __table_args__ = (
        UniqueConstraint(
            "etablissement_id", "type_declaration", "mois", "annee",
            name="uq_dsn_etablissement_type_periode",
        ),
    )


class PaiementCotisationCnps(TimestampMixin, Base):
    """Paiement versé à la CNPS pour une déclaration (plusieurs possibles).

    Alimente le « montant des paiements effectués » (total II) de la DASC.
    """
    __tablename__ = "paiements_cotisations_cnps"

    id = Column(Integer, primary_key=True)
    declaration_id = Column(Integer, ForeignKey("dsns.id", ondelete="CASCADE"), nullable=False, index=True)
    date_paiement = Column(Date, nullable=False)
    montant = Column(Montant, nullable=False)
    #: e_cnps (paiement en ligne), virement, cheque, especes, autre.
    mode = Column(String(20), nullable=False, default="e_cnps")
    reference = Column(String(100))

    declaration = relationship("DSN", back_populates="paiements")


class LigneDeclarationCnps(Base):
    """Ligne d'une déclaration CNPS, figée à la génération.

    Elle reprend les colonnes du fichier de cotisation nominative e-CNPS et
    les bases et cotisations du bulletin : une correction ultérieure du
    bulletin ne modifie pas une déclaration déjà déposée.
    """
    __tablename__ = "lignes_declarations_cnps"

    id = Column(Integer, primary_key=True)
    declaration_id = Column(Integer, ForeignKey("dsns.id", ondelete="CASCADE"), nullable=False, index=True)
    salarie_id = Column(Integer, ForeignKey("salaries.id", ondelete="SET NULL"), nullable=True)
    contrat_id = Column(Integer, ForeignKey("contrats.id", ondelete="SET NULL"), nullable=True)
    bulletin_id = Column(Integer, ForeignKey("bulletins_paies.id", ondelete="SET NULL"), nullable=True)
    ordre = Column(Integer, default=0)
    numero_cnps = Column(String(15))
    nom = Column(String(100))
    prenoms = Column(String(100))
    date_naissance = Column(Date)
    date_embauche = Column(Date)
    date_depart = Column(Date)
    type_salarie = Column(String(1))
    duree_travaillee = Column(Float, default=0.0)
    salaire_brut = Column(Montant, default=0.0)
    branches = Column(String(3))
    base_retraite = Column(Montant, default=0.0)
    base_pf_at_am = Column(Montant, default=0.0)
    cotisation_retraite = Column(Montant, default=0.0)
    cotisation_pf = Column(Montant, default=0.0)
    cotisation_at = Column(Montant, default=0.0)
    cotisation_am = Column(Montant, default=0.0)

    declaration = relationship("DSN", back_populates="lignes")


# ─────────────────────────────────────────
#  CONSTANTES ET PLAN DE PAIE
# ─────────────────────────────────────────

class Constante(Base):
    __tablename__ = "constantes"

    id = Column(Integer, primary_key=True)
    code = Column(String(50), nullable=False, index=True)
    description = Column(String(255), nullable=False)
    montant = Column(Numeric(15, 2, asdecimal=False), nullable=False, default=0.0)
    unite = Column(String(20), nullable=True)
    pays = Column(String(50), nullable=False, default="CI", index=True)
    est_actif = Column(Boolean, default=True)
    date_creation = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    date_modification = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)

    __table_args__ = (
        UniqueConstraint("code", "pays", name="uk_constante_code_pays"),
    )


class PlanPaie(Base):
    __tablename__ = "plan_paie"

    id = Column(Integer, primary_key=True)
    type = Column(String(2), nullable=False, index=True)
    code = Column(String(20), nullable=False, index=True)
    libelle = Column(String(255), nullable=False)
    mode_calcul = Column(String(20), nullable=False, default="Sémi-auto")
    sens = Column(String(10), nullable=False, default="Gain")
    masque_si_nul = Column(Boolean, default=False)
    imprimable = Column(Boolean, default=True)
    compte_debit = Column(String(20), nullable=True)
    compte_credit = Column(String(20), nullable=True)
    #: Régimes d'une prime, voir `app.services.regimes_primes`. Vide = soumise
    #: en totalité.
    regime_its = Column(String(20), nullable=True)
    regime_cnps = Column(String(20), nullable=True)
    franchise_cnps_heures = Column(Float, nullable=True)
    franchise_cnps_par_unite = Column(Boolean, default=False)
    pays = Column(String(50), nullable=False, default="CI", index=True)
    est_actif = Column(Boolean, default=True)
    date_creation = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    date_modification = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)

    __table_args__ = (
        UniqueConstraint("code", "pays", name="uk_plan_paie_code_pays"),
    )


class Reclamation(TimestampMixin, Base):
    __tablename__ = "reclamations"

    id = Column(Integer, primary_key=True)
    bulletin_id = Column(Integer, ForeignKey("bulletins_paies.id", ondelete="CASCADE"), nullable=False, index=True)
    salarie_id = Column(Integer, ForeignKey("salaries.id", ondelete="CASCADE"), nullable=False, index=True)
    sujet = Column(String(200), nullable=False)
    description = Column(Text, nullable=False)
    statut = Column(String(50), default="en_attente") # "en_attente", "traite", "rejete"
    commentaire_gestionnaire = Column(Text, nullable=True)

    # Relations
    bulletin = relationship("BulletinPaie", back_populates="reclamations")
    salarie = relationship("Salarie", back_populates="reclamations")


# ─────────────────────────────────────────
#  ONGLET RH / INFORMATIONS COMPLÉMENTAIRES
# ─────────────────────────────────────────

class EntretienEvaluation(TimestampMixin, Base):
    __tablename__ = "entretiens_evaluations"

    id = Column(Integer, primary_key=True)
    salarie_id = Column(Integer, ForeignKey("salaries.id", ondelete="CASCADE"), nullable=False, index=True)
    date_entretien = Column(Date, nullable=False)
    nom_evaluateur = Column(String(100), nullable=False)
    note_globale = Column(Float, nullable=True)
    commentaires = Column(Text, nullable=True)

    # Relations
    salarie = relationship("Salarie", back_populates="entretiens")


class VisiteMedicale(TimestampMixin, Base):
    __tablename__ = "visites_medicales"

    id = Column(Integer, primary_key=True)
    salarie_id = Column(Integer, ForeignKey("salaries.id", ondelete="CASCADE"), nullable=False, index=True)
    date_visite = Column(Date, nullable=False)
    type_visite = Column(String(50), nullable=False)  # Embauche, Reprise, Périodique
    aptitude = Column(String(50), nullable=False)     # Apte, Inapte, Apte avec réserves
    prochaine_visite = Column(Date, nullable=True)

    # Relations
    salarie = relationship("Salarie", back_populates="visites_medicales")


class SuiviFormation(TimestampMixin, Base):
    __tablename__ = "suivi_formations"

    id = Column(Integer, primary_key=True)
    salarie_id = Column(Integer, ForeignKey("salaries.id", ondelete="CASCADE"), nullable=False, index=True)
    intitule_formation = Column(String(200), nullable=False)
    organisme = Column(String(200), nullable=False)
    date_debut = Column(Date, nullable=False)
    date_fin = Column(Date, nullable=False)
    statut_formation = Column(String(50), nullable=False)  # Demandée, En cours, Terminée

    # Relations
    salarie = relationship("Salarie", back_populates="formations")


class SalarieAbsence(TimestampMixin, Base):
    __tablename__ = "salaries_absences"

    id = Column(Integer, primary_key=True)
    salarie_id = Column(Integer, ForeignKey("salaries.id", ondelete="CASCADE"), nullable=False, index=True)
    type_absence = Column(String(100), nullable=False)  # Congés payés, Maladie, Maternité/Paternité, Sans solde
    date_debut_absence = Column(Date, nullable=False)
    date_fin_absence = Column(Date, nullable=False)
    justificatif_fourni = Column(Boolean, default=False)

    # Relations
    salarie = relationship("Salarie", back_populates="absences_hr")


class PretSalarie(TimestampMixin, Base):
    __tablename__ = "prets_salaries"

    id = Column(Integer, primary_key=True)
    salarie_id = Column(Integer, ForeignKey("salaries.id", ondelete="CASCADE"), nullable=False, index=True)
    montant_pret = Column(Montant, nullable=False)
    date_deblocage = Column(Date, nullable=False)
    montant_mensualite = Column(Montant, nullable=False)
    reste_a_rembourser = Column(Montant, nullable=False)

    # Relations
    salarie = relationship("Salarie", back_populates="prets")


class SalarieContratInfo(TimestampMixin, Base):
    __tablename__ = "salaries_contrats_info"

    id = Column(Integer, primary_key=True)
    salarie_id = Column(Integer, ForeignKey("salaries.id", ondelete="CASCADE"), nullable=False, index=True)
    type_contrat = Column(String(50), nullable=False)  # CDI, CDD, Apprentissage, Stage
    date_embauche = Column(Date, nullable=False)
    date_fin_contrat = Column(Date, nullable=True)
    fin_periode_essai = Column(Date, nullable=True)

    # Relations
    salarie = relationship("Salarie", back_populates="contrats_hr")


class SalarieService(TimestampMixin, Base):
    __tablename__ = "salaries_services"

    id = Column(Integer, primary_key=True)
    salarie_id = Column(Integer, ForeignKey("salaries.id", ondelete="CASCADE"), nullable=False, index=True)
    departement = Column(String(100), nullable=False)
    poste_occupe = Column(String(100), nullable=False)
    manager = Column(String(100), nullable=False)
    dotation_materiel = Column(Text, nullable=True)

    # Relations
    salarie = relationship("Salarie", back_populates="services")


class ArchivageDocument(TimestampMixin, Base):
    __tablename__ = "archivages_documents"

    id = Column(Integer, primary_key=True)
    salarie_id = Column(Integer, ForeignKey("salaries.id", ondelete="CASCADE"), nullable=False, index=True)
    type_document = Column(String(100), nullable=False)
    fichier_joint = Column(String(255), nullable=True)
    date_ajout = Column(Date, nullable=False)

    # Relations
    salarie = relationship("Salarie", back_populates="archivages")


class Departement(TimestampMixin, Base):
    __tablename__ = "departements"

    id = Column(Integer, primary_key=True)
    dossier_id = Column(Integer, ForeignKey("dossiers.id", ondelete="CASCADE"), nullable=False, index=True)
    nom = Column(String(100), nullable=False)
    code = Column(String(50), nullable=True)
    description = Column(Text, nullable=True)

    # Relations
    dossier = relationship("Dossier", back_populates="departements")


# ─────────────────────────────────────────────
#  RÉINITIALISATION DE MOT DE PASSE
# ─────────────────────────────────────────────

class PasswordResetToken(Base):
    """Jeton de réinitialisation de mot de passe : usage unique, durée limitée.

    Seul le condensat SHA-256 du jeton est stocké. Une fuite de la base ne
    permet donc pas de réinitialiser un mot de passe. Le jeton en clair
    n'existe que dans l'email envoyé à l'utilisateur.
    """
    __tablename__ = "password_reset_tokens"

    id = Column(Integer, primary_key=True)
    utilisateur_id = Column(
        Integer,
        ForeignKey("utilisateurs.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    token_hash = Column(String(64), unique=True, nullable=False)
    expires_at = Column(DateTime(timezone=True), nullable=False, index=True)
    used_at = Column(DateTime(timezone=True), nullable=True)
    requested_ip = Column(String(45), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    # Relations
    utilisateur = relationship("Utilisateur")


# ─────────────────────────────────────────────
#  AVANTAGES EN NATURE (note de service DGI du 08/07/2024)
# ─────────────────────────────────────────────

class AvantageEnNature(TimestampMixin, Base):
    """Avantages en nature d'un salarié pour un mois de paie.

    Les saisies sont conservées telles quelles ; le calcul forfaitaire est
    appliqué par `app/services/avantages_nature.py`, ce qui permet de rejouer
    un bulletin avec un barème mis à jour sans ressaisir les données.
    """
    __tablename__ = "avantages_en_nature"

    id = Column(Integer, primary_key=True)
    contrat_id = Column(Integer, ForeignKey("contrats.id", ondelete="CASCADE"), nullable=False, index=True)
    mois = Column(Integer, nullable=False)
    annee = Column(String(4), nullable=False)

    # Logement et charges
    logement_fourni = Column(Boolean, default=False)
    mobilier_fourni = Column(Boolean, default=False)
    electricite_prise_en_charge = Column(Boolean, default=False)
    eau_prise_en_charge = Column(Boolean, default=False)
    nombre_pieces = Column(Integer, default=1)

    # Équipements et domesticité
    nombre_climatiseurs = Column(Float, default=0.0)
    piscine = Column(Boolean, default=False)
    nombre_gardiens = Column(Float, default=0.0)
    nombre_employes_maison = Column(Float, default=0.0)
    nombre_cuisiniers = Column(Float, default=0.0)

    # Repas et autres avantages
    cout_mensuel_repas = Column(Montant, default=0.0)
    exoneration_repas_applicable = Column(Boolean, default=False)
    autres_avantages_cout_reel = Column(Montant, default=0.0)

    # Participations
    participation_salarie_hors_vehicule = Column(Montant, default=0.0)

    # Véhicule
    vehicule_type = Column(String(40), nullable=True)
    vehicule_carburant = Column(Montant, default=0.0)
    vehicule_entretien = Column(Montant, default=0.0)
    vehicule_assurance = Column(Montant, default=0.0)
    vehicule_vignette = Column(Montant, default=0.0)
    vehicule_autres = Column(Montant, default=0.0)
    vehicule_nombre_beneficiaires = Column(Integer, default=1)
    vehicule_forfait_mensuel = Column(Montant, default=0.0)
    vehicule_valeur_reelle = Column(Montant, default=0.0)
    vehicule_participation = Column(Montant, default=0.0)
    vehicule_valeur_reelle_cnps = Column(Montant, default=0.0)

    # Assiette sociale (valeur réelle) — distincte de l'assiette fiscale
    valeur_reelle_hors_vehicule_cnps = Column(Montant, nullable=True)

    # Récurrence : un avantage persistant s'applique aux mois suivants
    est_persistant = Column(Boolean, default=False)

    contrat = relationship("Contrat", back_populates="avantages_nature")

    __table_args__ = (
        UniqueConstraint("contrat_id", "mois", "annee", name="uq_avantage_nature_contrat_periode"),
        Index("ix_avantage_nature_contrat_periode", "contrat_id", "annee", "mois"),
    )


# ─────────────────────────────────────────
#  DEMANDES DU SALARIÉ (congés, acomptes)
# ─────────────────────────────────────────

class DemandeConge(TimestampMixin, Base):
    """Demande de congés d'un salarié, validée par l'entreprise.

    La validation crée l'absence correspondante dans `salaries_absences` : c'est
    elle, et non la demande, que le moteur de paie consomme. La demande reste
    la trace de la décision (qui, quand, pour quelles dates).
    """
    __tablename__ = "demandes_conges"

    id = Column(Integer, primary_key=True)
    salarie_id = Column(Integer, ForeignKey("salaries.id", ondelete="CASCADE"), nullable=False)
    date_debut = Column(Date, nullable=False)
    date_fin = Column(Date, nullable=False)
    nombre_jours = Column(Float, nullable=False, default=0.0)
    motif = Column(Text, nullable=True)
    statut = Column(String(20), nullable=False, default="en_attente", index=True)
    commentaire_gestionnaire = Column(Text, nullable=True)
    decide_par_id = Column(Integer, ForeignKey("utilisateurs.id", ondelete="SET NULL"), nullable=True)
    date_decision = Column(DateTime(timezone=True), nullable=True)
    #: Absence créée lors de la validation — la preuve que la paie en tiendra compte.
    absence_id = Column(Integer, ForeignKey("salaries_absences.id", ondelete="SET NULL"), nullable=True)

    salarie = relationship("Salarie", foreign_keys=[salarie_id])
    decide_par = relationship("Utilisateur", foreign_keys=[decide_par_id])

    __table_args__ = (
        Index("ix_demandes_conges_salarie", "salarie_id", "statut"),
    )


class DemandeAcompte(TimestampMixin, Base):
    """Demande d'acompte sur la paie d'un mois donné.

    Une fois validée, le montant est retenu sur le bulletin de la période par
    le moteur de paie : la demande est la source unique, plus une saisie libre.
    """
    __tablename__ = "demandes_acomptes"

    id = Column(Integer, primary_key=True)
    salarie_id = Column(Integer, ForeignKey("salaries.id", ondelete="CASCADE"), nullable=False)
    montant = Column(Montant, nullable=False)
    mois = Column(Integer, nullable=False)
    annee = Column(String(4), nullable=False)
    motif = Column(Text, nullable=True)
    statut = Column(String(20), nullable=False, default="en_attente", index=True)
    commentaire_gestionnaire = Column(Text, nullable=True)
    decide_par_id = Column(Integer, ForeignKey("utilisateurs.id", ondelete="SET NULL"), nullable=True)
    date_decision = Column(DateTime(timezone=True), nullable=True)

    salarie = relationship("Salarie", foreign_keys=[salarie_id])
    decide_par = relationship("Utilisateur", foreign_keys=[decide_par_id])

    __table_args__ = (
        Index("ix_demandes_acomptes_salarie", "salarie_id", "annee", "mois"),
    )


# ─────────────────────────────────────────
#  AFFECTATION DES GESTIONNAIRES DE PAIE
# ─────────────────────────────────────────

class AccesDossier(TimestampMixin, Base):
    """Affectation d'un gestionnaire de paie à une société.

    Le propriétaire du dossier reste `dossiers.utilisateur_id` (le créateur).
    Cette table ajoute les gestionnaires supplémentaires : plusieurs personnes
    peuvent tenir la paie d'une même société, sans hiérarchie entre elles.
    """
    __tablename__ = "acces_dossiers"

    id = Column(Integer, primary_key=True)
    utilisateur_id = Column(Integer, ForeignKey("utilisateurs.id", ondelete="CASCADE"), nullable=False)
    dossier_id = Column(Integer, ForeignKey("dossiers.id", ondelete="CASCADE"), nullable=False)

    utilisateur = relationship("Utilisateur", backref="acces_dossiers")
    dossier = relationship("Dossier", backref="acces_utilisateurs")

    __table_args__ = (
        UniqueConstraint("utilisateur_id", "dossier_id", name="uq_acces_dossier"),
        Index("ix_acces_dossier_dossier", "dossier_id"),
    )

# ─────────────────────────────────────────
#  IMPORT DE DONNÉES (Excel / CSV)
# ─────────────────────────────────────────

class ImportJob(TimestampMixin, Base):
    """Job d'import de données de base (établissements, salariés, contrats).

    Le fichier est conservé le temps de l'analyse puis de l'exécution. Le
    rapport JSON contient les compteurs, les erreurs ligne par ligne et le
    résultat de l'exécution ; il sert aussi de journal d'audit.
    """
    __tablename__ = "imports"

    id = Column(Integer, primary_key=True)
    dossier_id = Column(Integer, ForeignKey("dossiers.id", ondelete="CASCADE"), nullable=False, index=True)
    utilisateur_id = Column(Integer, ForeignKey("utilisateurs.id", ondelete="SET NULL"), nullable=True)
    type_import = Column(String(30), nullable=False)   # etablissements | salaries | contrats
    fichier_nom = Column(String(255), nullable=False)
    fichier_chemin = Column(String(500), nullable=True)
    fichier_taille = Column(Integer, default=0)
    statut = Column(String(20), nullable=False, default="analyse", index=True)
    total_lignes = Column(Integer, default=0)
    lignes_valides = Column(Integer, default=0)
    lignes_erreurs = Column(Integer, default=0)
    mapping = Column(Text)      # JSON : colonne canonique -> colonne du fichier
    rapport = Column(Text)      # JSON : erreurs, aperçu, compteurs d'exécution
    execute_le = Column(DateTime(timezone=True), nullable=True)

    dossier = relationship("Dossier")
    utilisateur = relationship("Utilisateur")

    __table_args__ = (
        Index("ix_imports_dossier_date", "dossier_id", "created_at"),
    )


# ─────────────────────────────────────────
#  TÂCHES DE FOND
# ─────────────────────────────────────────

class Tache(TimestampMixin, Base):
    """Traitement long exécuté hors de la requête HTTP (calcul de paie en lot,
    envois d'e-mails, PDF groupés, imports).

    La table sert de file d'attente : un worker réserve la plus ancienne tâche
    `en_attente` (`FOR UPDATE SKIP LOCKED`), l'exécute en publiant son
    avancement, puis enregistre son résultat. Créée dans la transaction de la
    requête, une tâche ne peut pas être perdue.
    """
    __tablename__ = "taches"
    __table_args__ = (Index("ix_taches_file", "statut", "created_at"),)

    id = Column(String(36), primary_key=True)  # UUID : identifiant non devinable
    type = Column(String(50), nullable=False)
    libelle = Column(String(255), nullable=False)
    statut = Column(String(20), nullable=False, default="en_attente")  # en_attente | en_cours | terminee | echouee
    utilisateur_id = Column(Integer, ForeignKey("utilisateurs.id", ondelete="CASCADE"), nullable=False, index=True)
    dossier_id = Column(Integer, ForeignKey("dossiers.id", ondelete="CASCADE"), nullable=True, index=True)
    parametres = Column(JSON, nullable=False)
    progression = Column(Integer, nullable=False, default=0)
    total = Column(Integer, nullable=False, default=0)
    message = Column(String(255))
    resultat = Column(JSON)
    erreur = Column(Text)
    #: Fichier produit (clé dans le stockage des cabinets) et son nom de téléchargement.
    fichier_cle = Column(String(500))
    fichier_nom = Column(String(255))
    tentatives = Column(Integer, nullable=False, default=0)
    debut_le = Column(DateTime(timezone=True))
    fin_le = Column(DateTime(timezone=True))
    #: Signe de vie du worker : une tâche en cours sans battement récent est
    #: considérée comme interrompue (worker arrêté ou tué).
    battement_le = Column(DateTime(timezone=True))


# ─────────────────────────────────────────
#  JOURNAL D'AUDIT
# ─────────────────────────────────────────

class JournalAudit(Base):
    """Trace des opérations sensibles : qui, quoi, quand, avant/après.

    Constantes et plan de paie, validation et invalidation des bulletins,
    suspension, comptes créés par la Console. L'entrée est écrite dans la même
    transaction que l'opération : pas d'opération sans trace, pas de trace
    d'une opération annulée. Les entrées ne sont jamais modifiées.
    """
    __tablename__ = "journal_audit"
    __table_args__ = (Index("ix_journal_audit_objet", "objet_type", "objet_id"),)

    id = Column(Integer, primary_key=True)
    cree_le = Column(DateTime(timezone=True), server_default=func.now(), nullable=False, index=True)
    #: Compte à l'origine de l'opération (NULL : Console, tâche système, ou
    #: compte supprimé depuis ; `acteur` garde alors son libellé).
    utilisateur_id = Column(Integer, ForeignKey("utilisateurs.id", ondelete="SET NULL"), nullable=True, index=True)
    acteur = Column(String(150), nullable=False)
    action = Column(String(60), nullable=False, index=True)
    objet_type = Column(String(40), nullable=False)
    objet_id = Column(String(64), nullable=True)
    dossier_id = Column(Integer, ForeignKey("dossiers.id", ondelete="SET NULL"), nullable=True, index=True)
    #: Valeurs avant / après (seulement les champs modifiés pour une mise à jour).
    avant = Column(JSON)
    apres = Column(JSON)
    adresse_ip = Column(String(45))


# Commentaires PostgreSQL des tables et colonnes (documentation du schéma).
from app.models import commentaires as _commentaires  # noqa: E402

_commentaires.appliquer(Base.metadata)
