"""
Авторизация арендатора через VK Silent Token (VK Connect).

В отличие от HMAC-проверки launch-параметров (vk_auth.py — для администраторов
АРМ), Silent Token используется для тихой авторизации арендаторов внутри
Mini App: VK Bridge вызывает VKWebAppGetSilentAuthToken, получает временный
токен, отправляет его на бэкенд. Сервер обменивает его через метод
auth.exchangeSilentAuthToken по сервисному ключу приложения и получает
access_token + user_id.

Эндпоинт:
  POST /api/auth/vk_silent
  body: {"silent_token": "...", "uuid": "..."}
  →    {"access_token": "<JWT>", "vk_user_id": 12345, "tenant_id": 7}

Сервер привязывает vk_user_id к существующему арендатору в БД. Если
арендатор ещё не авторизован (нет записи в Tenant) — возвращается 404 с
сообщением «нужно сначала пройти авторизацию по № договора в чате с ботом».

Документация VK:
  https://dev.vk.com/ru/api/access-token/silent
  https://dev.vk.com/ru/method/auth.exchangeSilentAuthToken
"""
from __future__ import annotations

from typing import Optional
import requests

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session
from loguru import logger

from app.config import settings
from app.db.session import get_db
from app.db import models
from app.api.security import create_access_token


router = APIRouter(prefix="/api/auth", tags=["vk-silent-auth"])


class SilentTokenIn(BaseModel):
    silent_token: str
    uuid: str


class TenantAuthResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    vk_user_id: int
    tenant_id: int
    tenant_name: str
    contract_number: str
    outlet: Optional[str]


def _exchange_silent_token(silent_token: str, uuid_str: str) -> dict:
    """Обмен silent token на access_token через серверный VK API."""
    if not settings.VK_APP_SERVICE_TOKEN:
        raise HTTPException(
            status_code=500,
            detail="VK_APP_SERVICE_TOKEN не задан в .env (нужен Service Token приложения).",
        )

    resp = requests.get(
        "https://api.vk.com/method/auth.exchangeSilentAuthToken",
        params={
            "v": "5.199",
            "access_token": settings.VK_APP_SERVICE_TOKEN,
            "token": silent_token,
            "uuid": uuid_str,
        },
        timeout=10,
    )
    data = resp.json()
    if "error" in data:
        err = data["error"]
        logger.error(f"VK Silent exchange error: {err}")
        raise HTTPException(401, f"Silent token недействителен: {err.get('error_msg', '?')}")
    return data.get("response", {})


@router.post("/vk_silent", response_model=TenantAuthResponse)
def auth_silent(
    payload: SilentTokenIn,
    db: Session = Depends(get_db),
):
    exchanged = _exchange_silent_token(payload.silent_token, payload.uuid)
    vk_user_id = exchanged.get("user_id")
    if not vk_user_id:
        raise HTTPException(401, "VK не вернул user_id")

    tenant = db.query(models.Tenant).filter_by(vk_user_id=int(vk_user_id)).first()
    if tenant is None:
        raise HTTPException(
            404,
            "Арендатор не найден в системе. Сначала пройдите авторизацию по № договора "
            "в чате с ботом сообщества.",
        )

    contract = tenant.contract
    jwt_token = create_access_token(sub=f"tenant_vk:{vk_user_id}")
    return TenantAuthResponse(
        access_token=jwt_token,
        vk_user_id=int(vk_user_id),
        tenant_id=tenant.id,
        tenant_name=contract.tenant_name,
        contract_number=contract.number,
        outlet=contract.outlet,
    )
