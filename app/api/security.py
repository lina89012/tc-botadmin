"""
JWT + bcrypt для админов АРМ.
Поддерживается два источника:
  - sub="admin_login"  — обычный логин/пароль через POST /api/auth/login
  - sub="vk:<user_id>" — VK Mini App через POST /api/auth/vk
"""
from datetime import datetime, timedelta, timezone
from typing import Optional, Union

from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from jose import jwt, JWTError
from passlib.context import CryptContext
from sqlalchemy.orm import Session

from app.config import settings
from app.db.session import get_db
from app.db import models


pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/auth/login", auto_error=False)


def verify_password(plain: str, hashed: str) -> bool:
    return pwd_context.verify(plain, hashed)


def hash_password(plain: str) -> str:
    return pwd_context.hash(plain)


def create_access_token(sub: str) -> str:
    expire = datetime.now(timezone.utc) + timedelta(minutes=settings.JWT_EXPIRES_MIN)
    return jwt.encode(
        {"sub": sub, "exp": expire},
        settings.JWT_SECRET,
        algorithm=settings.JWT_ALGORITHM,
    )


class VKAdmin:
    """Лёгкая обёртка для VK-админа (нет записи в БД, есть только vk_user_id)."""
    def __init__(self, vk_user_id: int):
        self.vk_user_id = vk_user_id
        self.id = None
        self.login = f"vk:{vk_user_id}"
        self.name = f"VK user {vk_user_id}"
        self.is_active = True


def get_current_admin(
    token: Optional[str] = Depends(oauth2_scheme),
    db: Session = Depends(get_db),
) -> Union[models.Admin, VKAdmin]:
    creds_exc = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Недействительный токен",
        headers={"WWW-Authenticate": "Bearer"},
    )
    if not token:
        raise creds_exc

    try:
        payload = jwt.decode(token, settings.JWT_SECRET, algorithms=[settings.JWT_ALGORITHM])
        sub: Optional[str] = payload.get("sub")
        if not sub:
            raise creds_exc
    except JWTError:
        raise creds_exc

    # VK-админ
    if sub.startswith("vk:"):
        try:
            vk_user_id = int(sub.split(":", 1)[1])
        except ValueError:
            raise creds_exc
        if vk_user_id not in settings.admin_vk_ids_list:
            raise HTTPException(403, "Пользователь больше не в списке администраторов")
        return VKAdmin(vk_user_id=vk_user_id)

    # Обычный админ по логину/паролю
    admin = db.query(models.Admin).filter_by(login=sub, is_active=True).first()
    if admin is None:
        raise creds_exc
    return admin
