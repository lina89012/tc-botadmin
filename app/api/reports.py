"""
Аналитика и отчёты для АРМ оператора.

Эндпоинты:
  GET /api/reports/dashboard            — текущее состояние (онлайн-метрики)
  GET /api/reports/period?period=daily|weekly|monthly
  GET /api/reports/by_hour              — распределение по часам суток
  GET /api/reports/by_weekday           — по дням недели
  GET /api/reports/sla_compliance       — % соблюдения SLA по приоритетам
  GET /api/reports/nps                  — индекс лояльности арендаторов
  GET /api/reports/executors            — рейтинг исполнителей
"""
from datetime import datetime, timedelta
from typing import Optional, List, Dict, Any

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.db import models
from app.api.security import get_current_admin
from app.services.sla import is_overdue


router = APIRouter(prefix="/api/reports", tags=["reports"])


# ---------- утилиты ----------

def _period_bounds(period: str) -> tuple[datetime, datetime]:
    now = datetime.utcnow()
    if period == "daily":
        start = now - timedelta(days=1)
    elif period == "weekly":
        start = now - timedelta(days=7)
    elif period == "monthly":
        start = now - timedelta(days=30)
    else:
        start = now - timedelta(days=1)
    return start, now


def _all_request_types():
    return [
        ("impex", models.ImportExportRequest),
        ("work", models.WorkRequest),
        ("pass", models.PassRequest),
    ]


def _count_by_status(db: Session, start: Optional[datetime] = None) -> Dict[str, Dict[str, int]]:
    """Возвращает {req_type: {status: count}} за период."""
    out: Dict[str, Dict[str, int]] = {}
    for name, cls in _all_request_types():
        q = db.query(cls.status, func.count(cls.id)).group_by(cls.status)
        if start:
            q = q.filter(cls.created_at >= start)
        out[name] = {s.value: c for (s, c) in q.all()}
    return out


# ---------- эндпоинты ----------

@router.get("/dashboard")
def dashboard(
    db: Session = Depends(get_db),
    _admin: models.Admin = Depends(get_current_admin),
):
    """Сводка для шапки дашборда."""
    by_status = _count_by_status(db)
    total = sum(sum(v.values()) for v in by_status.values())

    def s(key: str) -> int:
        return sum(v.get(key, 0) for v in by_status.values())

    overdue = 0
    for _, cls in _all_request_types():
        for req in db.query(cls).filter(cls.escalated_at.is_(None)).all():
            if is_overdue(req.sla_deadline, req.status.value):
                overdue += 1

    return {
        "total": total,
        "new": s("new"),
        "accepted": s("accepted"),
        "in_progress": s("in_progress"),
        "awaiting_approval": s("awaiting_approval"),
        "done": s("done"),
        "closed": s("closed"),
        "rejected": s("rejected"),
        "overdue": overdue,
        "messages_unhandled": db.query(models.AdminMessage).filter_by(is_handled=False).count(),
    }


@router.get("/period")
def by_period(
    period: str = Query("daily", pattern="^(daily|weekly|monthly)$"),
    db: Session = Depends(get_db),
    _admin: models.Admin = Depends(get_current_admin),
):
    start, end = _period_bounds(period)
    by_status = _count_by_status(db, start=start)
    total = sum(sum(v.values()) for v in by_status.values())
    return {
        "period": period,
        "from": start.isoformat(),
        "to": end.isoformat(),
        "by_request_type": by_status,
        "total": total,
    }


@router.get("/by_hour")
def by_hour(
    db: Session = Depends(get_db),
    _admin: models.Admin = Depends(get_current_admin),
):
    """Распределение поступления заявок по часам суток (за 30 дней)."""
    cutoff = datetime.utcnow() - timedelta(days=30)
    hour_counts: List[int] = [0] * 24
    for _, cls in _all_request_types():
        for (created_at,) in db.query(cls.created_at).filter(cls.created_at >= cutoff).all():
            hour_counts[created_at.hour] += 1
    return {"hours": list(range(24)), "counts": hour_counts}


