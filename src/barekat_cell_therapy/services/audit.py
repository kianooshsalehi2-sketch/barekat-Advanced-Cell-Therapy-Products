"""Audit event logging with conservative structured-detail redaction."""
from __future__ import annotations

import json
import re

from sqlalchemy.orm import Session

from barekat_cell_therapy.core.config import get_settings
from barekat_cell_therapy.models.user import AuditLog

_ALLOWED_REASONS = {
    "invalid_credentials",
    "bootstrap_authorization_failed",
    "bootstrap_role_invalid",
    "missing_patient_grant",
    "insufficient_patient_permission",
    "invalid_patient_permission",
    "self_grant_attempt",
    "patient_not_found",
    "inactive_target_user",
    "no_active_patient_grant",
}
_MODEL_VERSION = re.compile(r"^[A-Za-z0-9._-]{1,48}$")
_USER_ID = re.compile(r"^USR_[A-Fa-f0-9]{10}$")


def _safe_detail(detail: dict | None) -> dict:
    """Allow only non-user-controlled security metadata; drop arbitrary payload values."""
    if not isinstance(detail, dict):
        return {}
    safe: dict[str, str | int | float | bool] = {}
    reason = detail.get("reason")
    if isinstance(reason, str) and reason in _ALLOWED_REASONS:
        safe["reason"] = reason
    model_version = detail.get("model_version")
    if isinstance(model_version, str) and _MODEL_VERSION.fullmatch(model_version):
        safe["model_version"] = model_version
    count = detail.get("count")
    if isinstance(count, int) and 0 <= count <= 1_000_000:
        safe["count"] = count
    permission = detail.get("permission")
    if isinstance(permission, str) and permission in {"read", "manage"}:
        safe["permission"] = permission
    target_user_id = detail.get("target_user_id")
    if isinstance(target_user_id, str) and _USER_ID.fullmatch(target_user_id):
        safe["target_user_id"] = target_user_id
    status = detail.get("status")
    if isinstance(status, int) and 100 <= status <= 599:
        safe["status"] = status
    return safe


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
    row = AuditLog(
        actor_id=actor_id,
        action=action,
        resource_type=resource_type,
        resource_id=resource_id,
        detail_json=json.dumps(_safe_detail(detail), ensure_ascii=False),
    )
    db.add(row)
    if commit:
        db.commit()
