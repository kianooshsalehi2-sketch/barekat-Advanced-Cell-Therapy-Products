"""Celery application for asynchronous processing."""

from celery import Celery
from celery.signals import worker_process_init

from barekat_cell_therapy.core.config import get_settings

settings = get_settings()

celery_app = Celery(
    "barekat_cell_therapy",
    broker=settings.celery_broker_url,
    backend=settings.celery_result_backend,
)

celery_app.conf.update(
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    timezone="Asia/Tehran",
    enable_utc=True,
    task_track_started=True,
)

celery_app.autodiscover_tasks(["barekat_cell_therapy.tasks"])


@worker_process_init.connect
def _validate_phi_encryption_for_worker(**_kwargs):
    """Workers must verify the configured PHI key provider before accepting jobs."""
    settings = get_settings()
    if settings.app_env in {"staging", "production"}:
        from barekat_cell_therapy.core.encryption import validate_encryption_configuration

        validate_encryption_configuration()
