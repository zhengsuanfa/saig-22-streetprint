"""SAIG integration: ai_calls audit table, design_versions.ai_meta

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-19 11:05:00
"""
from alembic import op
import sqlalchemy as sa


revision = '0002'
down_revision = '0001'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'ai_calls',
        sa.Column('id', sa.String(length=40), nullable=False),
        sa.Column('env', sa.String(length=8), nullable=False),
        sa.Column('kind', sa.String(length=12), nullable=False),
        sa.Column('purpose', sa.String(length=40), nullable=False),
        sa.Column('model', sa.String(length=80), nullable=False),
        sa.Column('request_id', sa.String(length=64), nullable=False),
        sa.Column('upstream_request_id', sa.String(length=160), nullable=False),
        sa.Column('owner_id', sa.String(length=40), nullable=True),
        sa.Column('project_id', sa.String(length=40), nullable=True),
        sa.Column('job_id', sa.String(length=40), nullable=True),
        sa.Column('status', sa.String(length=16), nullable=False),
        sa.Column('http_status', sa.Integer(), nullable=True),
        sa.Column('error_kind', sa.String(length=24), nullable=False),
        sa.Column('attempts', sa.Integer(), nullable=False),
        sa.Column('latency_ms', sa.Integer(), nullable=False),
        sa.Column('prompt_chars', sa.Integer(), nullable=False),
        sa.Column('usage', sa.JSON(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint('id'),
    )
    with op.batch_alter_table('ai_calls') as b:
        b.create_index('ix_ai_calls_request_id', ['request_id'])
        b.create_index('ix_ai_calls_owner_id', ['owner_id'])
        b.create_index('ix_ai_calls_project_id', ['project_id'])
        b.create_index('ix_ai_calls_created_at', ['created_at'])
    with op.batch_alter_table('design_versions') as b:
        b.add_column(sa.Column('ai_meta', sa.JSON(), nullable=True))


def downgrade():
    with op.batch_alter_table('design_versions') as b:
        b.drop_column('ai_meta')
    op.drop_table('ai_calls')
