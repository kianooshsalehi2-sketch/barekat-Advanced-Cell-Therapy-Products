"""Tests for the bounded Celery integration smoke task."""

import json

import pytest

from barekat_cell_therapy.core.phi import encrypt_value

from barekat_cell_therapy.tasks.tasks import integration_smoke
import barekat_cell_therapy.tasks as task_module
from barekat_cell_therapy.models.patient import BatchJob
from barekat_cell_therapy.models.project import Project
from barekat_cell_therapy.models.workspace import Workspace
from barekat_cell_therapy.schemas import SimulationRequest
from barekat_cell_therapy.services import therapy as therapy_service


def test_integration_smoke_task_returns_json_safe_payload() -> None:
    payload = {"run_id": "unit-test", "purpose": "compose-integration"}
    assert integration_smoke.run(payload) == {"status": "ok", "payload": payload}


def test_integration_smoke_task_rejects_non_object_payload() -> None:
    with pytest.raises(TypeError, match="JSON object"):
        integration_smoke.run("not-an-object")



class _FakeQuery:
    def __init__(self, row):
        self.row = row

    def filter(self, *args):
        return self

    def first(self):
        return self.row


class _FakeSession:
    def __init__(self, rows):
        self.rows = rows
        self.closed = False
        self.commits = 0

    def query(self, model):
        return _FakeQuery(self.rows.get(model))

    def commit(self):
        self.commits += 1

    def close(self):
        self.closed = True


def test_batch_task_fails_closed_when_job_project_does_not_match(monkeypatch):
    job = type("Job", (), {
        "project_id": "PRJ_OTHER",
        "status": "pending",
        "results_json": None,
    })()
    db = _FakeSession({BatchJob: job})
    monkeypatch.setattr(task_module, "SessionLocal", lambda: db)

    with pytest.raises(ValueError, match="does not belong to the requested project"):
        task_module.batch_simulate_task.run("JOB_1", encrypt_value(json.dumps(["PATIENT_1"]), "celery:batch:JOB_1"), "PRJ_EXPECTED")

    assert job.status == "failed"
    assert "does not belong" in job.results_json
    assert db.closed
    assert db.commits == 1


def test_batch_task_fails_closed_when_project_is_archived(monkeypatch):
    job = type("Job", (), {
        "project_id": "PRJ_1",
        "status": "pending",
        "results_json": None,
    })()
    project = type("ProjectRow", (), {
        "workspace_id": "WSP_1",
        "status": "archived",
    })()
    workspace = type("WorkspaceRow", (), {"status": "active"})()
    db = _FakeSession({BatchJob: job, Project: project, Workspace: workspace})
    monkeypatch.setattr(task_module, "SessionLocal", lambda: db)

    with pytest.raises(ValueError, match="archived"):
        task_module.batch_simulate_task.run("JOB_1", encrypt_value(json.dumps(["PATIENT_1"]), "celery:batch:JOB_1"), "PRJ_1")

    assert job.status == "failed"
    assert "archived" in job.results_json
    assert db.closed
    assert db.commits == 1



def test_missing_patient_error_does_not_echo_identifier(monkeypatch):
    identifier = "SENSITIVE-PATIENT-ID-DO-NOT-LOG"
    monkeypatch.setattr(therapy_service, "get_patient", lambda *args, **kwargs: None)

    payload = SimulationRequest(patient_id=identifier, design_id="DESIGN_TEST")

    with pytest.raises(ValueError, match="Patient not found in the requested project") as error:
        therapy_service.run_simulation(object(), payload, project_id="PRJ_TEST")

    assert identifier not in str(error.value)
