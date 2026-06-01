# Динамический расчёт срока обслуживания (SLA).
#
# Алгоритм:
#   1) определяем стартовый момент: max(now, ближайшее_начало_смены техника)
#   2) к нему прибавляем базовый срок по приоритету
#   3) добавляем поправку за загрузку: ceil(active_count / 2) * load_factor
#      (ступенчатый рост: 0 → 0 ч, 1-2 → +3.5 ч, 3-4 → +7 ч, ...)
import math
from datetime import datetime, timedelta, time as dtime

from app.db.models import (
    Priority, WorkerType, WorkerSchedule, WorkRequest, RequestStatus,
)

_WORK_START = dtime(8, 0)
_WORK_END   = dtime(18, 0)


def _next_work_start(now: datetime,
                     work_start: dtime = _WORK_START,
                     work_end: dtime   = _WORK_END) -> datetime:
    """Ближайший момент, с которого техник работает (рабочие часы work_start–work_end)."""
    today_start = datetime.combine(now.date(), work_start)
    today_end   = datetime.combine(now.date(), work_end)
    if now < today_start:
        return today_start
    if now <= today_end:
        return now
    return today_start + timedelta(days=1)


_ACTIVE_STATUSES = (
    RequestStatus.new,
    RequestStatus.auto_accepted,
    RequestStatus.accepted,
    RequestStatus.in_progress,
    RequestStatus.awaiting_approval,
)


def _base_hours(schedule, priority):
    return {
        Priority.critical: schedule.base_hours_critical,
        Priority.high:     schedule.base_hours_high,
        Priority.medium:   schedule.base_hours_medium,
        Priority.low:      schedule.base_hours_low,
    }.get(priority, schedule.base_hours_medium)


def _next_shift_start(schedule, now):
    if schedule.shift_pattern == "24/7":
        return now
    return _next_work_start(now, schedule.daily_start, schedule.daily_end)


def compute_dynamic_deadline(db, worker_type, priority, now=None):
    """Динамический дедлайн с учётом графика техника и текущей загрузки."""
    now = now or datetime.utcnow()
    schedule = db.query(WorkerSchedule).filter_by(
        worker_type=worker_type, is_active=True
    ).first()
    if schedule is None:
        start = _next_work_start(now)
        return start + timedelta(hours=72)

    start = _next_shift_start(schedule, now)
    hours = _base_hours(schedule, priority)

    active_count = db.query(WorkRequest).filter(
        WorkRequest.confirmed_work_type == worker_type,
        WorkRequest.status.in_(_ACTIVE_STATUSES),
    ).count()
    pending_count = db.query(WorkRequest).filter(
        WorkRequest.predicted_work_type == worker_type,
        WorkRequest.confirmed_work_type.is_(None),
        WorkRequest.status.in_(_ACTIVE_STATUSES),
    ).count()
    total_load = active_count + pending_count

    steps = math.ceil(total_load / 2) if total_load > 0 else 0
    load_hours = steps * schedule.load_factor_hours

    return start + timedelta(hours=hours + load_hours)


def is_overdue(deadline, status):
    if deadline is None:
        return False
    if status in ("done", "closed", "rejected"):
        return False
    return datetime.utcnow() > deadline


def time_to_deadline_str(deadline):
    if deadline is None:
        return "—"
    delta = deadline - datetime.utcnow()
    total_min = int(delta.total_seconds() // 60)
    if total_min < 0:
        total_min = -total_min
        h, m = divmod(total_min, 60)
        return f"просрочено на {h} ч {m} мин"
    h, m = divmod(total_min, 60)
    if h >= 24:
        d, h = divmod(h, 24)
        return f"осталось {d} д {h} ч"
    return f"осталось {h} ч {m} мин"


def format_deadline(deadline):
    if deadline is None:
        return "—"
    return deadline.strftime("к %H:%M %d.%m")


# === Старые функции для обратной совместимости =============================
# (если где-то в коде ещё вызывается compute_deadline или get_sla_hours)
def get_sla_hours(priority):
    """Старая статическая формула — для совместимости со старым кодом."""
    return {
        Priority.critical: 4,
        Priority.high:     24,
        Priority.medium:   72,
        Priority.low:      168,
    }.get(priority, 72)


def compute_deadline(priority, created_at=None):
    """Статический расчёт без учёта загрузки — для совместимости."""
    now = created_at or datetime.utcnow()
    start = _next_work_start(now)
    return start + timedelta(hours=get_sla_hours(priority))