"""
Загрузка конфигурации из .env.
"""
from pathlib import Path
from typing import List
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


BASE_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    # === VK community (для бота) ===
    VK_GROUP_TOKEN: str
    VK_GROUP_ID: int
    VK_CONFIRMATION_TOKEN: str = ""
    VK_SECRET_KEY: str = ""

    # === VK Mini App ===
    VK_APP_ID: int = 0
    VK_APP_SECURE_KEY: str = ""
    VK_APP_SERVICE_TOKEN: str = ""        # для Silent Token валидации
    VK_NOTIFICATIONS_ENABLED: bool = True  # включить push через notifications

    # === Администраторы и руководитель ===
    ADMIN_VK_IDS: str = ""
    SUPERVISOR_VK_IDS: str = ""            # руководители — получают эскалации
    ADMIN_CONTACT_INFO: str = ""

    # === DB ===
    DATABASE_URL: str = "sqlite:///./rental_bot.db"

    # === Auth ===
    JWT_SECRET: str = Field(min_length=16)
    JWT_ALGORITHM: str = "HS256"
    JWT_EXPIRES_MIN: int = 720

    # === App ===
    APP_HOST: str = "0.0.0.0"
    APP_PORT: int = 8000
    UPLOAD_DIR: str = "./app/uploads"
    ML_MODEL_PATH: str = "./ml_data/model.joblib"

    # === Default admin ===
    DEFAULT_ADMIN_LOGIN: str = "admin"
    DEFAULT_ADMIN_PASSWORD: str = "admin123"
    DEFAULT_ADMIN_NAME: str = "Admin"

    # === Бланк пропуска ===
    PASS_RECIPIENT_TITLE: str = "Директору Отдела службы безопасности"
    PASS_RECIPIENT_ORG: str = 'ООО "PGt.ru"'
    PASS_RECIPIENT_NAME: str = "Степанову С. С."

    # === SLA (часы до закрытия заявки) ===
    # По требованиям ВКР: critical ≤ 4ч, high ≤ 24ч, medium ≤ 72ч, low ≤ 168ч
    SLA_CRITICAL_HOURS: int = 4
    SLA_HIGH_HOURS: int = 24
    SLA_MEDIUM_HOURS: int = 72
    SLA_LOW_HOURS: int = 168

    # Как часто фоновый сервис проверяет просрочки (минут)
    ESCALATION_CHECK_INTERVAL_MIN: int = 5

    # === Беседа техников ===
    # peer_id беседы ВКонтакте, куда бот отправляет заявки для техников.
    # Формат: 2000000000 + chat_id. Пример: беседа 402 → 2000000402.
    # 0 = отправка в беседу отключена.
    TECH_CHAT_PEER_ID: int = 0

    # === Anti-spam ===
    MAX_REQUESTS_PER_HOUR: int = 20   # ВКР: максимум 20 заявок в час с одного tenant_id

    # === ML ===
    ML_CONFIDENCE_THRESHOLD: float = 0.65
    ML_LEVEL: str = "tfidf"   # tfidf | rubert (будущее)

    model_config = SettingsConfigDict(
        env_file=str(BASE_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @property
    def admin_vk_ids_list(self) -> List[int]:
        return self._parse_int_list(self.ADMIN_VK_IDS)

    @property
    def supervisor_vk_ids_list(self) -> List[int]:
        return self._parse_int_list(self.SUPERVISOR_VK_IDS)

    @staticmethod
    def _parse_int_list(raw: str) -> List[int]:
        if not raw:
            return []
        out = []
        for chunk in raw.split(","):
            chunk = chunk.strip()
            if chunk.isdigit():
                out.append(int(chunk))
        return out


settings = Settings()
