"""Database connection."""

from collections.abc import Generator

from sqlalchemy import create_engine, text
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from barekat_cell_therapy.core.config import get_settings

settings = get_settings()

_is_sqlite = settings.database_url.startswith("sqlite")
_engine_kwargs: dict = {"pool_pre_ping": True, "echo": settings.debug}
if _is_sqlite:
    # sqlite is used for hermetic integration/validation runs (no Postgres needed)
    _engine_kwargs["connect_args"] = {"check_same_thread": False, "timeout": 30}
else:
    _engine_kwargs.update(pool_size=10, max_overflow=20)

engine = create_engine(settings.database_url, **_engine_kwargs)

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


class Base(DeclarativeBase):
    pass


def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def _validate_database_role_metadata(row: dict, expected_role: str) -> None:
    """Reject production DB identities that can alter the audit trail."""
    if row.get("current_user") != expected_role:
        raise RuntimeError("DATABASE_URL user does not match APP_DATABASE_ROLE")
    privileged_flags = (
        "rolsuper",
        "rolcreatedb",
        "rolcreaterole",
        "rolreplication",
        "rolbypassrls",
    )
    if any(bool(row.get(flag)) for flag in privileged_flags):
        raise RuntimeError("Production application database role has administrative privileges")
    if row.get("audit_owner") != "barekat_audit_owner":
        raise RuntimeError("Audit table must be owned by the separate barekat_audit_owner role")
    required = ("can_select", "can_insert", "sequence_usage")
    if not all(bool(row.get(name)) for name in required):
        raise RuntimeError("Production application role is missing required audit read/insert privileges")
    forbidden = ("can_update", "can_delete", "can_truncate", "is_audit_owner")
    if any(bool(row.get(name)) for name in forbidden):
        raise RuntimeError("Production application role can mutate or own the audit trail")


def validate_production_database_role() -> None:
    """Verify the runtime database identity is least-privileged for audit integrity."""
    expected_role = get_settings().app_database_role
    query = text(
        """
        SELECT
            current_user AS current_user,
            r.rolsuper,
            r.rolcreatedb,
            r.rolcreaterole,
            r.rolreplication,
            r.rolbypassrls,
            pg_get_userbyid(c.relowner) AS audit_owner,
            has_table_privilege(current_user, 'public.audit_logs', 'SELECT') AS can_select,
            has_table_privilege(current_user, 'public.audit_logs', 'INSERT') AS can_insert,
            has_table_privilege(current_user, 'public.audit_logs', 'UPDATE') AS can_update,
            has_table_privilege(current_user, 'public.audit_logs', 'DELETE') AS can_delete,
            has_table_privilege(current_user, 'public.audit_logs', 'TRUNCATE') AS can_truncate,
            (pg_get_userbyid(c.relowner) = current_user) AS is_audit_owner,
            has_sequence_privilege(
                current_user,
                pg_get_serial_sequence('public.audit_logs', 'id'),
                'USAGE'
            ) AS sequence_usage
        FROM pg_roles r
        JOIN pg_class c ON c.relname = 'audit_logs'
        JOIN pg_namespace n ON n.oid = c.relnamespace AND n.nspname = 'public'
        WHERE r.rolname = current_user AND c.relkind = 'r'
        """
    )
    try:
        with engine.connect() as connection:
            row = connection.execute(query).mappings().first()
    except Exception as exc:
        raise RuntimeError(
            "Unable to verify production database role and audit privileges"
        ) from exc
    if row is None:
        raise RuntimeError("Production audit_logs table or database role is missing")
    _validate_database_role_metadata(dict(row), expected_role)
