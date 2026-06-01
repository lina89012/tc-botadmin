"""
Маршрутизация технических заявок в беседу техников ВКонтакте.

Флоу:
  1. Новая заявка → dispatch_to_workers_chat() → карточка с кнопкой [Принял заявку]
  2. Техник нажимает [Принял] → handle_tech_callback() → статус tech_accepted,
     кнопка меняется на [Готово], арендатор получает уведомление с ETA
  3. Техник нажимает [Готово] → handle_tech_callback() → статус done,
     арендатор получает запрос оценки

Также поддерживаются текстовые команды в чате:
  /accept N   — принять заявку
  /done N     — завершить заявку
"""
from __future__ import annotations

import json
import re
from datetime import datetime
from typing import Optional

from loguru import logger
from sqlalchemy.orm import Session

from app.config import settings
from app.db import models
from app.db.session import SessionLocal
from app.services.vk_messaging import send_to_peer, answer_callback, edit_peer_msg


# ─── клавиатуры для беседы техников ─────────────────────────────────────────

def _kb_accept(req_id: int) -> str:
    """Кнопка «Принял заявку» — показывается в новой карточке."""
    return json.dumps({
        "inline": True,
        "buttons": [[
            {
                "action": {
                    "type": "callback",
                    "label": "Принял заявку",
                    "payload": json.dumps(
                        {"cmd": "tech_accept", "req_id": req_id},
                        ensure_ascii=False,
                    ),
                },
                "color": "positive",
            }
        ]],
    }, ensure_ascii=False)


def _kb_done(req_id: int) -> str:
    """Кнопка «Готово» — показывается после того, как кто-то принял."""
    return json.dumps({
        "inline": True,
        "buttons": [[
            {
                "action": {
                    "type": "callback",
                    "label": "Готово — работа выполнена",
                    "payload": json.dumps(
                        {"cmd": "tech_done", "req_id": req_id},
                        ensure_ascii=False,
                    ),
                },
                "color": "primary",
            }
        ]],
    }, ensure_ascii=False)


_KB_EMPTY = json.dumps({"inline": True, "buttons": []})


# ─── форматирование карточки заявки ─────────────────────────────────────────

_PRIO = {
    models.Priority.critical: "[!] КРИТИЧЕСКИЙ",
    models.Priority.high:     "[!] Высокий",
    models.Priority.medium:   "Средний",
    models.Priority.low:      "Низкий",
}

_WORKER_RU = {
    models.WorkerType.electric:    "Электрик",
    models.WorkerType.plumbing:    "Сантехник",
    models.WorkerType.ventilation: "Инженер ВКМ",
    models.WorkerType.elevator:    "Лифтёр",
    models.WorkerType.handyman:    "Разнорабочий",
}


def _card_new(req: models.WorkRequest, tenant: models.Tenant, eta_str: str) -> str:
    contract = tenant.active_contract if tenant.active_contract_id else tenant.contract
    sla_str = req.sla_deadline.strftime("%d.%m %H:%M") if req.sla_deadline else "—"
    worker_type = req.confirmed_work_type or req.predicted_work_type
    worker_ru = _WORKER_RU.get(worker_type, "—") if worker_type else "—"
    prio_str = _PRIO.get(req.priority, req.priority.value)
    return (
        f"НОВАЯ ЗАЯВКА #{req.id}\n"
        f"Специалист: {worker_ru}\n"
        f"Приоритет: {prio_str}\n"
        f"ТТ: {contract.outlet or '—'} ({contract.tenant_name})\n"
        f"Описание: {req.description[:300]}\n"
        f"Выполнение до: {sla_str}\n"
        f"ETA прибытия: {eta_str}"
    )


def _card_accepted(req: models.WorkRequest, tenant: models.Tenant,
                   eta_str: str, worker_vk_id: int) -> str:
    contract = tenant.active_contract if tenant.active_contract_id else tenant.contract
    return (
        f"[В РАБОТЕ] Заявка #{req.id}\n"
        f"Принял: @id{worker_vk_id}\n"
        f"ТТ: {contract.outlet or '—'}\n"
        f"Описание: {req.description[:200]}\n"
        f"ETA: {eta_str}"
    )


