"""
Напоминания по регулярным расписаниям поставок (ImportExportSchedule).

APScheduler запускает check_upcoming_schedules() каждые 15 минут.
Для каждого активного расписания, у которого ближайшее время старта
попадает в окно [now, now + REMIND_HOURS_BEFORE], отправляется
напоминание арендатору в VK-личное сообщение.

Чтобы не дублировать напоминания, функция хранит в памяти множество
уже отправленных {(schedule_id, rounded_slot)} за последние 24 часа.
При перезапуске дубликатов быть не должно, т.к. окно > 15 мин.
"""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Optional, Set, Tuple

from apscheduler.schedulers.background import BackgroundScheduler
from croniter import croniter
from loguru import logger

from app.db.session import SessionLocal
from app.db import models
from app.services.vk_messaging import send_message


# ─── кэш отправленных напоминаний (schedule_id, slot_str) ──────────────────

_sent_cache: Set[Tuple[int, str]] = set()
_CACHE_TTL = timedelta(hours=25)        # сбрасываем каждые ~25 часов
_cache_reset_at: datetime = datetime.utcnow() + _CACHE_TTL

# Часов до события, за которые отправляется напоминание
REMIND_HOURS_BEFORE: int = 2


def _maybe_reset_cache() -> None:
    """Сбрасывает кэш отправленных напоминаний раз в 25 часов."""
    global _cache_reset_at
    if datetime.utcnow() >= _cache_reset_at:
        _sent_cache.clear()
        _cache_reset_at = datetime.utcnow() + _CACHE_TTL
        logger.debug("schedule_reminder: кэш сброшен")


# ─── форматирование ──────────────────────────────────────────────────────────

_DIRECTION_RU = {
    models.MoveDirection.inbound:  "ввоз",
    models.MoveDirection.outbound: "вывоз",
}

_GATE_RU = {
    models.Gate.dock1:          "Дебаркадер 1",
    models.Gate.dock2:          "Дебаркадер 2",
    models.Gate.service_stairs: "Служебная лестница",
}


def _format_reminder(
    schedule: models.ImportExportSchedule,
    slot: datetime,
) -> str:
    """Формирует текст напоминания для отправки арендатору."""
    direction = _DIRECTION_RU.get(schedule.direction, schedule.direction.value)
    gate = _GATE_RU.get(schedule.gate, schedule.gate.value)
    slot_str = slot.strftime("%d.%m.%Y %H:%M")
    lines = [
        "⏰ Напоминание о плановой поставке",
        f"Тип: {direction}",
        f"Проход: {gate}",
        f"Плановое время: {slot_str}",
    ]
    # Поля модели ImportExportSchedule: default_responsible_name/phone, default_cargo
    if schedule.default_responsible_name:
        entry = f"Ответственный: {schedule.default_responsible_name}"
        if schedule.default_responsible_phone:
            entry += f" ({schedule.default_responsible_phone})"
        lines.append(entry)
    if schedule.default_cargo:
        lines.append(f"Груз: {schedule.default_cargo}")
    lines.append("\nЕсли время изменилось — подайте заявку через меню «Ввоз/вывоз».")
    return "\n".join(lines)


# ─── основная логика ─────────────────────────────────────────────────────────

def _next_occurrence(cron_expr: str, after: datetime) -> Optional[datetime]:
    """Ближайшее срабатывание cron после указанного момента."""
    try:
        it = croniter(cron_expr, after)
        return it.get_next(datetime)
    except Exception as exc:
        logger.warning(f"Неверный cron-expr {cron_expr!r}: {exc}")
        return None


def check_upcoming_schedules() -> None:
    """
    Проверяет все активные расписания.
    Отправляет напоминание, если ближайший слот попадает в окно
    [now - REMIND_HOURS_BEFORE, now].
    """
    _maybe_reset_cache()
    now = datetime.utcnow()

    with SessionLocal() as db:
        schedules = db.query(models.ImportExportSchedule).filter_by(
            is_active=True
        ).all()

        for sched in schedules:
            # Ищем ближайший слот ПОСЛЕ (now - REMIND_HOURS_BEFORE),
            # чтобы не пропускать слоты, которые уже вошли в окно
            check_from = now - timedelta(hours=REMIND_HOURS_BEFORE)
            slot = _next_occurrence(sched.schedule_cron, check_from)
            if slot is None:
                continue

            # Окно напоминания: от (slot - REMIND_HOURS_BEFORE) до slot
            remind_from = slot - timedelta(hours=REMIND_HOURS_BEFORE)
            remind_until = slot  # не отправлять после старта события

            if not (remind_from <= now < remind_until):
                continue

            # Ключ для дедупликации: schedule_id + минута слота
            slot_key = slot.strftime("%Y%m%d%H%M")
            cache_key = (sched.id, slot_key)
            if cache_key in _sent_cache:
                continue

            # Загружаем арендатора
            tenant = db.get(models.Tenant, sched.tenant_id)
            if tenant is None:
                logger.warning(
                    f"ImportExportSchedule #{sched.id}: "
                    f"арендатор #{sched.tenant_id} не найден"
                )
                continue

            text = _format_reminder(sched, slot)
            try:
                send_message(tenant.vk_user_id, text)
                _sent_cache.add(cache_key)
                logger.info(
                    f"Напоминание о расписании #{sched.id} отправлено "
                    f"арендатору vk_id={tenant.vk_user_id}, слот={slot_key}"
                )
            except Exception as exc:
                logger.error(
                    f"Ошибка отправки напоминания по расписанию #{sched.id}: {exc}"
                )


# ─── запуск планировщика ─────────────────────────────────────────────────────

_scheduler: Optional[BackgroundScheduler] = None


def start_reminder_scheduler() -> BackgroundScheduler:
    """
    Запускает фоновый планировщик с задачей проверки расписаний.
    Вызывается один раз при старте приложения (lifespan FastAPI).

    Интервал: каждые 15 минут.
    """
    global _scheduler
    if _scheduler is not None and _scheduler.running:
        return _scheduler

    _scheduler = BackgroundScheduler(timezone="UTC")
    _scheduler.add_job(
        check_upcoming_schedules,
        trigger="interval",
        minutes=15,
        id="schedule_reminder",
        replace_existing=True,
        max_instances=1,
        misfire_grace_time=120,
    )
    _scheduler.start()
    logger.info("schedule_reminder scheduler запущен (каждые 15 мин)")
    return _scheduler


def stop_reminder_scheduler() -> None:
    """Останавливает планировщик при завершении приложения."""
    global _scheduler
    if _scheduler is not None and _scheduler.running:
        _scheduler.shutdown(wait=False)
        logger.info("schedule_reminder scheduler остановлен")
