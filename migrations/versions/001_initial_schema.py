"""Initial PostgreSQL schema migration

Revision ID: 001_initial_schema
Revises: 
Create Date: 2026-08-23 12:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '001_initial_schema'
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # 1. users table
    op.create_table(
        'users',
        sa.Column('id', sa.Integer(), nullable=False, primary_key=True),
        sa.Column('phone', sa.String(length=20), nullable=False),
        sa.Column('password_hash', sa.Text(), nullable=False),
        sa.Column('name', sa.String(length=255), nullable=True),
        sa.Column('profile_photo', sa.Text(), nullable=True),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('phone', name='uq_users_phone')
    )
    op.create_index('ix_users_phone', 'users', ['phone'], unique=True)

    # 2. department_admins table
    op.create_table(
        'department_admins',
        sa.Column('id', sa.Integer(), nullable=False, primary_key=True),
        sa.Column('email', sa.String(length=320), nullable=False),
        sa.Column('password_hash', sa.Text(), nullable=False),
        sa.Column('department', sa.String(length=120), nullable=True),
        sa.Column('role', sa.String(length=32), server_default='dept_admin', nullable=False),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('email', name='uq_department_admins_email')
    )
    op.create_index('ix_department_admins_email', 'department_admins', ['email'], unique=True)

    # 3. complaints table
    op.create_table(
        'complaints',
        sa.Column('id', sa.Integer(), nullable=False, primary_key=True),
        sa.Column('user_phone', sa.String(length=20), nullable=False),
        sa.Column('name', sa.String(length=255), nullable=True),
        sa.Column('phone', sa.String(length=20), nullable=True),
        sa.Column('district', sa.String(length=120), nullable=True),
        sa.Column('block', sa.String(length=120), nullable=True),
        sa.Column('gp', sa.String(length=120), nullable=True),
        sa.Column('village', sa.String(length=120), nullable=True),
        sa.Column('landmark', sa.Text(), nullable=True),
        sa.Column('pincode', sa.String(length=12), nullable=True),
        sa.Column('department', sa.String(length=120), nullable=True),
        sa.Column('complaint', sa.Text(), nullable=True),
        sa.Column('proof', sa.Text(), nullable=True),
        sa.Column('status', sa.String(length=32), server_default='Pending', nullable=False),
        sa.Column('admin_proof', sa.Text(), nullable=True),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('voice_proof', sa.Text(), nullable=True),
        sa.Column('latitude', sa.Float(), nullable=True),
        sa.Column('longitude', sa.Float(), nullable=True),
        sa.CheckConstraint(
            "status IN ('Pending', 'In Progress', 'Resolved', 'Rejected', 'Escalated')",
            name='ck_complaints_status'
        ),
        sa.CheckConstraint(
            'latitude IS NULL OR (latitude >= -90.0 AND latitude <= 90.0)',
            name='ck_complaints_latitude'
        ),
        sa.CheckConstraint(
            'longitude IS NULL OR (longitude >= -180.0 AND longitude <= 180.0)',
            name='ck_complaints_longitude'
        ),
        sa.ForeignKeyConstraint(['user_phone'], ['users.phone'], name='fk_complaints_user_phone', ondelete='RESTRICT'),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_complaints_user_phone_status', 'complaints', ['user_phone', 'status'])
    op.create_index('ix_complaints_department_status', 'complaints', ['department', 'status'])
    op.create_index('ix_complaints_updated_at', 'complaints', ['updated_at'])
    op.create_index('ix_complaints_district', 'complaints', ['district'])

    # 4. feedback table
    op.create_table(
        'feedback',
        sa.Column('id', sa.Integer(), nullable=False, primary_key=True),
        sa.Column('name', sa.String(length=255), nullable=False),
        sa.Column('email', sa.String(length=320), nullable=False),
        sa.Column('type', sa.String(length=120), nullable=False),
        sa.Column('rating', sa.SmallInteger(), nullable=False),
        sa.Column('message', sa.Text(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('CURRENT_TIMESTAMP'), nullable=False),
        sa.CheckConstraint('rating >= 1 AND rating <= 5', name='ck_feedback_rating'),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_feedback_type_rating', 'feedback', ['type', 'rating'])
    op.create_index('ix_feedback_created_at', 'feedback', ['created_at'])


def downgrade() -> None:
    op.drop_index('ix_feedback_created_at', table_name='feedback')
    op.drop_index('ix_feedback_type_rating', table_name='feedback')
    op.drop_table('feedback')

    op.drop_index('ix_complaints_district', table_name='complaints')
    op.drop_index('ix_complaints_updated_at', table_name='complaints')
    op.drop_index('ix_complaints_department_status', table_name='complaints')
    op.drop_index('ix_complaints_user_phone_status', table_name='complaints')
    op.drop_table('complaints')

    op.drop_index('ix_department_admins_email', table_name='department_admins')
    op.drop_table('department_admins')

    op.drop_index('ix_users_phone', table_name='users')
    op.drop_table('users')