def _card_done(req: models.WorkRequest, tenant: models.Tenant,
               worker_vk_id: int) -> str:
    contract = tenant.active_contract if tenant.active_contract_id else tenant.contract
    return (
        f"[ВЫПОЛНЕНО] Заявка #{req.id}\n"
        f"Завершил: @id{worker_vk_id}\n"
        f"ТТ: {contract.outlet or '—'}"
    )


# ─── вычисление ETA ──────────────────────────────────────────────────────────

def _get_eta_str(db: Session, req: models.WorkRequest) -> str:
    try:
        from app.services.sla import compute_dynamic_deadline
        worker_type = req.confirmed_work_type or req.predicted_work_type
        if worker_type is None:
            return "—"
        eta = compute_dynamic_deadline(db, worker_type, req.priority)
        now = datetime.utcnow()
        delta_h = (eta - now).total_seconds() / 3600
        if delta_h <= 0:
            return eta.strftime("%d.%m в %H:%M")
        if delta_h < 1:
            mins = int((eta - now).total_seconds() / 60)
            return f"~{mins} мин"
        if delta_h < 24:
            return f"~{int(delta_h)} ч ({eta.strftime('%H:%M')})"
        return eta.strftime("%d.%m.%Y к %H:%M")
    except Exception as exc:
        logger.warning(f"_get_eta_str: {exc}")
        return "—"


# ─── определить peer_id беседы техников ─────────────────────────────────────

def _get_chat_peer(db: Session, worker_type) -> Optional[int]:
    """
    Ищет peer_id беседы для данного типа специалиста.
    Сначала — по таблице technician_chats, затем — TECH_CHAT_PEER_ID из .env.
    """
    if worker_type is not None:
        chat = db.query(models.TechnicianChat).filter_by(
            worker_type=worker_type, is_active=True
        ).first()
        if chat:
            return chat.vk_peer_id
    if settings.TECH_CHAT_PEER_ID:
        return settings.TECH_CHAT_PEER_ID
    return None


# ─── отправка новой заявки в беседу техников ─────────────────────────────────

def dispatch_to_workers_chat(
    req: models.WorkRequest,
    tenant: models.Tenant,
    api=None,
) -> bool:
    """
    Отправить карточку заявки в беседу техников.
    api — объект vk_api (нужен для сохранения msg_id).
    Возвращает True при успехе.
    """
    worker_type = req.confirmed_work_type or req.predicted_work_type

    with SessionLocal() as db:
        peer_id = _get_chat_peer(db, worker_type)
        eta_str = _get_eta_str(db, req)

    if not peer_id:
        logger.error(
            f"WorkRequest #{req.id}: беседа техников не настроена — "
            f"peer_id не найден ни в technician_chats, ни в TECH_CHAT_PEER_ID"
        )
        return False
    logger.info(f"WorkRequest #{req.id}: отправляем в беседу peer_id={peer_id}")

    card = _card_new(req, tenant, eta_str)
    kb = _kb_accept(req.id)

    msg_id = send_to_peer(peer_id, card, keyboard=kb)
    if not msg_id:
        return False

    # Сохраняем msg_id для последующего редактирования
    with SessionLocal() as db:
        r = db.get(models.WorkRequest, req.id)
        if r:
            r.tech_chat_msg_id = msg_id
            db.commit()

    logger.info(f"WorkRequest #{req.id} -> chat peer={peer_id}, msg_id={msg_id}")
    return True


# ─── обработка callback-событий от кнопок ────────────────────────────────────

def handle_tech_callback(
    api,
    event_id: str,
    user_id: int,
    peer_id: int,
    payload: dict,
) -> bool:
    """
    Обрабатывает нажатие callback-кнопок в беседе техников.
    api — объект vk_api для answer_callback и edit_peer_msg.
    Возвращает True если команда распознана.
    """
    cmd = payload.get("cmd")
    req_id = payload.get("req_id")
    if not cmd or not req_id:
        return False

    if cmd == "tech_accept":
        return _cb_accept(api, event_id, user_id, peer_id, req_id)
    if cmd == "tech_done":
        return _cb_done(api, event_id, user_id, peer_id, req_id)
    return False


