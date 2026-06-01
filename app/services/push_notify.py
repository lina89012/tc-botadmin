"""
Push-уведомления через VK Notifications API.

Когда пользователь в Mini App соглашается на уведомления через
VKWebAppAllowNotifications, флаг push_allowed=True сохраняется в Tenant.
Только тогда сервер может отправлять ему push-уведомления через
notifications.sendMessage (только для пользователей-получателей,
авторизованных через VK App).

Документация: https://dev.vk.com/ru/method/notifications.sendMessage
"""
from __future__ import annotations

from typing import List, Optional
import requests
from loguru import logger

from app.config import settings


def send_push(user_id: int, message: str,
              fragment: Optional[str] = None,
              group_id: Optional[int] = None) -> bool:
    """
    Отправить push-уведомление одному пользователю.

    Параметры:
      user_id  — VK ID получателя; должен иметь push_allowed=True.
      message  — текст до 254 символов.
      fragment — фрагмент URL Mini App (например "#requests/42"), куда
                 откроется приложение при клике по уведомлению.
      group_id — ID сообщества (если требуется).
    """
    if not settings.VK_NOTIFICATIONS_ENABLED:
        return False
    if not settings.VK_APP_SERVICE_TOKEN:
        logger.warning("VK_APP_SERVICE_TOKEN не задан — push отключены")
        return False

    params = {
        "v": "5.199",
        "access_token": settings.VK_APP_SERVICE_TOKEN,
        "user_ids": str(user_id),
        "message": message[:254],
    }
    if fragment:
        params["fragment"] = fragment
    if group_id or settings.VK_GROUP_ID:
        params["group_id"] = str(group_id or settings.VK_GROUP_ID)

    try:
        resp = requests.post(
            "https://api.vk.com/method/notifications.sendMessage",
            data=params,
            timeout=10,
        )
        data = resp.json()
        if "error" in data:
            logger.error(f"push to {user_id}: {data['error']}")
            return False
        # response — массив, по одному элементу на user_id
        for item in data.get("response", []):
            if item.get("status") is False:
                logger.warning(f"push to {user_id}: {item.get('error', {}).get('description')}")
                return False
        return True
    except Exception:
        logger.exception(f"push to {user_id} failed")
        return False


def send_push_bulk(user_ids: List[int], message: str,
                   fragment: Optional[str] = None) -> int:
    """Массовая отправка push. Возвращает количество успешных."""
    if not user_ids:
        return 0
    success = 0
    # VK API позволяет до 100 user_ids за раз
    for chunk_start in range(0, len(user_ids), 100):
        chunk = user_ids[chunk_start:chunk_start + 100]
        params = {
            "v": "5.199",
            "access_token": settings.VK_APP_SERVICE_TOKEN,
            "user_ids": ",".join(str(u) for u in chunk),
            "message": message[:254],
        }
        if fragment:
            params["fragment"] = fragment
        try:
            resp = requests.post(
                "https://api.vk.com/method/notifications.sendMessage",
                data=params, timeout=15,
            )
            data = resp.json()
            for item in data.get("response", []):
                if item.get("status"):
                    success += 1
        except Exception:
            logger.exception("Bulk push failed")
    logger.info(f"Push отправлено: {success}/{len(user_ids)}")
    return success
