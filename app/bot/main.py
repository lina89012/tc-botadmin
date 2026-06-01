"""
Точка входа для чат-бота. Запуск: python -m app.bot.main
"""
from __future__ import annotations

import json
import random
import time
import sys

from loguru import logger
import vk_api
from vk_api.bot_longpoll import VkBotLongPoll, VkBotEventType

from app.config import settings
from app.db.init_db import init_db
from app.bot.handlers import BotHandler
from app.bot.notifications import AdminNotifier


def _make_sender(api):
    def _send(vk_user_id: int, text: str, keyboard: str | None = None) -> None:
        params = {
            "peer_id": vk_user_id,
            "random_id": random.randint(-2**31, 2**31 - 1),
            "message": text,
            "dont_parse_links": 1,
        }
        if keyboard:
            params["keyboard"] = keyboard
        try:
            api.messages.send(**params)
        except vk_api.exceptions.ApiError as e:
            logger.error(f"VK send failed (uid={vk_user_id}): {e}")
            raise
    return _send


def _make_chat_sender(api):
    """Отправка сообщений в беседу (peer_id — уже абсолютный)."""
    def _send(peer_id: int, text: str) -> None:
        try:
            api.messages.send(
                peer_id=peer_id,
                random_id=random.randint(-2**31, 2**31 - 1),
                message=text,
                dont_parse_links=1,
            )
        except vk_api.exceptions.ApiError as e:
            logger.error(f"VK chat send failed (peer={peer_id}): {e}")
    return _send


def _handle_message_event(api, event) -> None:
    """Обработка нажатия callback-кнопки в беседе техников."""
    try:
        from app.services.tech_router import handle_tech_callback

        obj = event.object
        # payload может быть dict или строкой в зависимости от версии библиотеки
        raw_payload = obj.get("payload") if isinstance(obj, dict) else getattr(obj, "payload", {})
        if isinstance(raw_payload, str):
            try:
                raw_payload = json.loads(raw_payload)
            except Exception:
                raw_payload = {}
        payload = raw_payload or {}

        peer_id = obj.get("peer_id") if isinstance(obj, dict) else getattr(obj, "peer_id", 0)
        user_id = obj.get("user_id") if isinstance(obj, dict) else getattr(obj, "user_id", 0)
        event_id = obj.get("event_id") if isinstance(obj, dict) else getattr(obj, "event_id", "")

        logger.debug(f"MESSAGE_EVENT peer={peer_id} user={user_id} payload={payload}")
        handle_tech_callback(api, event_id, user_id, peer_id, payload)
    except Exception:
        logger.exception("Ошибка обработки MESSAGE_EVENT")


def run() -> None:
    init_db()

    vk_session = vk_api.VkApi(token=settings.VK_GROUP_TOKEN)
    api = vk_session.get_api()
    longpoll = VkBotLongPoll(vk_session, settings.VK_GROUP_ID)

    sender = _make_sender(api)
    chat_sender = _make_chat_sender(api)
    notifier = AdminNotifier(sender=sender)
    handler = BotHandler(sender=sender, notifier=notifier)

    tech_chat_peer = settings.TECH_CHAT_PEER_ID

    logger.info(f"Bot started. group_id={settings.VK_GROUP_ID}, "
                f"admins={settings.admin_vk_ids_list or 'нет'}, "
                f"tech_chat={tech_chat_peer or 'не задан'}")

    while True:
        try:
            for event in longpoll.listen():

                # --- callback-кнопки (Принял / Готово) ---
                if event.type == VkBotEventType.MESSAGE_EVENT:
                    _handle_message_event(api, event)
                    continue

                if event.type != VkBotEventType.MESSAGE_NEW:
                    continue

                msg = event.object.message
                vk_user_id = msg["from_id"]
                peer_id = msg.get("peer_id", vk_user_id)
                text = msg.get("text", "")
                payload = msg.get("payload")

                # --- сообщения из беседы техников (/accept, /done) ---
                if tech_chat_peer and peer_id == tech_chat_peer:
                    from app.services.tech_router import handle_tech_command
                    handle_tech_command(
                        text=text,
                        vk_user_id=vk_user_id,
                        peer_id=peer_id,
                        sender_fn=chat_sender,
                        api=api,
                    )
                    continue

                # --- обычный диалог с арендатором ---
                logger.debug(f"<- uid={vk_user_id}, text={text!r}, "
                             f"payload={payload!r}, "
                             f"attachments={len(msg.get('attachments', []) or [])}")
                try:
                    handler.handle(vk_user_id, text, payload, message_obj=msg)
                except Exception:
                    logger.exception("Handler error")

        except Exception:
            logger.exception("Long poll error — sleep 3s and retry")
            time.sleep(3)


if __name__ == "__main__":
    logger.remove()
    logger.add(sys.stdout, level="INFO",
               format="<green>{time:HH:mm:ss}</green> <level>{level}</level> | {message}")
    run()
