"""Privacy-safe audit event logging."""

from __future__ import annotations

import hashlib
import hmac
import json

from sqlalchemy.orm import Session

from barekat_cell_therapy.core.config import get_settings
from barekat_cell_therapy.models.user import AuditLog

# Audit metadata is intentionally limited to operational fields that do not identify a patient
# or disclose clinical attributes. Unknown/detail fields are dropped rather than copied.
SAFE_DETAIL_KEYS = frozenset({
    "inference_source",
    "model_version",
    "provisioning",
    "old_key_sha256",
    "new_key_sha256",
    "role",
})


def _opaque_resource_id(resource_type: str, resource_id: str | None) -> str | None:
    if resource_id is None:
        return None
    secret = get_settings().audit_hmac_secret.encode("utf-8")
    if len(secret) < 32:
        raise ValueError("AUDIT_HMAC_SECRET must contain at least 32 bytes")
    message = resource_type.encode("utf-8") + b"\\x00" + resource_id.encode("utf-8")
    return hmac.new(secret, message, hashlib.sha256).hexdigest()


def _safe_detail(detail: dict | None) -> dict:
    if not isinstance(detail, dict):
        return {}
    safe = {}
    for key in SAFE_DETAIL_KEYS:
        value = detail.get(key)
        if isinstance(value, (str, int, float, bool)) and (not isinstance(value, str) or len(value) <= 128):
            safe[key] = value
    return safe


def write_audit(
    db: Session,
    action: str,
    resource_type: str,
    resource_id: str | None = None,
    actor_id: str | None = None,
    detail: dict | None = None,
) -> None:
    settings = get_settings()
    if not settings.audit_log_enabled:
        return
    row = AuditLog(
        actor_id=actor_id,
        action=action,
        resource_type=resource_type,
        resource_id=_opaque_resource_id(resource_type, resource_id),
        detail_json=json.dumps(_safe_detail(detail), ensure_ascii=False),
    )
    db.add(row)
