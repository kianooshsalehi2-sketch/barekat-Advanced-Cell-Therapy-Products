"""Hermetic test environment: sqlite DB, local storage, scratch model dir (never data/models)."""

import os

import pytest
import tempfile
from pathlib import Path

_TMP = tempfile.mkdtemp(prefix="barekat-tests-")
os.environ.update(
    {
        "DATABASE_URL": f"sqlite:///{Path(_TMP).as_posix()}/test.db",
        "STORAGE_BACKEND": "local",
        "LOCAL_STORAGE_DIR": f"{Path(_TMP).as_posix()}/uploads",
        "MODEL_PATH": f"{Path(_TMP).as_posix()}/models",
        "AUTH_REQUIRED": "false",
        "DEBUG": "false",
        "BOOTSTRAP_ADMIN_TOKEN": "test-only-bootstrap-token",
    }
)


@pytest.fixture(autouse=True)
def isolate_local_login_rate_limit_state():
    """Keep process-local development rate-limit counters isolated per test."""
    from barekat_cell_therapy.core.rate_limit import reset_local_rate_limit_state

    reset_local_rate_limit_state()
    yield
    reset_local_rate_limit_state()
