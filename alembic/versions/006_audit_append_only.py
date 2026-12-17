"""Protect audit rows from ordinary UPDATE, DELETE and TRUNCATE operations.

Revision ID: 006_audit_append_only
Revises: 005_batch_job_acl
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "006_audit_append_only"
down_revision: Union[str, None] = "005_batch_job_acl"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.execute(
            """
            CREATE OR REPLACE FUNCTION prevent_audit_log_mutation()
            RETURNS trigger AS $$
            BEGIN
                RAISE EXCEPTION 'audit_logs is append-only';
            END;
            $$ LANGUAGE plpgsql
            """
        )
        op.execute(
            """
            CREATE TRIGGER audit_logs_no_update_delete
            BEFORE UPDATE OR DELETE ON audit_logs
            FOR EACH ROW EXECUTE FUNCTION prevent_audit_log_mutation()
            """
        )
        op.execute(
            """
            CREATE TRIGGER audit_logs_no_truncate
            BEFORE TRUNCATE ON audit_logs
            FOR EACH STATEMENT EXECUTE FUNCTION prevent_audit_log_mutation()
            """
        )
        # Keep the application database role separate from the audit table owner.
        owner_role = bind.execute(
            sa.text("SELECT rolsuper, rolcreatedb, rolcreaterole, rolreplication, rolbypassrls, rolcanlogin FROM pg_roles WHERE rolname = :name"),
            {"name": "barekat_audit_owner"},
        ).first()
        if owner_role is None:
            op.execute(
                "CREATE ROLE barekat_audit_owner NOLOGIN NOSUPERUSER NOCREATEDB "
                "NOCREATEROLE NOREPLICATION NOBYPASSRLS"
            )
        elif any(owner_role):
            raise RuntimeError("barekat_audit_owner has unsafe role attributes")

        op.execute("ALTER TABLE audit_logs OWNER TO barekat_audit_owner")
        op.execute("REVOKE ALL ON TABLE audit_logs FROM PUBLIC")
        op.execute("GRANT SELECT, INSERT ON TABLE audit_logs TO CURRENT_USER")
        sequence_name = bind.execute(
            sa.text(
                "SELECT format('%I.%I', n.nspname, c.relname) "
                "FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace "
                "WHERE c.oid = pg_get_serial_sequence('public.audit_logs', 'id')::regclass"
            )
        ).scalar_one_or_none()
        if not sequence_name:
            raise RuntimeError("audit_logs identity sequence is missing")
        op.execute(f"REVOKE ALL ON SEQUENCE {sequence_name} FROM PUBLIC")
        op.execute(f"GRANT USAGE, SELECT ON SEQUENCE {sequence_name} TO CURRENT_USER")
    elif bind.dialect.name == "sqlite":
        op.execute(
            """
            CREATE TRIGGER audit_logs_no_update
            BEFORE UPDATE ON audit_logs
            BEGIN SELECT RAISE(ABORT, 'audit_logs is append-only'); END
            """
        )
        op.execute(
            """
            CREATE TRIGGER audit_logs_no_delete
            BEFORE DELETE ON audit_logs
            BEGIN SELECT RAISE(ABORT, 'audit_logs is append-only'); END
            """
        )
    else:
        raise RuntimeError(
            f"Audit append-only migration is not validated for {bind.dialect.name}"
        )


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.execute("DROP TRIGGER IF EXISTS audit_logs_no_update_delete ON audit_logs")
        op.execute("DROP TRIGGER IF EXISTS audit_logs_no_truncate ON audit_logs")
        op.execute("DROP FUNCTION IF EXISTS prevent_audit_log_mutation()")
    elif bind.dialect.name == "sqlite":
        op.execute("DROP TRIGGER IF EXISTS audit_logs_no_update")
        op.execute("DROP TRIGGER IF EXISTS audit_logs_no_delete")
    else:
        raise RuntimeError(
            f"Audit append-only downgrade is not validated for {bind.dialect.name}"
        )
