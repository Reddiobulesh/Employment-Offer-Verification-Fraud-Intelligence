from __future__ import annotations

import asyncio
import logging

from celery import Celery

from app.config import get_settings

logger = logging.getLogger(__name__)
settings = get_settings()

celery_app = Celery(
    "veritas_offer",
    broker=settings.CELERY_BROKER_URL,
    backend=settings.CELERY_RESULT_BACKEND,
)

celery_app.conf.update(
    task_serializer="json",
    result_serializer="json",
    accept_content=["json"],
    task_track_started=True,
    broker_connection_retry_on_startup=False,
)


def is_redis_available() -> bool:
    if not settings.USE_CELERY:
        return False
    try:
        import redis
        r = redis.Redis.from_url(settings.REDIS_URL, socket_connect_timeout=1)
        return bool(r.ping())
    except Exception as exc:
        logger.debug("Redis unavailable (%s); using FastAPI asyncio background execution.", exc)
        return False


@celery_app.task(name="veritas_offer.run_verification")
def run_verification_celery_task(scan_id: str) -> str:
    from app.database import db_manager
    from app.services.verification_engine import execute_verification_pipeline

    db_manager.connect()
    asyncio.run(execute_verification_pipeline(scan_id))
    return scan_id
