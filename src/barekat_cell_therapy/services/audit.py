"""Audit event logging with conservative structured-detail redaction."""
from __future__ import annotations
import hashlib
import hmac
import json
import re
from sqlalchemy.orm import Session
from barekat_cell_therapy.core.config import get_settings
from barekat_cell_therapy.models.user import AuditLog

_ALLOWED_REASONS = {
    "invalid_credentials", "bootstrap_authorization_failed", "bootstrap_role_invalid",
    "missing_patient_grant", "insufficient_patient_permission", "invalid_patient_permission",
    "self_grant_attempt", "patient_not_found", "inactive_target_user", "no_active_patient_grant",
}
_MODEL_VERSION = re.compile(r"^[A-Za-z0-9._-]{1,48}$")
_USER_ID = re.compile(r"^USR_[A-Fa-f0-9]{10}$")

def _safe_detail(detail: dict | None) -> dict:
    """Allow only non-user-controlled security metadata; discard PHI and arbitrary values."""
    if not isinstance(detail, dict):
        return {}
    safe: dict[str, str | int | float | bool] = {}
    reason = detail.get("reason")
    if isinstance(reason, str) and reason in _ALLOWED_REASONS:
        safe["reason"] = reason
    version = detail.get("model_version")
    if isinstance(version, str) and _MODEL_VERSION.fullmatch(version):
        safe["model_version"] = version
    count = detail.get("count")
    if isinstance(count, int) and not isinstance(count, bool) and 0 <= count <= 1_000_000:
        safe["count"] = count
    permission = detail.get("permission")
    if isinstance(permission, str) and permission in {"read", "manage"}:
        safe["permission"] = permission
    target = detail.get("target_user_id")
    if isinstance(target, str) and _USER_ID.fullmatch(target):
        safe["target_user_id"] = target
    status = detail.get("status")
    if isinstance(status, int) and not isinstance(status, bool) and 100 <= status <= 599:
        safe["status"] = status
    return safe

def _safe_resource_id(resource_type: str, resource_id: str | None) -> str | None:
    """Key patient audit references to prevent dictionary attacks on legacy identifiers."""
    if resource_id is None:
        return None
    if resource_type == "patient":
        key = get_settings().secret_key.encode("utf-8")
        message = b"cellforge:audit:patient:v1:" + resource_id.encode("utf-8")
        return hmac.new(key, message, hashlib.sha256).hexdigest()
    return resource_id


def write_audit(
    db: Session,
    action: str,
    resource_type: str,
    resource_id: str | None = None,
    actor_id: str | None = None,
    detail: dict | None = None,
    *,
    commit: bool = True,
) -> None:
    settings = get_settings()
    if not settings.audit_log_enabled:
        return
    db.add(AuditLog(
        actor_id=actor_id,
        action=action,
        resource_type=resource_type,
        resource_id=_safe_resource_id(resource_type, resource_id),
        detail_json=json.dumps(_safe_detail(detail), ensure_ascii=False),
    ))
    if commit:
        db.commit()
