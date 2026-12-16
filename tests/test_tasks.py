"""Tests for the bounded Celery integration smoke task."""

import pytest

from barekat_cell_therapy.tasks.tasks import integration_smoke


def test_integration_smoke_task_returns_json_safe_payload() -> None:
    payload = {"run_id": "unit-test", "purpose": "compose-integration"}
    assert integration_smoke.run(payload) == {"status": "ok", "payload": payload}


def test_integration_smoke_task_rejects_non_object_payload() -> None:
    with pytest.raises(TypeError, match="JSON object"):
        integration_smoke.run("not-an-object")
