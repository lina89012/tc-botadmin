"""
FSM-обёртка над таблицей bot_states.
"""
from typing import Tuple, Dict, Any
from sqlalchemy.orm import Session

from app.db import models
from app.bot import states as S


def get_state(db: Session, vk_user_id: int) -> Tuple[str, Dict[str, Any]]:
    row = db.get(models.BotState, vk_user_id)
    if row is None:
        return S.START, {}
    return row.state, dict(row.data or {})


def set_state(db: Session, vk_user_id: int, state: str, data: Dict[str, Any] | None = None) -> None:
    row = db.get(models.BotState, vk_user_id)
    if row is None:
        row = models.BotState(vk_user_id=vk_user_id, state=state, data=data or {})
        db.add(row)
    else:
        row.state = state
        row.data = data or {}
    db.commit()


def reset(db: Session, vk_user_id: int) -> None:
    row = db.get(models.BotState, vk_user_id)
    if row is not None:
        db.delete(row)
        db.commit()
