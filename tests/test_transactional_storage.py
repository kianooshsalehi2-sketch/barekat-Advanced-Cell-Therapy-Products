"""Regression tests for DB/object-storage transaction compensation."""

from types import SimpleNamespace

import pytest

from barekat_cell_therapy.core import storage as storage_module
from barekat_cell_therapy.services import therapy
from barekat_cell_therapy.schemas import TherapyPlanRequest


class FakeSession:
    def __init__(self, fail_commit: bool = False):
        self.info = {}
        self.fail_commit = fail_commit
        self.commit_count = 0
        self.rollback_count = 0

    def commit(self):
        self.commit_count += 1
        if self.fail_commit:
            raise RuntimeError("simulated commit failure")

    def rollback(self):
        self.rollback_count += 1


def local_storage(tmp_path):
    storage = storage_module.StorageService()
    storage.local_only = True
    storage.local_dir = tmp_path
    return storage


def test_pending_storage_upload_is_removed_after_confirmed_db_rollback(tmp_path, monkeypatch):
    storage = local_storage(tmp_path)
    session = FakeSession()
    key = storage.profile_key("TXN_PATIENT_001", "version-1")

    monkeypatch.setattr(therapy, "_object_is_referenced", lambda object_key: False)
    therapy._upload_json_for_transaction(
        session,
        storage,
        {"patient_id": "TXN_PATIENT_001", "test_fixture": True},
        key,
    )
    path = storage._local_path(key)
    assert path.is_file()

    therapy._rollback_with_storage_cleanup(session)

    assert session.rollback_count == 1
    assert not path.exists()
    assert therapy._PENDING_STORAGE_UPLOADS not in session.info


def test_pending_storage_upload_is_retained_after_successful_db_commit(tmp_path):
    storage = local_storage(tmp_path)
    session = FakeSession()
    key = storage.profile_key("TXN_PATIENT_002", "version-2")

    therapy._upload_json_for_transaction(
        session,
        storage,
        {"patient_id": "TXN_PATIENT_002", "test_fixture": True},
        key,
    )
    path = storage._local_path(key)
    assert path.is_file()

    therapy._commit_with_storage_cleanup(session)

    assert session.commit_count == 1
    assert path.is_file()
    assert therapy._PENDING_STORAGE_UPLOADS not in session.info


def test_failed_commit_compensates_only_when_fresh_db_check_proves_unreferenced(
    tmp_path, monkeypatch
):
    storage = local_storage(tmp_path)
    session = FakeSession(fail_commit=True)
    key = storage.profile_key("TXN_PATIENT_003", "version-3")

    monkeypatch.setattr(therapy, "_object_is_referenced", lambda object_key: False)
    therapy._upload_json_for_transaction(
        session,
        storage,
        {"patient_id": "TXN_PATIENT_003", "test_fixture": True},
        key,
    )
    path = storage._local_path(key)

    with pytest.raises(RuntimeError, match="simulated commit failure"):
        therapy._commit_with_storage_cleanup(session)

    assert session.rollback_count == 1
    assert not path.exists()
    assert therapy._PENDING_STORAGE_UPLOADS not in session.info


def test_ambiguous_commit_keeps_object_when_reference_check_fails_closed(tmp_path, monkeypatch):
    storage = local_storage(tmp_path)
    session = FakeSession(fail_commit=True)
    key = storage.profile_key("TXN_PATIENT_004", "version-4")

    # Simulate a commit whose outcome cannot be established from a fresh DB connection.
    monkeypatch.setattr(therapy, "_object_is_referenced", lambda object_key: True)
    therapy._upload_json_for_transaction(
        session,
        storage,
        {"patient_id": "TXN_PATIENT_004", "test_fixture": True},
        key,
    )
    path = storage._local_path(key)

    with pytest.raises(RuntimeError, match="simulated commit failure"):
        therapy._commit_with_storage_cleanup(session)

    assert path.is_file()
    assert therapy._PENDING_STORAGE_UPLOADS not in session.info


def test_therapy_plan_uses_one_commit_for_design_simulation_and_protocol(monkeypatch):
    session = FakeSession()
    observed = []

    def create_design(db, payload, actor_id=None, *, commit=True):
        observed.append(("design", commit))
        return SimpleNamespace(design_id="DESIGN_TXN_001")

    def run_simulation(db, payload, actor_id=None, *, commit=True):
        observed.append(("simulation", commit))
        return SimpleNamespace(predicted_response=True)

    def create_protocol(db, payload, actor_id=None, *, commit=True):
        observed.append(("protocol", commit))
        return SimpleNamespace(protocol_id="PROTOCOL_TXN_001")

    monkeypatch.setattr(therapy, "create_car_design", create_design)
    monkeypatch.setattr(therapy, "run_simulation", run_simulation)
    monkeypatch.setattr(therapy, "create_protocol", create_protocol)
    monkeypatch.setattr(therapy, "_increment_simulation_metric", lambda outcome: None)
    monkeypatch.setattr(
        therapy,
        "TherapyPlanResponse",
        lambda **kwargs: SimpleNamespace(**kwargs),
    )

    result = therapy.create_therapy_plan(
        session,
        TherapyPlanRequest(patient_id="TXN_PATIENT_005", target_antigen="CD19"),
        actor_id="USR_TXN_001",
    )

    assert observed == [
        ("design", False),
        ("simulation", False),
        ("protocol", False),
    ]
    assert session.commit_count == 1
    assert session.rollback_count == 0
    assert result.design.design_id == "DESIGN_TXN_001"
    assert result.simulation.predicted_response is True
    assert result.protocol.protocol_id == "PROTOCOL_TXN_001"


def test_therapy_plan_rolls_back_if_any_stage_fails(monkeypatch):
    session = FakeSession()

    monkeypatch.setattr(
        therapy,
        "create_car_design",
        lambda db, payload, actor_id=None, *, commit=True: SimpleNamespace(
            design_id="DESIGN_TXN_002"
        ),
    )
    monkeypatch.setattr(
        therapy,
        "run_simulation",
        lambda db, payload, actor_id=None, *, commit=True: SimpleNamespace(
            predicted_response=True
        ),
    )

    def fail_protocol(db, payload, actor_id=None, *, commit=True):
        raise RuntimeError("simulated protocol failure")

    monkeypatch.setattr(therapy, "create_protocol", fail_protocol)

    with pytest.raises(RuntimeError, match="simulated protocol failure"):
        therapy.create_therapy_plan(
            session,
            TherapyPlanRequest(patient_id="TXN_PATIENT_006", target_antigen="CD19"),
            actor_id="USR_TXN_002",
        )

    assert session.commit_count == 0
    assert session.rollback_count == 1


def test_object_version_ids_prevent_same_patient_profile_key_overwrite():
    storage = storage_module.StorageService()
    first = storage.profile_key("TXN_PATIENT_007", "write-one")
    second = storage.profile_key("TXN_PATIENT_007", "write-two")
    assert first != second
