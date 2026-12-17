"""Prepare PHI columns for authenticated ciphertext envelopes.

Revision ID: 003
Revises: 002

This schema migration changes encrypted numeric and short-string columns to TEXT.
It does NOT encrypt existing records. Run scripts/migrate_phi_encryption.py only
after taking and verifying a restorable database/object-store backup.
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "003"
down_revision: Union[str, None] = "002"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_COLUMNS = {
    "patients": {"best_target_antigen": sa.String(length=32)},
    "car_designs": {
        "target_antigen": sa.String(length=32),
        "scfv_affinity": sa.Float(),
        "costimulatory_domains": sa.String(length=128),
    },
    "simulations": {
        "response_probability": sa.Float(),
        "predicted_response": sa.Boolean(),
        "crs_grade": sa.Integer(),
        "neurotoxicity_risk": sa.Float(),
        "efficacy_score": sa.Float(),
        "safety_score": sa.Float(),
    },
    "production_protocols": {
        "vector_type": sa.String(length=32),
        "transduction_efficiency": sa.Float(),
        "target_cell_dose": sa.Float(),
    },
}


def upgrade() -> None:
    for table, columns in _COLUMNS.items():
        with op.batch_alter_table(table) as batch:
            for column, old_type in columns.items():
                batch.alter_column(
                    column,
                    existing_type=old_type,
                    type_=sa.Text(),
                    postgresql_using=f'"{column}"::text',
                )


def downgrade() -> None:
    raise RuntimeError(
        "Revision 003 is intentionally irreversible: encrypted PHI ciphertext cannot "
        "be safely cast back to the original numeric/boolean column types. Restore a "
        "pre-migration backup instead of downgrading an encrypted database."
    )
