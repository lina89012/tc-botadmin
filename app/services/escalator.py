"""
Фоновый сервис автоматической эскалации заявок при превышении SLA.

Запускается из FastAPI lifespan-обработчика. Каждые
ESCALATION_CHECK_INTERVAL_MIN минут проходится по всем активным заявкам,
проверяет sla_deadline. Если просрочка — отправляет уведомление
руководителю (SUPERVISOR_VK_IDS) и помечает заявку как escalated.

Реализация на APScheduler (BackgroundScheduler) — не требует asyncio,
работает в отдельном потоке, не блокирует основной сервер.
"""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Optional

from apscheduler.schedulers.background import BackgroundScheduler
from loguru import logger

from app.config import settings
from app.db.session import SessionLocal
from app.db import models
from app.services.sla import is_overdue
from app.services.vk_messaging import send_message


_scheduler: Optional[BackgroundScheduler] = None


def _format_request_for_escalation(req_type: str, req) -> str:
    if req_type == "impex":
        return (f"Заявка на ввоз/вывоз №{req.id}, "
                f"приоритет {req.priority.value}, "
                f"авто {req.car_info}")
    if req_type == "work":
        # confirmed_work_type или predicted_work_type — какой из них установлен
        work_type = req.confirmed_work_type or req.predicted_work_type
        type_str = work_type.value if work_type else "не определён"
        return (f"Техническая заявка №{req.id}, "
                f"тип {type_str}, "
                f"приоритет {req.priority.value}\n"
                f"Описание: {req.description[:120]}")
    if req_type == "pass":
        return (f"Заявка на пропуск №{req.id}, "
                f"для {req.employee_full_name}")
    return f"Заявка №{req.id}"


def _notify_supervisors(text: str) -> None:
    """Шлёт уведомление каждому руководителю из SUPERVISOR_VK_IDS."""
    recipients = settings.supervisor_vk_ids_list or settings.admin_vk_ids_list
    if not recipients:
        logger.warning("Эскалация: SUPERVISOR_VK_IDS и ADMIN_VK_IDS пусты, "
                       "некому отправлять уведомления.")
        return
    for uid in recipients:
        send_message(uid, text)


def check_overdue_requests() -> None:
    """Главная задача — выполняется по расписанию."""
    db = SessionLocal()
    try:
        active_statuses = [
            models.RequestStatus.new,
            models.RequestStatus.accepted,
            models.RequestStatus.in_progress,
            models.RequestStatus.awaiting_approval,
        ]

        escalated_count = 0
        # ImpEx
        for req in db.query(models.ImportExportRequest).filter(
            models.ImportExportRequest.status.in_(active_statuses),
            models.ImportExportRequest.escalated_at.is_(None),
        ).all():
            if is_overdue(req.sla_deadline, req.status.value):
                req.escalated_at = datetime.utcnow()
                _notify_supervisors(
                    f"⚠️ Просрочка SLA\n"
                    f"{_format_request_for_escalation('impex', req)}\n"
                    f"Дедлайн: {req.sla_deadline.strftime('%d.%m.%Y %H:%M')}"
                )
                escalated_count += 1

        # WorkRequest
        for req in db.query(models.WorkRequest).filter(
            models.WorkRequest.status.in_(active_statuses),
            models.WorkRequest.escalated_at.is_(None),
        ).all():
            if is_overdue(req.sla_deadline, req.status.value):
                req.escalated_at = datetime.utcnow()
                _notify_supervisors(
                    f"⚠️ Просрочка SLA\n"
                    f"{_format_request_for_escalation('work', req)}\n"
                    f"Дедлайн: {req.sla_deadline.strftime('%d.%m.%Y %H:%M')}"
                )
                escalated_count += 1

        # PassRequest
        for req in db.query(models.PassRequest).filter(
            models.PassRequest.status.in_(active_statuses),
            models.PassRequest.escalated_at.is_(None),
        ).all():
            if is_overdue(req.sla_deadline, req.status.value):
                req.escalated_at = datetime.utcnow()
                _notify_supervisors(
                    f"⚠️ Просрочка SLA\n"
                    f"{_format_request_for_escalation('pass', req)}\n"
                    f"Дедлайн: {req.sla_deadline.strftime('%d.%m.%Y %H:%M')}"
                )
                escalated_count += 1

        if escalated_count:
            db.commit()
            logger.info(f"Эскалировано {escalated_count} заявок")
    except Exception:
        logger.exception("Ошибка в проверке SLA")
        db.rollback()
    finally:
        db.close()


def start_scheduler() -> None:
    """Запускается из app/api/main.py при старте FastAPI."""
    global _scheduler
    if _scheduler is not None:
        return
    _scheduler = BackgroundScheduler(daemon=True)
    interval = settings.ESCALATION_CHECK_INTERVAL_MIN
    _scheduler.add_job(
        check_overdue_requests,
        "interval",
        minutes=interval,
        id="escalation_check",
        max_instances=1,
        next_run_time=datetime.utcnow() + timedelta(seconds=30),
    )
    _scheduler.start()
    logger.info(f"SLA-эскалатор запущен (интервал: {interval} мин)")


def stop_scheduler() -> None:
    global _scheduler
    if _scheduler is not None:
        _scheduler.shutdown(wait=False)
        _scheduler = None
        logger.info("SLA-эскалатор остановлен")
