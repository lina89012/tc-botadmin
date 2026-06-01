"""
Авторизация в VK Mini App.

VK при открытии Mini App в iframe передаёт launch-параметры в query-string,
подписывая их HMAC-SHA256 с использованием "Защищённого ключа" (Secure key)
вашего приложения.

Алгоритм проверки подписи (по официальной документации vk.com/dev/vk_apps_docs3):
  1. Из всех параметров запроса оставить только те, что начинаются на 'vk_'.
  2. Отсортировать их по имени параметра в алфавитном порядке.
  3. Собрать query-string в виде key=value&key=value (URL-encoded).
  4. Вычислить HMAC-SHA256(secure_key, query_string).
  5. Закодировать результат в URL-safe base64 без padding.
  6. Сравнить с параметром `sign` из исходного запроса.

После успешной проверки извлекаем `vk_user_id` и сверяем со списком
ADMIN_VK_IDS. Если совпадает — выдаём JWT, который АРМ-фронтенд будет
использовать для последующих запросов к API.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
from typing import Dict, Optional
from urllib.parse import urlencode, parse_qs

from fastapi import APIRouter, HTTPException, Depends
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.config import settings
from app.db.session import get_db
from app.api.security import create_access_token


router = APIRouter(prefix="/api/auth", tags=["vk-auth"])


def _verify_signature(query_string: str, secret: str) -> Optional[Dict[str, str]]:
    """
    Принимает query string (без префикса '?') и secure key.
    Возвращает словарь vk_* параметров, если подпись валидна, иначе None.
    """
    if not secret:
        return None

    # parse_qs возвращает значения-списки; нам нужны строки
    raw = parse_qs(query_string, keep_blank_values=True)
    params: Dict[str, str] = {k: v[0] for k, v in raw.items() if v}

    sign = params.pop("sign", None)
    if not sign:
        return None

    # Только vk_* параметры, отсортированные
    vk_params = {k: v for k, v in params.items() if k.startswith("vk_")}
    if not vk_params:
        return None

    # urlencode сам сортирует если передать tuples в отсортированном порядке
    ordered = sorted(vk_params.items(), key=lambda x: x[0])
    encoded = urlencode(ordered)

    expected = hmac.new(
        key=secret.encode("utf-8"),
        msg=encoded.encode("utf-8"),
        digestmod=hashlib.sha256,
    ).digest()
    expected_b64 = base64.urlsafe_b64encode(expected).decode("utf-8").rstrip("=")

    if not hmac.compare_digest(expected_b64, sign):
        return None
    return vk_params


class LaunchParamsIn(BaseModel):
    """Фронт шлёт нам исходную launch-строку from window.location.search."""
    query_string: str


class VKAuthResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    vk_user_id: int
    is_admin: bool


@router.post("/vk", response_model=VKAuthResponse)
def auth_vk_miniapp(
    payload: LaunchParamsIn,
    db: Session = Depends(get_db),
):
    """
    Принимает launch-параметры от VK Mini App, верифицирует подпись и,
    если пользователь — администратор, выдаёт JWT.

    На фронте использовать как:
        const params = window.location.search.slice(1); // без '?'
        const res = await fetch('/api/auth/vk', {
            method: 'POST',
            headers: {'Content-Type': 'application/json'},
            body: JSON.stringify({ query_string: params }),
        });
    """
    if not settings.VK_APP_SECURE_KEY:
        raise HTTPException(
            status_code=500,
            detail="VK_APP_SECURE_KEY не задан в .env — невозможно проверить подпись.",
        )

    qs = payload.query_string.lstrip("?").strip()
    if not qs:
        raise HTTPException(400, "Пустые launch-параметры")

    verified = _verify_signature(qs, settings.VK_APP_SECURE_KEY)
    if verified is None:
        raise HTTPException(401, "Подпись не прошла проверку")

    # Опционально: проверка vk_app_id (защита от кросс-приложений)
    if settings.VK_APP_ID:
        app_id_param = verified.get("vk_app_id")
        if app_id_param and int(app_id_param) != settings.VK_APP_ID:
            raise HTTPException(401, "Несовпадение vk_app_id")

    vk_user_id_str = verified.get("vk_user_id")
    if not vk_user_id_str:
        raise HTTPException(400, "vk_user_id отсутствует в параметрах")
    try:
        vk_user_id = int(vk_user_id_str)
    except ValueError:
        raise HTTPException(400, "vk_user_id не число")

    # Проверяем, что это администратор
    admin_ids = settings.admin_vk_ids_list
    is_admin = vk_user_id in admin_ids
    if not is_admin:
        raise HTTPException(
            403,
            f"Пользователь {vk_user_id} не в списке администраторов. "
            f"Добавьте его VK ID в ADMIN_VK_IDS в .env.",
        )

    # Выпускаем JWT (sub = vk:<user_id> чтобы отличить от логина админа)
    token = create_access_token(sub=f"vk:{vk_user_id}")
    return VKAuthResponse(
        access_token=token,
        vk_user_id=vk_user_id,
        is_admin=is_admin,
    )