def _cb_accept(api, event_id: str, worker_vk_id: int,
               peer_id: int, req_id: int) -> bool:
    with SessionLocal() as db:
        req = db.get(models.WorkRequest, req_id)
        if req is None:
            answer_callback(api, event_id, worker_vk_id, peer_id,
                            f"Заявка #{req_id} не найдена.")
            return True
        if req.status not in (
            models.RequestStatus.new,
            models.RequestStatus.auto_accepted,
            models.RequestStatus.accepted,
        ):
            answer_callback(api, event_id, worker_vk_id, peer_id,
                            f"Заявка #{req_id} уже имеет статус: {req.status.value}")
            return True

        req.status = models.RequestStatus.tech_accepted
        req.accepted_by_worker_id = worker_vk_id
        req.accepted_at = datetime.utcnow()

        tenant = db.get(models.Tenant, req.tenant_id)
        eta_str = _get_eta_str(db, req)
        msg_id = req.tech_chat_msg_id
        db.commit()

        logger.info(f"WorkRequest #{req_id} accepted by vk={worker_vk_id}")

    # Ответ на callback (убираем спиннер)
    answer_callback(api, event_id, worker_vk_id, peer_id,
                    f"Принято! Заявка #{req_id} взята в работу.")

    # Редактируем карточку: меняем текст и кнопку на "Готово"
    if msg_id and tenant:
        accepted_card = _card_accepted(req, tenant, eta_str, worker_vk_id)
        edit_peer_msg(api, peer_id, msg_id, accepted_card, keyboard=_kb_done(req_id))

    # Уведомляем арендатора
    if tenant:
        try:
            from app.services.vk_messaging import send_to_peer as _sp
            _sp(
                tenant.vk_user_id,
                f"Ваша заявка #{req_id} принята специалистом.\n"
                f"Ожидаемое время прибытия: {eta_str}",
            )
        except Exception as exc:
            logger.error(f"Не удалось уведомить арендатора: {exc}")

    return True


def _cb_done(api, event_id: str, worker_vk_id: int,
             peer_id: int, req_id: int) -> bool:
    with SessionLocal() as db:
        req = db.get(models.WorkRequest, req_id)
        if req is None:
            answer_callback(api, event_id, worker_vk_id, peer_id,
                            f"Заявка #{req_id} не найдена.")
            return True
        if req.status == models.RequestStatus.done:
            answer_callback(api, event_id, worker_vk_id, peer_id,
                            f"Заявка #{req_id} уже выполнена.")
            return True

        req.status = models.RequestStatus.done
        req.completed_at = datetime.utcnow()
        req.closed_at = datetime.utcnow()
        tenant = db.get(models.Tenant, req.tenant_id)
        msg_id = req.tech_chat_msg_id
        db.commit()

        logger.info(f"WorkRequest #{req_id} done by vk={worker_vk_id}")

    # Ответ на callback
    answer_callback(api, event_id, worker_vk_id, peer_id,
                    f"Заявка #{req_id} закрыта. Отличная работа!")

    # Редактируем карточку — убираем кнопки
    if msg_id and tenant:
        done_card = _card_done(req, tenant, worker_vk_id)
        edit_peer_msg(api, peer_id, msg_id, done_card, keyboard=_KB_EMPTY)

    # Запускаем диалог оценки у арендатора
    if tenant:
        try:
            from app.bot.handlers import request_rating_from_tenant
            from app.services.vk_messaging import send_to_peer as _sp
            request_rating_from_tenant(
                sender=lambda uid, txt, kb=None: _sp(uid, txt, keyboard=kb),
                vk_user_id=tenant.vk_user_id,
                req_type="work",
                req_id=req_id,
            )
        except Exception as exc:
            logger.error(f"Не удалось запустить диалог оценки: {exc}")

    return True


