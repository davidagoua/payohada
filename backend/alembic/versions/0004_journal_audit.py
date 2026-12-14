"""Journal d'audit des opérations sensibles (table `journal_audit`).

Constantes et plan de paie, validation des bulletins, suspension, comptes
créés par la Console : qui, quoi, quand, avant/après.

Revision ID: 0004_journal_audit
Revises: 0003_taches
Create Date: 2026-12-14
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '0004_journal_audit'
down_revision: Union[str, None] = '0003_taches'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table('journal_audit',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('cree_le', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('utilisateur_id', sa.Integer(), nullable=True),
    sa.Column('acteur', sa.String(length=150), nullable=False),
    sa.Column('action', sa.String(length=60), nullable=False),
    sa.Column('objet_type', sa.String(length=40), nullable=False),
    sa.Column('objet_id', sa.String(length=64), nullable=True),
    sa.Column('dossier_id', sa.Integer(), nullable=True),
    sa.Column('avant', sa.JSON(), nullable=True),
    sa.Column('apres', sa.JSON(), nullable=True),
    sa.Column('adresse_ip', sa.String(length=45), nullable=True),
    sa.ForeignKeyConstraint(['dossier_id'], ['dossiers.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['utilisateur_id'], ['utilisateurs.id'], ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_journal_audit_action'), 'journal_audit', ['action'], unique=False)
    op.create_index(op.f('ix_journal_audit_cree_le'), 'journal_audit', ['cree_le'], unique=False)
    op.create_index(op.f('ix_journal_audit_dossier_id'), 'journal_audit', ['dossier_id'], unique=False)
    op.create_index('ix_journal_audit_objet', 'journal_audit', ['objet_type', 'objet_id'], unique=False)
    op.create_index(op.f('ix_journal_audit_utilisateur_id'), 'journal_audit', ['utilisateur_id'], unique=False)


def downgrade() -> None:
    op.drop_index(op.f('ix_journal_audit_utilisateur_id'), table_name='journal_audit')
    op.drop_index('ix_journal_audit_objet', table_name='journal_audit')
    op.drop_index(op.f('ix_journal_audit_dossier_id'), table_name='journal_audit')
    op.drop_index(op.f('ix_journal_audit_cree_le'), table_name='journal_audit')
    op.drop_index(op.f('ix_journal_audit_action'), table_name='journal_audit')
    op.drop_table('journal_audit')
