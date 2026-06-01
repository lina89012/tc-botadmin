"""Инициализация схемы БД + наполнение демо-данными.
"""
from datetime import time

from loguru import logger
from passlib.context import CryptContext

from app.config import settings
from app.db.session import Base, engine, SessionLocal
from app.db import models


pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")


def hash_password(p):
    return pwd_context.hash(p)


def _seed_admin(db):
    """Создаёт учётную запись диспетчера, если её нет."""
    existing = db.query(models.Admin).filter_by(login=settings.DEFAULT_ADMIN_LOGIN).first()
    if existing:
        return
    db.add(models.Admin(
        login=settings.DEFAULT_ADMIN_LOGIN,
        password_hash=hash_password(settings.DEFAULT_ADMIN_PASSWORD),
        name=settings.DEFAULT_ADMIN_NAME,
        role="dispatcher",
        is_active=True,
    ))
    logger.info(f"Создан admin: {settings.DEFAULT_ADMIN_LOGIN} (role=dispatcher)")


def _seed_contracts(db):
    """Демо-договоры с разными категориями. Покрываем основные сценарии."""
    if db.query(models.RentalContract).count() > 0:
        return
    db.add_all([
        # обычный арендатор с тех. обслуживанием — может всё, но ввоз в окне 22-10
        models.RentalContract(
            number="A-001/2025",
            tenant_name="ИП Иванов И.И.",
            outlet="ТТ № 12, павильон 5",
            phone="+7 900 000-00-01",
            outlet_category=models.OutletCategory.regular,
            area_sqm=120,
            tech_service_included=True,
            can_load_anytime=False,
        ),
        # якорный арендатор — кинотеатр, ввоз без ограничений
        models.RentalContract(
            number="A-002/2025",
            tenant_name='ООО "СинемаПарк"',
            outlet="3 этаж, кинотеатр",
            phone="+7 900 000-00-02",
            outlet_category=models.OutletCategory.anchor,
            area_sqm=2500,
            tech_service_included=True,
            can_load_anytime=True,
        ),
        # фудкорт — общепит, тоже без ограничений по времени
        models.RentalContract(
            number="A-003/2025",
            tenant_name='ООО "Бургеры и Ко"',
            outlet="Фудкорт, точка 4",
            phone="+7 900 000-00-03",
            outlet_category=models.OutletCategory.food,
            area_sqm=85,
            tech_service_included=True,
            can_load_anytime=True,
        ),
        # островная точка — без тех. обслуживания (нельзя подавать тех/ремонт заявки)
        models.RentalContract(
            number="A-004/2025",
            tenant_name="ИП Петрова А.С.",
            outlet="1 этаж, остров № 3",
            phone="+7 900 000-00-04",
            outlet_category=models.OutletCategory.island,
            area_sqm=24,
            tech_service_included=False,
            can_load_anytime=False,
        ),
    ])
    logger.info("Добавлены демо-договоры: A-001…A-004 (regular/anchor/food/island)")


def _seed_worker_schedules(db):
    """Графики работы техников. Параметры по согласованию с УК."""
    if db.query(models.WorkerSchedule).count() > 0:
        return
    schedules = [
        # электрик — 2/2, 8:00-20:00, +3.5 ч за каждую активную заявку
        dict(worker_type=models.WorkerType.electric,
             shift_pattern="2/2",
             daily_start=time(8, 0), daily_end=time(20, 0),
             base_hours_critical=2, base_hours_high=4,
             base_hours_medium=8, base_hours_low=24,
             load_factor_hours=3.5),
        # сантехник — 5/2, 9:00-18:00
        dict(worker_type=models.WorkerType.plumbing,
             shift_pattern="5/2",
             daily_start=time(9, 0), daily_end=time(18, 0),
             base_hours_critical=2, base_hours_high=6,
             base_hours_medium=12, base_hours_low=48,
             load_factor_hours=3.0),
        # инженер ВКМ (вентиляция, кондиционирование) — 5/2, 9:00-18:00
        dict(worker_type=models.WorkerType.ventilation,
             shift_pattern="5/2",
             daily_start=time(9, 0), daily_end=time(18, 0),
             base_hours_critical=3, base_hours_high=8,
             base_hours_medium=24, base_hours_low=72,
             load_factor_hours=4.0),
        # лифтёр — 24/7, по вызову
        dict(worker_type=models.WorkerType.elevator,
             shift_pattern="24/7",
             daily_start=time(0, 0), daily_end=time(23, 59),
             base_hours_critical=1, base_hours_high=4,
             base_hours_medium=12, base_hours_low=48,
             load_factor_hours=2.0),
        # разнорабочий (для repair_construction) — 5/2, 9:00-18:00
        dict(worker_type=models.WorkerType.handyman,
             shift_pattern="5/2",
             daily_start=time(9, 0), daily_end=time(18, 0),
             base_hours_critical=4, base_hours_high=12,
             base_hours_medium=48, base_hours_low=168,
             load_factor_hours=6.0),
    ]
    for s in schedules:
        db.add(models.WorkerSchedule(**s))
    logger.info("Добавлены графики работы техников (5 типов)")


def _seed_tech_chats(db):
    """
    Если задан TECH_CHAT_PEER_ID в настройках и таблица пустая —
    создаём запись для каждого типа специалиста, указывающую на одну беседу.
    Это покрывает сценарий «одна общая беседа для всех техников».
    """
    if not settings.TECH_CHAT_PEER_ID:
        return
    if db.query(models.TechnicianChat).count() > 0:
        return
    for wt in models.WorkerType:
        db.add(models.TechnicianChat(
            worker_type=wt,
            vk_peer_id=settings.TECH_CHAT_PEER_ID,
            chat_name="Беседа техников",
            is_active=True,
        ))
    logger.info(
        f"Добавлены TechnicianChat записи для peer_id={settings.TECH_CHAT_PEER_ID} "
        f"(все типы специалистов)"
    )


def _seed_system_state(db):
    """Инициализируем singleton-запись режима системы."""
    if db.query(models.SystemState).count() > 0:
        return
    db.add(models.SystemState(
        id=1,
        mode=models.SystemMode.normal,
    ))
    logger.info("Инициализирован SystemState: режим normal")


def init_db():
    logger.info("Создаём таблицы (create_all)...")
    Base.metadata.create_all(bind=engine)

    db = SessionLocal()
    try:
        _seed_admin(db)
        _seed_contracts(db)
        _seed_worker_schedules(db)
        _seed_system_state(db)
        _seed_tech_chats(db)
        db.commit()
    finally:
        db.close()


if __name__ == "__main__":
    init_db()
    print("OK")
