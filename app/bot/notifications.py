"""
Отправка уведомлений администраторам.

Sender внедряется снаружи (тот же, что и в BotHandler), чтобы не тащить
сюда vk_api напрямую и легко тестировать.

ВАЖНО про лимиты ВК: бот может писать пользователю только если этот
пользователь сам когда-то написал в сообщество. Поэтому каждый VK user_id
из ADMIN_VK_IDS должен один раз отправить сообществу любое сообщение
(например, «привет»). После этого бот сможет ему писать.
"""
from __future__ import annotations

from datetime import datetime
from typing import Callable, Optional, List

from loguru import logger

from app.config import settings


SenderFn = Callable[[int, str, Optional[str]], None]


class AdminNotifier:
    def __init__(self, sender: SenderFn):
        self.send = sender
        self.admin_ids: List[int] = settings.admin_vk_ids_list
        if not self.admin_ids:
            logger.warning(
                "ADMIN_VK_IDS не задан в .env — уведомления администраторам отключены."
            )

    # ─── низкоуровневый метод ────────────────────────────────────────────────

    def notify_all(self, text: str) -> None:
        """Отправить одно сообщение всем администраторам."""
        if not self.admin_ids:
            logger.info(f"[admin-notify, no recipients] {text[:120]}")
            return
        for uid in self.admin_ids:
            try:
                self.send(uid, text, None)
                logger.info(f"Admin notify -> {uid} OK")
            except Exception as e:
                logger.error(f"Admin notify -> {uid} FAILED: {e}")

    # ─── высокоуровневые методы ──────────────────────────────────────────────

    def notify_new_request(self, req, tenant, req_type: str, details: str) -> None:
        """Уведомление о новой заявке любого типа."""
        from app.bot import texts
        category = texts.CATEGORY_RU.get(req.category.value, req.category.value) \
            if hasattr(req, "category") else req_type
        priority = texts.PRIORITY_RU.get(req.priority.value, req.priority.value)
        sla = req.sla_deadline.strftime("%d.%m.%Y %H:%M") if req.sla_deadline else "—"
        contract = tenant.contract
        text = texts.ADMIN_NOTIFY_TPL.format(
            req_id=req.id,
            category=category,
            priority=priority,
            tenant_name=contract.tenant_name,
            contract_number=contract.number,
            details=details,
            sla=sla,
        )
        self.notify_all(text)

    def notify_admin_message(self, msg, tenant) -> None:
        """Пересылка свободного сообщения арендатора администраторам."""
        from app.bot import texts
        contract = tenant.contract
        text = texts.ADMIN_NOTIFY_MESSAGE.format(
            tenant_name=contract.tenant_name,
            contract_number=contract.number,
            outlet=contract.outlet or "—",
            vk_user_id=tenant.vk_user_id,
            text=msg.text,
        )
        self.notify_all(text)

    def notify_rating_received(
        self,
        req_type: str,
        req_id: int,
        stars: int,
        comment: Optional[str],
        tenant,
    ) -> None:
        """Уведомление об оценке качества обслуживания."""
        from app.bot import texts
        text = texts.ADMIN_NOTIFY_RATING.format(
            tenant_name=tenant.contract.tenant_name,
            req_id=req_id,
            req_type=req_type,
            stars=stars,
            comment=comment or "—",
        )
        self.notify_all(text)


# ─── формирование заявления на пропуск ──────────────────────────────────────

def render_pass_application(
    *,
    applicant_name: str,
    outlet: str,
    employee_name: str,
    employee_phone: str,
    date_str: Optional[str] = None,
) -> str:
    """Собирает текст заявления по шаблону, заполняя поля бланка."""
    from app.bot.texts import PASS_APPLICATION_TEMPLATE
    if date_str is None:
        date_str = datetime.now().strftime("%d.%m.%Y")
    return PASS_APPLICATION_TEMPLATE.format(
        recipient_title=settings.PASS_RECIPIENT_TITLE,
        recipient_org=settings.PASS_RECIPIENT_ORG,
        recipient_name=settings.PASS_RECIPIENT_NAME,
        applicant_name=applicant_name,
        outlet=outlet or "—",
        employee_name=employee_name,
        employee_phone=employee_phone,
        date=date_str,
    )
