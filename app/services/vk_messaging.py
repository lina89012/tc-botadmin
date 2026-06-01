"""
Отправка сообщений и обработка callback-событий VK из FastAPI / tech_router.

send_message    — личное сообщение пользователю (user_id)
send_to_peer    — сообщение в беседу или пользователю (peer_id), поддерживает keyboard
answer_callback — ответ на message_event (убирает "спиннер" у кнопки)
edit_peer_msg   — редактирование сообщения в беседе (обновить кнопки/текст)
"""
import json
import random
from loguru import logger
import vk_api

from app.config import settings


_vk_session = None
_vk_api_obj = None


def get_vk_api():
    """Ленивая инициализация — на случай если бот вообще не нужен в данном процессе."""
    global _vk_session, _vk_api_obj
    if _vk_api_obj is None:
        _vk_session = vk_api.VkApi(token=settings.VK_GROUP_TOKEN)
        _vk_api_obj = _vk_session.get_api()
    return _vk_api_obj


def send_message(vk_user_id: int, text: str) -> bool:
    """
    Отправить личное сообщение пользователю ВК. Возвращает True при успехе.
    Использует peer_id = vk_user_id (для личных сообщений они совпадают).
    """
    return bool(send_to_peer(vk_user_id, text))


def send_to_peer(peer_id: int, text: str, keyboard: str = None) -> int:
    """
    Отправить сообщение в беседу или ЛС (peer_id универсален).
    Возвращает message_id (>0) при успехе, 0 при ошибке.
    """
    try:
        api = get_vk_api()
        params = {
            "peer_id": peer_id,
            "random_id": random.randint(-2 ** 31, 2 ** 31 - 1),
            "message": text,
            "dont_parse_links": 1,
        }
        if keyboard:
            params["keyboard"] = keyboard
        msg_id = api.messages.send(**params)
        logger.info(f"VK msg -> peer={peer_id}: OK (msg_id={msg_id})")
        return msg_id or 0
    except Exception as e:
        logger.error(f"VK msg -> peer={peer_id} FAILED: {e}")
        return 0


def answer_callback(api, event_id: str, user_id: int, peer_id: int,
                    snackbar: str = "") -> None:
    """
    Ответить на message_event — убирает спиннер у callback-кнопки.
    Если snackbar не пустой — показывает уведомление поверх чата.
    """
    try:
        event_data = {}
        if snackbar:
            event_data = {"type": "show_snackbar", "text": snackbar[:90]}
        api.messages.sendMessageEventAnswer(
            event_id=event_id,
            user_id=user_id,
            peer_id=peer_id,
            event_data=json.dumps(event_data, ensure_ascii=False),
        )
    except Exception as e:
        logger.warning(f"answer_callback failed: {e}")


def edit_peer_msg(api, peer_id: int, message_id: int,
                  text: str, keyboard: str = None) -> bool:
    """
    Редактировать ранее отправленное сообщение в беседе.
    Используется для обновления кнопок (Принял -> Готово -> убрать кнопки).
    """
    try:
        params = {
            "peer_id": peer_id,
            "message_id": message_id,
            "message": text,
            "dont_parse_links": 1,
        }
        if keyboard is not None:
            params["keyboard"] = keyboard
        api.messages.edit(**params)
        logger.info(f"VK edit peer={peer_id} msg={message_id}: OK")
        return True
    except Exception as e:
        logger.warning(f"VK edit peer={peer_id} msg={message_id} FAILED: {e}")
        return False