# ─── текстовые команды техников в беседе ────────────────────────────────────

def handle_tech_command(
    text: str,
    vk_user_id: int,
    peer_id: int,
    sender_fn,
    api=None,
) -> bool:
    """
    Обрабатывает /accept N и /done N в беседе техников (для тех, кто предпочитает
    текстовые команды вместо кнопок). Возвращает True если команда распознана.
    """
    text = (text or "").strip()

    m = re.match(r"^/accept\s+(\d+)$", text, re.IGNORECASE)
    if m:
        req_id = int(m.group(1))
        return _txt_accept(req_id, vk_user_id, peer_id, sender_fn, api)

    m = re.match(r"^/done\s+(\d+)$", text, re.IGNORECASE)
    if m:
        req_id = int(m.group(1))
        return _txt_done(req_id, vk_user_id, peer_id, sender_fn, api)

    return False


def _txt_accept(req_id: int, worker_vk_id: int, peer_id: int, sender_fn, api) -> bool:
    with SessionLocal() as db:
        req = db.get(models.WorkRequest, req_id)
        if req is None:
            sender_fn(peer_id, f"Заявка #{req_id} не найдена.")
            return True
        if req.status not in (
            models.RequestStatus.new,
            models.RequestStatus.auto_accepted,
            models.RequestStatus.accepted,
        ):
            sender_fn(peer_id,
                      f"Заявка #{req_id} уже имеет статус «{req.status.value}».")
            return True

        req.status = models.RequestStatus.tech_accepted
        req.accepted_by_worker_id = worker_vk_id
        req.accepted_at = datetime.utcnow()
        tenant = db.get(models.Tenant, req.tenant_id)
        eta_str = _get_eta_str(db, req)
        msg_id = req.tech_chat_msg_id
        db.commit()

    sender_fn(peer_id, f"Заявка #{req_id} принята (VK ID {worker_vk_id}).")

    if msg_id and api and tenant:
        accepted_card = _card_accepted(req, tenant, eta_str, worker_vk_id)
        edit_peer_msg(api, peer_id, msg_id, accepted_card, keyboard=_kb_done(req_id))

    if tenant:
        try:
            from app.services.vk_messaging import send_to_peer as _sp
            _sp(tenant.vk_user_id,
                f"Ваша заявка #{req_id} принята специалистом.\n"
                f"Ожидаемое время прибытия: {eta_str}")
        except Exception as exc:
            logger.error(f"Уведомление арендатора: {exc}")
    return True


def _txt_done(req_id: int, worker_vk_id: int, peer_id: int, sender_fn, api) -> bool:
    with SessionLocal() as db:
        req = db.get(models.WorkRequest, req_id)
        if req is None:
            sender_fn(peer_id, f"Заявка #{req_id} не найдена.")
            return True
        if req.status == models.RequestStatus.done:
            sender_fn(peer_id, f"Заявка #{req_id} уже выполнена.")
            return True

        req.status = models.RequestStatus.done
        req.completed_at = datetime.utcnow()
        req.closed_at = datetime.utcnow()
        tenant = db.get(models.Tenant, req.tenant_id)
        msg_id = req.tech_chat_msg_id
        db.commit()

    sender_fn(peer_id,
              f"Заявка #{req_id} выполнена. Арендатор получит уведомление.")

    if msg_id and api and tenant:
        done_card = _card_done(req, tenant, worker_vk_id)
        edit_peer_msg(api, peer_id, msg_id, done_card, keyboard=_KB_EMPTY)

    if tenant:
        try:
            from app.bot.handlers import request_rating_from_tenant
            from app.services.vk_messaging import send_to_peer as _sp
            request_rating_from_tenant(
                sender=lambda uid, txt, kb=None: _sp(uid, txt, keyboard=kb),
                vk_user_id=tenant.vk_user_id,
                req_type="work",
                req_id=req_id,
            )
        except Exception as exc:
            logger.error(f"Запуск диалога оценки: {exc}")
    return True
