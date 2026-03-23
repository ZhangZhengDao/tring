"""Celery application for optional distributed job execution."""
from celery import Celery

from backend.config import settings


celery_app = Celery(
    "stockmind",
    broker=settings.redis_url,
    backend=settings.redis_url,
)

celery_app.conf.update(
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    timezone="Asia/Shanghai",
    enable_utc=False,
)

