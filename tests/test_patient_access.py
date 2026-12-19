"""Patient-scoped access-control regression tests."""
import hashlib
import hmac
import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from barekat_cell_therapy.core.config import get_settings
from barekat_cell_therapy.core.database import Base
from barekat_cell_therapy.models.patient import Patient
from barekat_cell_therapy.models.patient_access import PatientAccess
from barekat_cell_therapy.models.user import AuditLog, User
from barekat_cell_therapy.services.audit import _safe_detail
from barekat_cell_therapy.services.patient_access import grant_patient_access, require_patient_access, revoke_patient_access

@pytest.fixture()
def db():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine)()
    session.add_all([
        User(user_id="USR_AAAAAAAAAA", email="owner@example.test", hashed_password="x", role="clinician"),
        User(user_id="USR_BBBBBBBBBB", email="other@example.test", hashed_password="x", role="scientist"),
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
    owner = db.query(User).filter_by(user_id="USR_AAAAAAAAAA").one()
    other = db.query(User).filter_by(user_id="USR_BBBBBBBBBB").one()
    db.add(PatientAccess(patient_id="PATIENT_A", user_id=owner.user_id, permission="manage", granted_by=owner.user_id))
    db.commit()
    require_patient_access(db, owner, "PATIENT_A")
    with pytest.raises(HTTPException) as denied:
        require_patient_access(db, other, "PATIENT_A")
    assert denied.value.status_code == 404
    grant_patient_access(db, "PATIENT_A", other.user_id, owner.user_id, "read")
    require_patient_access(db, other, "PATIENT_A")
    revoke_patient_access(db, "PATIENT_A", other.user_id, owner.user_id)
    with pytest.raises(HTTPException):
        require_patient_access(db, other, "PATIENT_A")

def test_legacy_patient_without_grant_is_denied(db, monkeypatch):
    monkeypatch.setattr(get_settings(), "auth_required", True)
    other = db.query(User).filter_by(user_id="USR_BBBBBBBBBB").one()
    with pytest.raises(HTTPException):
        require_patient_access(db, other, "PATIENT_B")

def test_manage_grant_requires_research_capable_role(db, monkeypatch):
    monkeypatch.setattr(get_settings(), "auth_required", True)
    owner = db.query(User).filter_by(user_id="USR_AAAAAAAAAA").one()
    viewer = User(
        user_id="USR_CCCCCCCCCC",
        email="viewer@example.test",
        hashed_password="x",
        role="viewer",
    )
    db.add(viewer)
    db.commit()

    with pytest.raises(HTTPException) as denied:
        grant_patient_access(db, "PATIENT_A", viewer.user_id, owner.user_id, "manage")
    assert denied.value.status_code == 422
    assert db.query(PatientAccess).filter_by(
        patient_id="PATIENT_A", user_id=viewer.user_id
    ).first() is None
    assert db.query(AuditLog).filter_by(action="patient.access_grant_denied").count() == 1


def test_read_grant_cannot_perform_write_operations(db, monkeypatch):
    monkeypatch.setattr(get_settings(), "auth_required", True)
    owner = db.query(User).filter_by(user_id="USR_AAAAAAAAAA").one()
    reader = db.query(User).filter_by(user_id="USR_BBBBBBBBBB").one()
    db.add(PatientAccess(patient_id="PATIENT_A", user_id=reader.user_id, permission="read", granted_by=owner.user_id))
    db.commit()
    require_patient_access(db, reader, "PATIENT_A", "read")
    with pytest.raises(HTTPException):
        require_patient_access(db, reader, "PATIENT_A", "manage")

def test_access_denials_are_audited(db, monkeypatch):
    monkeypatch.setattr(get_settings(), "auth_required", True)
    owner = db.query(User).filter_by(user_id="USR_AAAAAAAAAA").one()
    with pytest.raises(HTTPException):
        grant_patient_access(db, "PATIENT_A", owner.user_id, owner.user_id, "manage")
    with pytest.raises(HTTPException):
        revoke_patient_access(db, "PATIENT_A", "USR_CCCCCCCCCC", owner.user_id)
    actions = {r.action for r in db.query(AuditLog).all()}
    assert {"patient.access_grant_denied", "patient.access_revoke_denied"} <= actions

def test_audit_detail_allowlist_excludes_patient_data():
    assert _safe_detail({
        "target_user_id": "USR_0123456789",
        "permission": "manage",
        "patient_name": "PHI",
        "email": "private@example.test",
    }) == {"target_user_id": "USR_0123456789", "permission": "manage"}



def test_patient_audit_resource_identifier_is_hashed(db):
    from barekat_cell_therapy.services.audit import write_audit

    patient_ref = "CFP_0123456789abcdef0123456789abcdef"
    write_audit(
        db,
        action="patient.create",
        resource_type="patient",
        resource_id=patient_ref,
        actor_id="USR_AAAAAAAAAA",
    )
    row = db.query(AuditLog).filter_by(action="patient.create").one()
    key = get_settings().secret_key.encode("utf-8")
    message = b"cellforge:audit:patient:v1:" + patient_ref.encode("utf-8")
    expected = hmac.new(key, message, hashlib.sha256).hexdigest()
    assert row.resource_id == expected
    assert patient_ref not in row.resource_id
