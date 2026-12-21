"""One-time, transaction-safe initial administrator provisioning.

Run after database migrations:
    python scripts/create_admin.py --email admin@example.org --full-name "CellForge Admin"

The initial administrator is deliberately not created by a public HTTP endpoint.
"""

from __future__ import annotations

import argparse
import sys
import uuid
from getpass import getpass
from pathlib import Path

from sqlalchemy import text
from sqlalchemy.orm import Session

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from barekat_cell_therapy.core.database import SessionLocal  # noqa: E402
from barekat_cell_therapy.core.security import hash_password  # noqa: E402
from barekat_cell_therapy.models.user import User  # noqa: E402
from barekat_cell_therapy.services.audit import write_audit  # noqa: E402

POSTGRES_BOOTSTRAP_LOCK = 0x43454C4C464F5247


def create_initial_admin(db: Session, email: str, full_name: str, password: str) -> User:
    """Create exactly one initial admin while holding a database-level lock."""
    dialect = db.get_bind().dialect.name
    if dialect == "postgresql":
        db.execute(
            text("SELECT pg_advisory_xact_lock(:lock_id)"),
            {"lock_id": POSTGRES_BOOTSTRAP_LOCK},
        )
    elif dialect == "sqlite":
        # SQLite serializes writers; BEGIN IMMEDIATE reserves the write transaction.
        db.execute(text("BEGIN IMMEDIATE"))
    else:
        raise RuntimeError(
            f"Initial admin provisioning is unsupported for database dialect: {dialect}"
        )

    try:
        if db.query(User).count() != 0:
            raise RuntimeError("Admin bootstrap is one-time only: the users table is not empty")
        user = User(
            user_id=f"USR_{uuid.uuid4().hex[:10].upper()}",
            email=email.strip().lower(),
            full_name=full_name.strip(),
            hashed_password=hash_password(password),
            role="admin",
            is_active=True,
        )
        db.add(user)
        write_audit(
            db,
            "admin.bootstrap",
            "user",
            user.user_id,
            actor_id=user.user_id,
            detail={"provisioning": "one_time_cli"},
        )
        db.commit()
        db.refresh(user)
        return user
    except Exception:
        db.rollback()
        raise


def main() -> int:
    parser = argparse.ArgumentParser(description="Provision the first CellForge administrator.")
    parser.add_argument("--email", required=True)
    parser.add_argument("--full-name", default="CellForge Administrator")
    args = parser.parse_args()

    password = getpass("New administrator password (minimum 12 characters): ")
    confirm = getpass("Confirm password: ")
    if password != confirm:
        parser.error("Passwords do not match")
    if len(password) < 12:
        parser.error("Password must contain at least 12 characters")

    try:
        with SessionLocal() as db:
            user = create_initial_admin(db, args.email, args.full_name, password)
        print(f"Initial administrator created: {user.email} ({user.user_id})")
        return 0
    except Exception as exc:
        print(f"Administrator provisioning failed: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
