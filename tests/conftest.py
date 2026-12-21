"""Hermetic test environment: sqlite DB, local storage, scratch model dir (never data/models)."""

import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

_TMP = tempfile.mkdtemp(prefix="cellforge-tests-")
os.environ.update(
    {
        "APP_ENV": "development",
        "DATABASE_URL": f"sqlite:///{Path(_TMP).as_posix()}/test.db",
        "STORAGE_BACKEND": "local",
        "LOCAL_STORAGE_DIR": f"{Path(_TMP).as_posix()}/uploads",
        "MODEL_PATH": f"{Path(_TMP).as_posix()}/models",
        "SECRET_KEY": "cellforge-tests-only-secret-key-32-bytes-minimum",
        "AUTH_REQUIRED": "true",
        "ALLOW_SELF_REGISTRATION": "false",
        "DEBUG": "false",
    }
)
