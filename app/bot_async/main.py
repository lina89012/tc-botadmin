"""
Асинхронный бот на vkbottle 4.x.

Запуск (альтернатива синхронному app.bot.main):
    python -m app.bot_async.main

Архитектура:
  - vkbottle.Bot — основной класс, на нём весь роутинг
  - FSM реализуется через встроенные state-диспетчеры vkbottle
  - Хендлеры в bot_async/handlers/*.py

ПРИМЕЧАНИЕ: это рабочий скелет. Полный перенос всех сценариев из
синхронной версии (app/bot/handlers.py) — отдельная задача (~10-15 часов).
Текущий скелет показывает архитектуру и обрабатывает:
  - команду «Начать» / стартовое сообщение
  - авторизацию по номеру договора
  - главное меню (заглушка)

Перенос остальных сценариев — по аналогии с состояниями vkbottle.
"""
from __future__ import annotations

import asyncio
import json
import sys
from typing import Optional

from loguru import logger

from vkbottle.bot import Bot, Message, rules
from vkbottle import Keyboard, Text, KeyboardButtonColor
from vkbottle import BaseStateGroup, CtxStorage

from app.config import settings
from app.db.init_db import init_db
from app.db.session import SessionLocal
from app.db import models


class AuthState(BaseStateGroup):
    WAIT_CONTRACT = "wait_contract"


class MenuState(BaseStateGroup):
    IDLE = "idle"


bot = Bot(token=settings.VK_GROUP_TOKEN)


# === Клавиатуры ===

def main_menu_kb() -> str:
    return (
        Keyboard(one_time=False)
        .add(Text("🛠 Техническая заявка", payload={"cmd": "category_technical"}),
             color=KeyboardButtonColor.PRIMARY)
        .row()
        .add(Text("🚚 Ввоз / Вывоз", payload={"cmd": "category_impex"}),
             color=KeyboardButtonColor.PRIMARY)
        .row()
        .add(Text("🔨 Ремонт", payload={"cmd": "category_repair"}),
             color=KeyboardButtonColor.PRIMARY)
        .row()
        .add(Text("🪪 Пропуск", payload={"cmd": "category_other_pass"}),
             color=KeyboardButtonColor.SECONDARY)
        .add(Text("💬 Админу", payload={"cmd": "admin_contact"}),
             color=KeyboardButtonColor.SECONDARY)
        .get_json()
    )


# === Хендлеры ===

@bot.on.message(text=("Начать", "начать", "/start", "start"))
async def start_handler(message: Message):
    db = SessionLocal()
    try:
        tenant = db.query(models.Tenant).filter_by(vk_user_id=message.from_id).first()
        if tenant is None:
            await bot.state_dispenser.set(message.from_id, AuthState.WAIT_CONTRACT)
            await message.answer(
                "Здравствуйте! Введите номер договора аренды.\n\nПример: A-001/2025"
            )
        else:
            await bot.state_dispenser.set(message.from_id, MenuState.IDLE)
            await message.answer("Главное меню", keyboard=main_menu_kb())
    finally:
        db.close()


@bot.on.message(state=AuthState.WAIT_CONTRACT)
async def auth_contract_handler(message: Message):
    number = (message.text or "").strip()
    db = SessionLocal()
    try:
        contract = (
            db.query(models.RentalContract)
            .filter(models.RentalContract.number == number,
                    models.RentalContract.is_active.is_(True))
            .first()
        )
        if not contract:
            await message.answer(
                "Договор с таким номером не найден или не активен.\n"
                "Проверьте и попробуйте ещё раз."
            )
            return
        tenant = models.Tenant(vk_user_id=message.from_id, contract_id=contract.id)
        db.add(tenant)
        db.commit()
        logger.info(f"AUTH OK: vk_user_id={message.from_id}, contract={contract.number}")
        await bot.state_dispenser.set(message.from_id, MenuState.IDLE)
        await message.answer(
            f"✅ Договор найден.\n"
            f"Арендатор: {contract.tenant_name}\n"
            f"Торговая точка: {contract.outlet or '—'}\n\n"
            f"Чем могу помочь?",
            keyboard=main_menu_kb(),
        )
    finally:
        db.close()


@bot.on.message(payload={"cmd": "category_technical"})
async def category_technical_handler(message: Message):
    # TODO: перенести из синхронной версии WORK_WAIT_TYPE сценарий
    await message.answer(
        "Сценарий технической заявки. (Перенос из app/bot/handlers.py — TODO)"
    )


@bot.on.message(payload={"cmd": "category_impex"})
async def category_impex_handler(message: Message):
    # TODO: перенести IMPEX_* сценарий
    await message.answer(
        "Сценарий ввоз/вывоз. (Перенос из app/bot/handlers.py — TODO)"
    )


@bot.on.message()
async def fallback_handler(message: Message):
    """Все непокрытые сообщения → подсказка."""
    await message.answer("Напишите «Начать» или нажмите кнопку меню.")


async def main():
    init_db()
    logger.remove()
    logger.add(sys.stdout, level="INFO",
               format="<green>{time:HH:mm:ss}</green> <level>{level}</level> | {message}")
    logger.info(f"Async bot started. group_id={settings.VK_GROUP_ID}")
    await bot.run_polling()


if __name__ == "__main__":
    asyncio.run(main())
