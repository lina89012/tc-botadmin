"""
Управление глобальным режимом работы системы.

SystemState — singleton-таблица (id=1). Содержит два режима:
  normal — бот принимает заявки в штатном режиме.
  paused — бот отказывает в приёме заявок, выдавая сообщение с причиной.

Администратор переключает режим:
  • командой /pause [причина] в чате с ботом
  • через эндпоинт PATCH /api/system/state (из АРМ)
"""
from __future__ import annotations

from datetime import datetime

from loguru import logger
from sqlalchemy.orm import Session

from app.db import models


# ─── вспомогательные ────────────────────────────────────────────────────────

def get_state(db: Session) -> models.SystemState:
    """Возвращает singleton-запись (создаёт при первом обращении)."""
    state = db.get(models.SystemState, 1)
    if state is None:
        state = models.SystemState(id=1, mode=models.SystemMode.normal)
        db.add(state)
        db.commit()
        db.refresh(state)
    return state


def is_accepting(db: Session) -> bool:
    """True, если система принимает заявки (режим normal)."""
    state = get_state(db)
    return state.mode == models.SystemMode.normal


def pause_message(state: models.SystemState) -> str:
    """Текст, который бот выдаёт арендатору в режиме паузы."""
    reason = state.pause_reason or "технические работы"
    msg = (
        "⏸ Приём заявок временно приостановлен.\n\n"
        f"Причина: {reason}\n\n"
        "Когда система будет готова к работе, вы получите уведомление. "
        "По срочным вопросам обратитесь к администратору."
    )
    if state.resume_after:
        msg += f"\n\nПлановое возобновление: {state.resume_after.strftime('%d.%m.%Y %H:%M')}"
    return msg


# ─── управление режимом ──────────────────────────────────────────────────────

def pause(
    db: Session,
    reason: str = "",
    admin_id: int | None = None,
    resume_after: datetime | None = None,
) -> models.SystemState:
    """Перевести систему в режим паузы."""
    state = get_state(db)
    state.mode = models.SystemMode.paused
    state.pause_reason = reason or "не указана"
    state.paused_by = admin_id
    state.paused_at = datetime.utcnow()
    state.resume_after = resume_after
    state.updated_at = datetime.utcnow()
    db.commit()
    db.refresh(state)
    logger.warning(f"SystemState -> PAUSED (reason={reason!r})")
    return state


def resume(db: Session) -> models.SystemState:
    """Вернуть систему в нормальный режим."""
    state = get_state(db)
    state.mode = models.SystemMode.normal
    state.pause_reason = None
    state.paused_at = None
    state.paused_by = None
    state.resume_after = None
    state.updated_at = datetime.utcnow()
    db.commit()
    db.refresh(state)
    logger.info("SystemState -> NORMAL")
    return state
