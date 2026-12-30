"""The chart gives the Celery worker the connection setting its task loops need (values.yaml says why)."""
from pathlib import Path

import yaml

VALUES = Path(__file__).resolve().parents[1] / "helm/openg2p-participant-registry/values.yaml"


def test_the_celery_worker_replaces_its_database_connections_at_every_use():
    worker = yaml.safe_load(VALUES.read_text(encoding="utf-8"))["registry"]["celeryWorker"]
    assert worker["envVars"]["REGISTRY_CELERY_WORKERS_DB_POOL_RECYCLE"] == "0"
