"""
REST-эндпоинты управления глобальным режимом системы (АРМ администратора).

PATCH /api/system/state  — переключить режим (normal / paused)
GET  /api/system/state  — получить текущий режим

Требуют JWT-авторизацию через Bearer-токен администратора.
"""
from __future__ import annotations

from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.db import models
from app.api.security import get_current_admin
from app.services import system_state


router = APIRouter(prefix="/api/system", tags=["system"])


# ─── Pydantic-схемы ──────────────────────────────────────────────────────────

class SystemStatePatch(BaseModel):
    """Тело запроса PATCH /api/system/state."""
    mode: str                          # "normal" | "paused"
    pause_reason: Optional[str] = None
    resume_after: Optional[datetime] = None


class SystemStateOut(BaseModel):
    """Ответ GET/PATCH /api/system/state."""
    mode: str
    pause_reason: Optional[str] = None
    paused_at: Optional[datetime] = None
    resume_after: Optional[datetime] = None
    updated_at: datetime

    model_config = {"from_attributes": True}


# ─── Эндпоинты ───────────────────────────────────────────────────────────────

@router.get("/state", response_model=SystemStateOut)
def get_system_state(
    db: Session = Depends(get_db),
    admin: models.Admin = Depends(get_current_admin),
):
    """Получить текущий режим работы системы."""
    state = system_state.get_state(db)
    return state


@router.patch("/state", response_model=SystemStateOut)
def patch_system_state(
    payload: SystemStatePatch,
    db: Session = Depends(get_db),
    admin: models.Admin = Depends(get_current_admin),
):
    """
    Переключить режим системы.

    mode="paused" — принимает pause_reason и опциональный resume_after.
    mode="normal" — возобновляет работу, остальные поля игнорируются.
    """
    if payload.mode == "paused":
        state = system_state.pause(
            db,
            reason=payload.pause_reason or "",
            admin_id=admin.id,
            resume_after=payload.resume_after,
        )
    elif payload.mode == "normal":
        state = system_state.resume(db)
    else:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Неверный режим: {payload.mode!r}. Допустимые значения: 'normal', 'paused'.",
        )

    return state
