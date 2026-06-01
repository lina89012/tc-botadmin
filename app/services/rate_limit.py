"""
Ограничение частоты подачи заявок арендаторами (anti-spam).

Алгоритм:
  Суммирует количество заявок всех трёх типов (ImportExportRequest,
  WorkRequest, PassRequest), созданных данным tenant_id за последний час.
  Если сумма >= MAX_REQUESTS_PER_HOUR, возвращает False.

Порог настраивается через переменную среды MAX_REQUESTS_PER_HOUR
(по умолчанию 20, как указано в ВКР).

Пример использования в handlers.py:
    from app.services.rate_limit import check_rate_limit
    if not check_rate_limit(db, tenant.id):
        return self.send(vk_user_id, texts.RATE_LIMIT_EXCEEDED)
"""
from __future__ import annotations

from datetime import datetime, timedelta

from sqlalchemy.orm import Session

from app.config import settings
from app.db import models


def check_rate_limit(
    db: Session,
    tenant_id: int,
    *,
    max_per_hour: int | None = None,
) -> bool:
    """
    Проверяет, не превысил ли арендатор лимит заявок за последний час.

    Возвращает True, если лимит НЕ превышен (можно создавать заявку).
    Возвращает False, если лимит исчерпан.
    """
    if max_per_hour is None:
        max_per_hour = getattr(settings, "MAX_REQUESTS_PER_HOUR", 20)

    since = datetime.utcnow() - timedelta(hours=1)

    impex_count = db.query(models.ImportExportRequest).filter(
        models.ImportExportRequest.tenant_id == tenant_id,
        models.ImportExportRequest.created_at >= since,
    ).count()

    work_count = db.query(models.WorkRequest).filter(
        models.WorkRequest.tenant_id == tenant_id,
        models.WorkRequest.created_at >= since,
    ).count()

    pass_count = db.query(models.PassRequest).filter(
        models.PassRequest.tenant_id == tenant_id,
        models.PassRequest.created_at >= since,
    ).count()

    total = impex_count + work_count + pass_count
    return total < max_per_hour


def requests_in_last_hour(db: Session, tenant_id: int) -> int:
    """Возвращает общее количество заявок арендатора за последний час."""
    since = datetime.utcnow() - timedelta(hours=1)
    counts = [
        db.query(models.ImportExportRequest).filter(
            models.ImportExportRequest.tenant_id == tenant_id,
            models.ImportExportRequest.created_at >= since,
        ).count(),
        db.query(models.WorkRequest).filter(
            models.WorkRequest.tenant_id == tenant_id,
            models.WorkRequest.created_at >= since,
        ).count(),
        db.query(models.PassRequest).filter(
            models.PassRequest.tenant_id == tenant_id,
            models.PassRequest.created_at >= since,
        ).count(),
    ]
    return sum(counts)
