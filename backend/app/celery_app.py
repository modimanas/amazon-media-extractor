from celery import Celery
from celery.schedules import crontab  # noqa: F401

from .config import get_settings

s = get_settings()
celery = Celery("ame", broker=s.redis_url, backend=s.redis_url, include=["app.tasks"])
celery.conf.update(
    task_acks_late=True,  # a job interrupted by a worker crash is redelivered (resume)
    task_reject_on_worker_lost=True,
    worker_prefetch_multiplier=1,
    task_default_queue="extract",
    task_routes={"app.tasks.build_export": {"queue": "exports"}},
    broker_transport_options={"visibility_timeout": 3600},
    result_expires=3600,
    timezone="UTC",
    beat_schedule={
        "resume-interrupted-jobs": {"task": "app.tasks.resume_stale", "schedule": 300.0},
    },
)
