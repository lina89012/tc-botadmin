"""
Загрузка фотографий через VK Photo Upload Server.

Сценарий:
  1. Арендатор присылает фото в чат бота (attachment типа photo).
  2. Бот в обработчике входящего сообщения парсит attachments и сохраняет
     photo_id (формат "photoN_M") в JSON-поле photo_ids текущей заявки.
  3. Админ в АРМ видит фото по ссылке https://vk.com/photo<photo_id>

Для админских действий по загрузке фото в чат — функция
upload_photo_to_message_chat() через photos.getMessagesUploadServer.
"""
from __future__ import annotations

from typing import List, Dict, Optional
import requests
from loguru import logger

from app.config import settings


def parse_photo_attachments(message_obj: dict) -> List[str]:
    """
    Извлекает photo_id из вложений сообщения VK.
    message_obj — это dict из event.object.message Long Poll.
    Возвращает список строк вида "photo123_456_abc".
    """
    out: List[str] = []
    for att in message_obj.get("attachments", []) or []:
        if att.get("type") != "photo":
            continue
        photo = att.get("photo", {})
        owner_id = photo.get("owner_id")
        photo_id = photo.get("id")
        access_key = photo.get("access_key")
        if owner_id is None or photo_id is None:
            continue
        s = f"photo{owner_id}_{photo_id}"
        if access_key:
            s += f"_{access_key}"
        out.append(s)
    return out


def vk_photo_url(photo_id: str) -> str:
    """Преобразует photo123_456 в URL для просмотра."""
    return f"https://vk.com/{photo_id}"


def upload_photo_to_message_chat(peer_id: int, image_bytes: bytes,
                                  filename: str = "photo.jpg") -> Optional[str]:
    """
    Загружает изображение в чат с пользователем через VK API.
    Возвращает photo_id (для прикрепления к сообщению) или None при ошибке.

    Используется когда админ хочет прислать арендатору картинку (схему, бланк).
    """
    if not settings.VK_GROUP_TOKEN:
        logger.error("VK_GROUP_TOKEN не задан")
        return None

    try:
        # 1. Получить upload-сервер
        r = requests.get(
            "https://api.vk.com/method/photos.getMessagesUploadServer",
            params={
                "access_token": settings.VK_GROUP_TOKEN,
                "v": "5.199",
                "peer_id": peer_id,
            },
            timeout=10,
        )
        data = r.json()
        if "error" in data:
            logger.error(f"getMessagesUploadServer: {data['error']}")
            return None
        upload_url = data["response"]["upload_url"]

        # 2. Загрузить файл
        files = {"photo": (filename, image_bytes, "image/jpeg")}
        r = requests.post(upload_url, files=files, timeout=20)
        upload_resp = r.json()

        # 3. Сохранить
        r = requests.get(
            "https://api.vk.com/method/photos.saveMessagesPhoto",
            params={
                "access_token": settings.VK_GROUP_TOKEN,
                "v": "5.199",
                **upload_resp,
            },
            timeout=10,
        )
        save_resp = r.json()
        if "error" in save_resp:
            logger.error(f"saveMessagesPhoto: {save_resp['error']}")
            return None
        saved = save_resp["response"][0]
        return f"photo{saved['owner_id']}_{saved['id']}"
    except Exception:
        logger.exception("upload_photo_to_message_chat failed")
        return None
