"""Tests for one-time administrator bootstrap provisioning."""

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from barekat_cell_therapy.core.database import Base
from barekat_cell_therapy.models import user as _user  # noqa: F401
from scripts.create_admin import create_initial_admin


def test_initial_admin_is_created_once_under_sqlite_write_lock():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    session_factory = sessionmaker(bind=engine, autocommit=False, autoflush=False)

    try:
        with session_factory() as db:
            admin = create_initial_admin(
                db,
                "root@cellforge.test",
                "CellForge Root",
                "a-long-test-password",
            )
            assert admin.role == "admin"
            assert admin.email == "root@cellforge.test"

            with pytest.raises(RuntimeError, match="one-time only"):
                create_initial_admin(
                    db,
                    "second@cellforge.test",
                    "Second Root",
                    "another-long-test-password",
                )
    finally:
        Base.metadata.drop_all(engine)
        engine.dispose()