@router.get("/by_weekday")
def by_weekday(
    db: Session = Depends(get_db),
    _admin: models.Admin = Depends(get_current_admin),
):
    """Распределение по дням недели (0=Пн, 6=Вс)."""
    cutoff = datetime.utcnow() - timedelta(days=60)
    day_counts: List[int] = [0] * 7
    for _, cls in _all_request_types():
        for (created_at,) in db.query(cls.created_at).filter(cls.created_at >= cutoff).all():
            day_counts[created_at.weekday()] += 1
    labels = ["Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс"]
    return {"days": labels, "counts": day_counts}


@router.get("/sla_compliance")
def sla_compliance(
    db: Session = Depends(get_db),
    _admin: models.Admin = Depends(get_current_admin),
):
    """% заявок, закрытых в срок, в разрезе приоритетов."""
    closed_states = (models.RequestStatus.done, models.RequestStatus.closed)
    out: Dict[str, Dict[str, Any]] = {}
    for priority in models.Priority:
        in_time = 0
        overdue = 0
        for _, cls in _all_request_types():
            for req in db.query(cls).filter(
                cls.priority == priority,
                cls.status.in_(closed_states),
                cls.closed_at.isnot(None),
                cls.sla_deadline.isnot(None),
            ).all():
                if req.closed_at <= req.sla_deadline:
                    in_time += 1
                else:
                    overdue += 1
        total = in_time + overdue
        rate = (in_time / total * 100) if total else None
        out[priority.value] = {
            "in_time": in_time,
            "overdue": overdue,
            "total": total,
            "rate_pct": round(rate, 1) if rate is not None else None,
        }
    return out


@router.get("/nps")
def nps_index(
    db: Session = Depends(get_db),
    _admin: models.Admin = Depends(get_current_admin),
):
    """
    Индекс NPS = (% «промоутеров» — оценки 5) − (% «детракторов» — оценки 1-3).
    Возвращается также распределение оценок и среднее.
    """
    distribution = {1: 0, 2: 0, 3: 0, 4: 0, 5: 0}
    for _, cls in _all_request_types():
        rows = db.query(cls.rating).filter(cls.rating.isnot(None)).all()
        for (r,) in rows:
            if r in distribution:
                distribution[r] += 1
    total = sum(distribution.values())
    if total == 0:
        return {"nps": None, "total_ratings": 0, "distribution": distribution, "avg": None}
    promoters = distribution[5]
    detractors = distribution[1] + distribution[2] + distribution[3]
    nps = (promoters - detractors) / total * 100
    avg = sum(k * v for k, v in distribution.items()) / total
    return {
        "nps": round(nps, 1),
        "total_ratings": total,
        "distribution": distribution,
        "avg": round(avg, 2),
    }


@router.get("/executors")
def executors_rating(
    db: Session = Depends(get_db),
    _admin: models.Admin = Depends(get_current_admin),
):
    """Рейтинг исполнителей: число выполненных заявок и средняя оценка."""
    admins = db.query(models.Admin).all()
    closed_states = (models.RequestStatus.done, models.RequestStatus.closed)
    out: List[Dict[str, Any]] = []
    for adm in admins:
        # пока считаем только WorkRequest, поскольку assigned_to есть там
        q = db.query(models.WorkRequest).filter(
            models.WorkRequest.assigned_to == adm.id,
            models.WorkRequest.status.in_(closed_states),
        )
        completed = q.count()
        ratings = [r.rating for r in q.all() if r.rating is not None]
        avg = round(sum(ratings) / len(ratings), 2) if ratings else None
        out.append({
            "admin_id": adm.id,
            "name": adm.name,
            "role": adm.role,
            "completed": completed,
            "avg_rating": avg,
            "ratings_count": len(ratings),
        })
    out.sort(key=lambda x: (x["completed"], x["avg_rating"] or 0), reverse=True)
    return out
