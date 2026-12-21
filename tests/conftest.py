"""Hermetic test environment: encrypted PHI, sqlite DB, local storage, scratch model dir."""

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
        "STORAGE_KEY_HMAC_SECRET": "cellforge-tests-storage-hmac-hmac-secret-32-bytes-minimum",
        "AUDIT_HMAC_SECRET": "cellforge-tests-audit-hmac-secret-32-bytes-minimum",
        "MODEL_PATH": f"{Path(_TMP).as_posix()}/models",
        "SECRET_KEY": "cellforge-tests-only-secret-key-32-bytes-minimum",
        "AUTH_REQUIRED": "true",
        "ALLOW_SELF_REGISTRATION": "false",
        "RATE_LIMIT_ENABLED": "false",
        "PHI_ENCRYPTION_ENABLED": "true",
        "PHI_ENCRYPTION_ACTIVE_KEY_ID": "test-v1",
        "PHI_ENCRYPTION_KEYS": '{"test-v1":"MDEyMzQ1Njc4OWFiY2RlZjAxMjM0NTY3ODlhYmNkZWY="}',
        "DEBUG": "false",
    }
)
