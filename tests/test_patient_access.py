"""Patient-scoped access-control regression tests."""
import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from barekat_cell_therapy.core.config import get_settings
from barekat_cell_therapy.core.database import Base
from barekat_cell_therapy.models.patient import Patient
from barekat_cell_therapy.models.patient_access import PatientAccess
from barekat_cell_therapy.models.user import User
from barekat_cell_therapy.services.patient_access import (
    grant_patient_access, require_patient_access, revoke_patient_access,
)


@pytest.fixture()
def db():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine)()
    session.add_all([
        User(user_id="USR_OWNER", email="owner@example.test", hashed_password="x", role="clinician"),
        User(user_id="USR_OTHER", email="other@example.test", hashed_password="x", role="scientist"),
        Patient(patient_id="PATIENT_A", status="registered"),
        Patient(patient_id="PATIENT_B", status="registered"),
    ])
    session.commit()
    yield session
    session.close()
    Base.metadata.drop_all(engine)
    engine.dispose()


def test_patient_isolation_and_explicit_grant_revoke(db, monkeypatch):
    monkeypatch.setattr(get_settings(), "auth_required", True)
    owner = db.query(User).filter_by(user_id="USR_OWNER").one()
    other = db.query(User).filter_by(user_id="USR_OTHER").one()

    db.add(PatientAccess(
        patient_id="PATIENT_A", user_id=owner.user_id,
        permission="manage", granted_by=owner.user_id,
    ))
    db.commit()

    require_patient_access(db, owner, "PATIENT_A")
    with pytest.raises(HTTPException) as denied:
        require_patient_access(db, other, "PATIENT_A")
    assert denied.value.status_code == 404

    grant_patient_access(db, "PATIENT_A", other.user_id, owner.user_id, "read")
    require_patient_access(db, other, "PATIENT_A")

    revoke_patient_access(db, "PATIENT_A", other.user_id, owner.user_id)
    with pytest.raises(HTTPException) as revoked:
        require_patient_access(db, other, "PATIENT_A")
    assert revoked.value.status_code == 404


def test_legacy_patient_without_grant_is_denied(db, monkeypatch):
    monkeypatch.setattr(get_settings(), "auth_required", True)
    other = db.query(User).filter_by(user_id="USR_OTHER").one()
    with pytest.raises(HTTPException) as denied:
        require_patient_access(db, other, "PATIENT_B")
    assert denied.value.status_code == 404


def test_unknown_patient_returns_not_found(db, monkeypatch):
    monkeypatch.setattr(get_settings(), "auth_required", True)
    owner = db.query(User).filter_by(user_id="USR_OWNER").one()
    with pytest.raises(HTTPException) as missing:
        require_patient_access(db, owner, "NO_SUCH_PATIENT")
    assert missing.value.status_code == 404


def test_read_grant_cannot_perform_write_operations(db, monkeypatch):
    monkeypatch.setattr(get_settings(), "auth_required", True)
    owner = db.query(User).filter_by(user_id="USR_OWNER").one()
    reader = db.query(User).filter_by(user_id="USR_OTHER").one()
    db.add(PatientAccess(
        patient_id="PATIENT_A", user_id=reader.user_id,
        permission="read", granted_by=owner.user_id,
    ))
    db.commit()

    require_patient_access(db, reader, "PATIENT_A", "read")
    with pytest.raises(HTTPException) as denied:
        require_patient_access(db, reader, "PATIENT_A", "manage")
    assert denied.value.status_code == 404


def test_patient_grant_audit_keeps_only_safe_target_identity_and_permission():
    from barekat_cell_therapy.services.audit import _safe_detail

    assert _safe_detail({
        "target_user_id": "USR_0123456789",
        "permission": "manage",
        "patient_name": "PHI must be dropped",
        "email": "private@example.test",
    }) == {
        "target_user_id": "USR_0123456789",
        "permission": "manage",
    }


def test_admin_cannot_grant_patient_access_to_self(db):
    with pytest.raises(HTTPException) as denied:
        grant_patient_access(db, "PATIENT_A", "USR_OWNER", "USR_OWNER", "manage")
    assert denied.value.status_code == 403


def test_unknown_required_patient_permission_fails_closed(db, monkeypatch):
    monkeypatch.setattr(get_settings(), "auth_required", True)
    owner = db.query(User).filter_by(user_id="USR_OWNER").one()
    with pytest.raises(ValueError, match="Invalid required patient permission"):
        require_patient_access(db, owner, "PATIENT_A", "write-all")


def test_grant_and_audit_insert_roll_back_together_on_commit_failure(db, monkeypatch):
    owner = db.query(User).filter_by(user_id="USR_OWNER").one()
    original_rollback = db.rollback

    def fail_commit():
        raise RuntimeError("simulated audit insert failure")

    monkeypatch.setattr(db, "commit", fail_commit)
    with pytest.raises(RuntimeError, match="audit insert failure"):
        grant_patient_access(db, "PATIENT_A", "USR_OTHER", owner.user_id, "read")
    original_rollback()
    assert db.query(PatientAccess).filter_by(
        patient_id="PATIENT_A", user_id="USR_OTHER"
    ).first() is None


def test_revoke_and_audit_insert_roll_back_together_on_commit_failure(db, monkeypatch):
    owner = db.query(User).filter_by(user_id="USR_OWNER").one()
    grant = PatientAccess(
        patient_id="PATIENT_A", user_id="USR_OTHER",
        permission="read", granted_by=owner.user_id,
    )
    db.add(grant)
    db.commit()
    original_rollback = db.rollback

    def fail_commit():
        raise RuntimeError("simulated audit insert failure")

    monkeypatch.setattr(db, "commit", fail_commit)
    with pytest.raises(RuntimeError, match="audit insert failure"):
        revoke_patient_access(db, "PATIENT_A", "USR_OTHER", owner.user_id)
    original_rollback()
    refreshed = db.query(PatientAccess).filter_by(
        patient_id="PATIENT_A", user_id="USR_OTHER"
    ).one()
    assert refreshed.revoked_at is None


def test_denied_grant_and_revoke_attempts_are_audited(db, monkeypatch):
    from barekat_cell_therapy.models.user import AuditLog

    monkeypatch.setattr(get_settings(), "auth_required", True)
    owner = db.query(User).filter_by(user_id="USR_OWNER").one()

    with pytest.raises(HTTPException) as self_grant:
        grant_patient_access(
            db, "PATIENT_A", owner.user_id, owner.user_id, "manage"
        )
    assert self_grant.value.status_code == 403

    with pytest.raises(HTTPException) as missing_revoke:
        revoke_patient_access(
            db, "PATIENT_A", "USR_0123456789", owner.user_id
        )
    assert missing_revoke.value.status_code == 404

    actions = [row.action for row in db.query(AuditLog).all()]
    assert "patient.access_grant_denied" in actions
    assert "patient.access_revoke_denied" in actions
