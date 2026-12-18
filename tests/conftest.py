"""Hermetic test environment: sqlite DB, local storage, scratch model dir (never data/models)."""

import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

_TMP = tempfile.mkdtemp(prefix="barekat-tests-")
os.environ.update(
    {
        "DATABASE_URL": f"sqlite:///{Path(_TMP).as_posix()}/test.db",
        "STORAGE_BACKEND": "local",
        "LOCAL_STORAGE_DIR": f"{Path(_TMP).as_posix()}/uploads",
        "MODEL_PATH": f"{Path(_TMP).as_posix()}/models",
        "AUTH_REQUIRED": "false",
        "SECRET_KEY": "unit-test-only-secret-key-0123456789-abcdefgh",
        "DEBUG": "false",
    }
)
