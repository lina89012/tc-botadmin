"""
Эндпоинты смены статуса заявок + триггер оценки качества от арендатора
после статуса 'done'.

PATCH /api/requests/import-export/{id}/status
PATCH /api/requests/work/{id}/status
PATCH /api/requests/pass/{id}/status
"""
from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session
from loguru import logger

from app.db.session import get_db
from app.db import models
from app.api.security import get_current_admin
from app.services.vk_messaging import send_message
from app.bot.handlers import request_rating_from_tenant


router = APIRouter(prefix="/api/requests", tags=["status"])


class StatusPatch(BaseModel):
    status: str
    comment: Optional[str] = None


def _status_text_ru(status: str) -> str:
    return {
        "new":               "новая",
        "accepted":          "принята",
        "in_progress":       "принята в работу",
        "awaiting_approval": "ожидает согласования",
        "done":              "выполнена",
        "closed":            "закрыта",
        "rejected":          "отклонена",
    }.get(status, status)


def _notify_tenant(tenant, kind_ru, req_id, new_status, comment):
    text = (
        f"Статус вашей заявки изменён.\n"
        f"{kind_ru} N{req_id}: {_status_text_ru(new_status)}."
    )
    if comment:
        text += f"\n\nКомментарий администратора: {comment}"
    send_message(tenant.vk_user_id, text)


def _trigger_rating_if_done(tenant, req_type, req_id, new_status):
    if new_status != "done":
        return
    try:
        request_rating_from_tenant(
            sender=lambda uid, txt, kb=None: send_message(uid, txt),
            vk_user_id=tenant.vk_user_id,
            req_type=req_type,
            req_id=req_id,
        )
    except Exception:
        logger.exception("Ошибка запуска диалога оценки")


def _apply(db, model_cls, req_type, kind_ru, req_id, payload):
    obj = db.get(model_cls, req_id)
    if obj is None:
        raise HTTPException(404, "Заявка не найдена")
    try:
        new_status = models.RequestStatus(payload.status)
    except ValueError:
        raise HTTPException(400, f"Неверный статус: {payload.status}")

    obj.status = new_status
    if new_status in (
        models.RequestStatus.done,
        models.RequestStatus.closed,
        models.RequestStatus.rejected,
    ):
        obj.closed_at = datetime.utcnow()

    tenant = db.get(models.Tenant, obj.tenant_id)
    db.commit()
    db.refresh(obj)
    logger.info(f"{kind_ru} #{req_id} -> {payload.status}")

    if tenant is not None:
        _notify_tenant(tenant, kind_ru, req_id, payload.status, payload.comment)
        _trigger_rating_if_done(tenant, req_type, req_id, payload.status)

    return obj


@router.patch("/import-export/{req_id}/status")
def patch_impex_status(
    req_id: int,
    payload: StatusPatch,
    db: Session = Depends(get_db),
    _admin=Depends(get_current_admin),
):
    obj = _apply(db, models.ImportExportRequest, "impex",
                 "Заявка на ввоз/вывоз", req_id, payload)
    return {"id": obj.id, "status": obj.status.value}


@router.patch("/work/{req_id}/status")
def patch_work_status(
    req_id: int,
    payload: StatusPatch,
    db: Session = Depends(get_db),
    _admin=Depends(get_current_admin),
):
    obj = _apply(db, models.WorkRequest, "work",
                 "Заявка на работы", req_id, payload)
    return {"id": obj.id, "status": obj.status.value}


@router.patch("/pass/{req_id}/status")
def patch_pass_status(
    req_id: int,
    payload: StatusPatch,
    db: Session = Depends(get_db),
    _admin=Depends(get_current_admin),
):
    obj = _apply(db, models.PassRequest, "pass",
                 "Заявление на пропуск", req_id, payload)
    return {"id": obj.id, "status": obj.status.value}
