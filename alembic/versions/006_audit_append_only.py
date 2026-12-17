"""Protect audit rows from ordinary UPDATE, DELETE and TRUNCATE operations.

Revision ID: 006_audit_append_only
Revises: 005_batch_job_acl
"""
from typing import Sequence, Union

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
        op.execute(
            """
            DO $
            BEGIN
                IF EXISTS (
                    SELECT 1 FROM pg_roles
                    WHERE rolname = 'barekat_audit_owner'
                      AND (rolcanlogin OR rolsuper OR rolcreatedb OR rolcreaterole OR
                           rolreplication OR rolbypassrls)
                ) THEN
                    RAISE EXCEPTION 'barekat_audit_owner has unsafe role attributes';
                END IF;
                IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'barekat_audit_owner') THEN
                    CREATE ROLE barekat_audit_owner NOLOGIN NOSUPERUSER NOCREATEDB
                        NOCREATEROLE NOREPLICATION NOBYPASSRLS;
                END IF;
            END $
            """
        )
        op.execute("ALTER TABLE audit_logs OWNER TO barekat_audit_owner")
        op.execute("REVOKE ALL ON TABLE audit_logs FROM PUBLIC")
        op.execute(
            """
            DO $
            DECLARE
                app_role name := current_user;
                audit_seq text := pg_get_serial_sequence('public.audit_logs', 'id');
            BEGIN
                EXECUTE format('GRANT SELECT, INSERT ON TABLE public.audit_logs TO %I', app_role);
                IF audit_seq IS NULL THEN
                    RAISE EXCEPTION 'audit_logs identity sequence is missing';
                END IF;
                EXECUTE format('REVOKE ALL ON SEQUENCE %s FROM PUBLIC', audit_seq);
                EXECUTE format('GRANT USAGE, SELECT ON SEQUENCE %s TO %I', audit_seq, app_role);
            END $
            """
        )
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
