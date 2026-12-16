"""Operational smoke task used to prove Celery worker round-trip in Compose."""

from barekat_cell_therapy.tasks.celery_app import celery_app


@celery_app.task(name="cellforge.integration_smoke")
def integration_smoke(payload: dict) -> dict:
    """Return a bounded payload so CI can verify broker, worker and result backend."""
    if not isinstance(payload, dict):
        raise TypeError("Smoke-task payload must be a JSON object.")
    return {"status": "ok", "payload": payload}
