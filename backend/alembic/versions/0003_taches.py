"""Tâches de fond : la table `taches` sert de file d'attente au worker.

Revision ID: 0003_taches
Revises: 0002_alignement
Create Date: 2026-12-14
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '0003_taches'
down_revision: Union[str, None] = '0002_alignement'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table('taches',
    sa.Column('id', sa.String(length=36), nullable=False),
    sa.Column('type', sa.String(length=50), nullable=False),
    sa.Column('libelle', sa.String(length=255), nullable=False),
    sa.Column('statut', sa.String(length=20), nullable=False),
    sa.Column('utilisateur_id', sa.Integer(), nullable=False),
    sa.Column('dossier_id', sa.Integer(), nullable=True),
    sa.Column('parametres', sa.JSON(), nullable=False),
    sa.Column('progression', sa.Integer(), nullable=False),
    sa.Column('total', sa.Integer(), nullable=False),
    sa.Column('message', sa.String(length=255), nullable=True),
    sa.Column('resultat', sa.JSON(), nullable=True),
    sa.Column('erreur', sa.Text(), nullable=True),
    sa.Column('fichier_cle', sa.String(length=500), nullable=True),
    sa.Column('fichier_nom', sa.String(length=255), nullable=True),
    sa.Column('tentatives', sa.Integer(), nullable=False),
    sa.Column('debut_le', sa.DateTime(timezone=True), nullable=True),
    sa.Column('fin_le', sa.DateTime(timezone=True), nullable=True),
    sa.Column('battement_le', sa.DateTime(timezone=True), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['dossier_id'], ['dossiers.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['utilisateur_id'], ['utilisateurs.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_taches_dossier_id'), 'taches', ['dossier_id'], unique=False)
    op.create_index('ix_taches_file', 'taches', ['statut', 'created_at'], unique=False)
    op.create_index(op.f('ix_taches_utilisateur_id'), 'taches', ['utilisateur_id'], unique=False)


def downgrade() -> None:
    op.drop_index(op.f('ix_taches_utilisateur_id'), table_name='taches')
    op.drop_index('ix_taches_file', table_name='taches')
    op.drop_index(op.f('ix_taches_dossier_id'), table_name='taches')
    op.drop_table('taches')
