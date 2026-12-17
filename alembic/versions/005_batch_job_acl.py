"""Bind batch jobs to their initiating user and patient scope.

Revision ID: 005_batch_job_acl
Revises: 004_patient_access
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "005_batch_job_acl"
down_revision: Union[str, None] = "004_patient_access"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("batch_jobs", sa.Column("patient_ids_json", sa.Text(), nullable=True))
    op.add_column("batch_jobs", sa.Column("owner_user_id", sa.String(64), nullable=True))
    op.create_index("ix_batch_jobs_owner_user_id", "batch_jobs", ["owner_user_id"])


def downgrade() -> None:
    op.drop_index("ix_batch_jobs_owner_user_id", table_name="batch_jobs")
    op.drop_column("batch_jobs", "owner_user_id")
    op.drop_column("batch_jobs", "patient_ids_json")
