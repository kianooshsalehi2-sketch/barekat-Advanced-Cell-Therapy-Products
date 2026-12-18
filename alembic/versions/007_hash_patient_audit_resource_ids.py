"""Hash historical patient-scoped audit resource identifiers.
Revision ID: 007_patient_audit_pseudonyms
Revises: 006_batch_job_acl
"""
import hashlib
import hmac
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "007_patient_audit_pseudonyms"
down_revision: Union[str, None] = "006_batch_job_acl"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

def upgrade() -> None:
    """Replace historical cleartext patient resource IDs with non-reversible digests."""
    from barekat_cell_therapy.core.config import get_settings

    key = get_settings().secret_key.encode("utf-8")
    connection = op.get_bind()
    rows = connection.execute(
        sa.text(
            "SELECT id, resource_id FROM audit_logs "
            "WHERE resource_type = :resource_type AND resource_id IS NOT NULL"
        ),
        {"resource_type": "patient"},
    ).fetchall()

    for row in rows:
        resource_id = str(row.resource_id)
        message = b"cellforge:audit:patient:v1:" + resource_id.encode("utf-8")
        digest = hmac.new(key, message, hashlib.sha256).hexdigest()
        connection.execute(
            sa.text("UPDATE audit_logs SET resource_id = :digest WHERE id = :row_id"),
            {"digest": digest, "row_id": row.id},
        )


def downgrade() -> None:
    """Intentionally irreversible: original patient identifiers are not recoverable."""
    pass
