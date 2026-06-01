"""Прогноз срока прибытия мастера для технической заявки."""

from datetime import datetime

from sqlalchemy.orm import Session

from app.db import models
from app.services.sla import compute_dynamic_deadline


# часы выполнения одной заявки — справочные значения для совместимости
HOURS_PER_TYPE = {
    models.WorkerType.electric:    2.5,
    models.WorkerType.plumbing:    2.0,
    models.WorkerType.ventilation: 3.0,
    models.WorkerType.elevator:    4.0,
    models.WorkerType.handyman:    1.5,
}


def predict_master_eta(db, worker_type, preferred_date=None):
    """Возвращает словарь с прогнозом ETA."""
    queue = db.query(models.WorkRequest).filter(
        (models.WorkRequest.confirmed_work_type == worker_type) |
        (models.WorkRequest.predicted_work_type == worker_type),
        models.WorkRequest.status.in_([
            models.RequestStatus.new,
            models.RequestStatus.auto_accepted,
            models.RequestStatus.accepted,
            models.RequestStatus.in_progress,
        ])
    ).count()

    eta = compute_dynamic_deadline(db, worker_type, models.Priority.medium)

    if preferred_date is not None and preferred_date > eta:
        eta = preferred_date

    delay_days = max(0, (eta.date() - datetime.utcnow().date()).days)

    if queue == 0:
        comment = (f"Очередь по этому типу работ пуста, мастер сможет "
                   f"приехать {eta.strftime('%d.%m.%Y')} к "
                   f"{eta.strftime('%H:%M')}.")
    else:
        comment = (f"Сейчас в работе {queue} заявка(и) этого типа. "
                   f"Мастер сможет приехать к {eta.strftime('%d.%m.%Y %H:%M')}.")

    return {
        "eta_date":   eta,
        "queue_size": queue,
        "delay_days": delay_days,
        "comment":    comment,
    }