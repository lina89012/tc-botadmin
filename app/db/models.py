"""
Модели базы данных (SQLAlchemy ORM).

Порядок объявления:
  1. Перечисления (Enum) — RequestStatus, Priority, …
  2. Таблицы — Admin, RentalContract, Tenant, …
  3. Справочники и служебные — WorkerSchedule, SystemState, …
"""

import enum
from datetime import datetime

from sqlalchemy import (
    Column, Integer, BigInteger, String, Text, DateTime, Time, Boolean, Float,
    ForeignKey, Enum as SAEnum, JSON,
)
from sqlalchemy.orm import relationship

from app.db.session import Base


class RequestStatus(str, enum.Enum):
    # жизненный цикл заявки:
    #   new → auto_accepted (если ML обработал) → accepted (диспетчер подтвердил)
    #   → tech_accepted (техник взял в работу) → tech_done (техник завершил)
    #   → done (диспетчер подтвердил) → closed (после оценки)
    # awaiting_approval — ветка согласования с руководителем
    # rejected — терминальный, отказ
    new = "new"
    auto_accepted = "auto_accepted"          # бот принял через ML, ждёт диспетчера
    accepted = "accepted"                    # диспетчер подтвердил
    in_progress = "in_progress"              # передано специалисту
    tech_accepted = "tech_accepted"          # техник принял командой /accept
    tech_done = "tech_done"                  # техник завершил командой /done
    awaiting_approval = "awaiting_approval"  # ждёт согласования руководителя
    done = "done"                            # закрыто диспетчером
    closed = "closed"                        # после финальной оценки арендатора
    rejected = "rejected"                    # терминальный отказ


class Priority(str, enum.Enum):
    critical = "critical"   # аварии
    high = "high"
    medium = "medium"
    low = "low"


class RequestCategory(str, enum.Enum):
    # категории, по которым арендатор подаёт заявку через бот
    technical = "technical"                       # тех. неисправности (ML классифицирует)
    repair_construction = "repair_construction"   # ремонтно-монтажные (handyman, без ML)
    import_export = "import_export"               # ввоз/вывоз
    pass_request = "pass_request"                 # пропуска
    direct_message = "direct_message"             # произвольное сообщение


class MoveDirection(str, enum.Enum):
    inbound = "inbound"
    outbound = "outbound"
    both = "both"                    # ввоз и вывоз одновременно (один бланк)


class Gate(str, enum.Enum):
    # допустимые проходы для ввоза/вывоза. Центральный вход исключён принципиально.
    dock1 = "dock1"                          # дебаркадер 1
    dock2 = "dock2"                          # дебаркадер 2
    service_stairs = "service_stairs"        # устаревший, оставлен для совместимости с БД
    stairs1 = "stairs1"                      # лестница 1
    stairs2 = "stairs2"                      # лестница 2
    stairs3 = "stairs3"                      # лестница 3
    stairs4 = "stairs4"                      # лестница 4
    stairs5 = "stairs5"                      # лестница 5
    freight_elevator1 = "freight_elevator1"  # грузовой лифт 1
    freight_elevator2 = "freight_elevator2"  # грузовой лифт 2
    freight_elevator3 = "freight_elevator3"  # грузовой лифт 3
    freight_elevator4 = "freight_elevator4"  # грузовой лифт 4


class WorkerType(str, enum.Enum):
    # типы техников/исполнителей, к которым может уйти заявка
    electric = "electric"          # электрик
    plumbing = "plumbing"          # сантехник
    ventilation = "ventilation"    # инженер ВКМ (кондиционирование, вентиляция)
    elevator = "elevator"          # лифтёр
    handyman = "handyman"          # разнорабочий (для repair_construction)


class OutletCategory(str, enum.Enum):
    # категория торговой точки по площади и типу.
    # Влияет на правила ввоза/вывоза и доступные функции:
    #   anchor / food — могут ввозить в любое время (can_load_anytime автоматически True)
    #   остальные — только в окне 22:00 → 10:00
    anchor = "anchor"             # ≥1000 м² (гипермаркеты, кинотеатры, фитнес)
    mini_anchor = "mini_anchor"   # 300-1000 м² (монобренды федеральных сетей)
    regular = "regular"           # 50-300 м² (рядовые арендаторы)
    island = "island"             # <50 м² (островные торговые точки)
    food = "food"                 # общепит (фудкорт, кафе, рестораны)


class SystemMode(str, enum.Enum):
    # глобальный режим работы системы
    normal = "normal"   # обычный приём заявок
    paused = "paused"   # приостановлен (авария, плановые работы)



# ============================= ТАБЛИЦЫ =============================

class Admin(Base):
    """Учётная запись сотрудника управляющей компании.

    По бизнес-логике в системе фактически нужна одна роль — диспетчер.
    Поле role оставлено строкой для возможности расширения в будущем
    (например, super_dispatcher для тех, кто может включать режим паузы).
    """
    __tablename__ = "admins"
    id = Column(Integer, primary_key=True)
    login = Column(String(64), unique=True, nullable=False, index=True)
    password_hash = Column(String(255), nullable=False)
    name = Column(String(128), nullable=False)
    is_active = Column(Boolean, default=True, nullable=False)
    role = Column(String(32), default="dispatcher", nullable=False)
    # dispatcher (default) / supervisor (для управления настройками)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)


class RentalContract(Base):
    """Договор аренды между УК и арендатором торговой точки."""
    __tablename__ = "rental_contracts"
    id = Column(Integer, primary_key=True)
    number = Column(String(64), unique=True, nullable=False, index=True)
    tenant_name = Column(String(255), nullable=False)
    outlet = Column(String(255), nullable=True)
    phone = Column(String(32), nullable=True)

    # === НОВЫЕ ПОЛЯ под бизнес-логику ===
    # категория торговой точки. От неё зависят правила ввоза-вывоза
    # и автоматически устанавливается can_load_anytime.
    outlet_category = Column(SAEnum(OutletCategory),
                              default=OutletCategory.regular, nullable=False)
    # площадь в м² (опционально, для верификации категории)
    area_sqm = Column(Integer, nullable=True)
    # включено ли тех.обслуживание по договору. Без этого арендатор
    # не может подавать заявки категорий technical / repair_construction.
    tech_service_included = Column(Boolean, default=False, nullable=False)
    # может ли арендатор провозить товары без ограничения по времени.
    # Авто-True для категорий anchor и food. Для остальных — False.
    can_load_anytime = Column(Boolean, default=False, nullable=False)

    is_active = Column(Boolean, default=True, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)

    tenants = relationship("Tenant", foreign_keys="Tenant.contract_id", back_populates="contract")


class Tenant(Base):
    """Пользователь чат-бота, привязанный к одному или нескольким договорам аренды.

    contract_id — первичный договор (использован при первичной авторизации).
    active_contract_id — активный договор для текущей сессии бота;
      по умолчанию равен contract_id. Арендатор меняет его командой /switch.
    Все заявки создаются от имени активного договора.
    """
    __tablename__ = "tenants"
    id = Column(Integer, primary_key=True)
    vk_user_id = Column(BigInteger, unique=True, nullable=False, index=True)
    contract_id = Column(Integer, ForeignKey("rental_contracts.id"), nullable=False)
    # Активный договор — может отличаться от contract_id если у арендатора несколько ТТ
    active_contract_id = Column(Integer, ForeignKey("rental_contracts.id"), nullable=True)
    display_name = Column(String(255), nullable=True)
    push_allowed = Column(Boolean, default=False, nullable=False)
    authorized_at = Column(DateTime, default=datetime.utcnow, nullable=False)

    contract = relationship("RentalContract", foreign_keys=[contract_id],
                            back_populates="tenants")
    active_contract = relationship("RentalContract", foreign_keys=[active_contract_id])
    tenant_contracts = relationship("TenantContract", back_populates="tenant")


class TenantContract(Base):
    """Связь M:N арендатора с дополнительными договорами аренды.

    Позволяет одному пользователю (VK ID) управлять несколькими
    торговыми точками из одного аккаунта. Запись создаётся при привязке
    дополнительного договора через команду /add_contract.
    """
    __tablename__ = "tenant_contracts"
    id = Column(Integer, primary_key=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id"), nullable=False, index=True)
    contract_id = Column(Integer, ForeignKey("rental_contracts.id"), nullable=False)
    added_at = Column(DateTime, default=datetime.utcnow, nullable=False)

    tenant = relationship("Tenant", back_populates="tenant_contracts")
    contract = relationship("RentalContract")


class BotState(Base):
    """Текущее состояние диалога каждого пользователя в формате FSM."""
    __tablename__ = "bot_states"
    vk_user_id = Column(BigInteger, primary_key=True)
    state = Column(String(64), nullable=False, default="start")
    data = Column(JSON, nullable=False, default=dict)
    updated_at = Column(DateTime, default=datetime.utcnow,
                        onupdate=datetime.utcnow, nullable=False)


# Заявки

class ImportExportRequest(Base):
    """Заявка на ввоз/вывоз товаров через территорию ТЦ."""
    __tablename__ = "import_export_requests"
    id = Column(Integer, primary_key=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id"), nullable=False)
    category = Column(SAEnum(RequestCategory),
                       default=RequestCategory.import_export, nullable=False)
    priority = Column(SAEnum(Priority), default=Priority.medium, nullable=False)
    status = Column(SAEnum(RequestStatus), default=RequestStatus.new, nullable=False)

    direction = Column(SAEnum(MoveDirection), nullable=False)
    car_info = Column(String(255), nullable=False)
    planned_date = Column(DateTime, nullable=False)
    responsible_name = Column(String(255), nullable=False)
    responsible_phone = Column(String(32), nullable=False)
    cargo = Column(Text, nullable=False)
    comment = Column(Text, nullable=True)
    photo_ids = Column(JSON, nullable=True)

    # === НОВОЕ: проход, через который везут товар ===
    # центральный вход недопустим — соответствующий enum его не содержит.
    gate = Column(SAEnum(Gate), nullable=False)

    # Срок действия пропуска (количество дней начиная с planned_date)
    # regular/island/mini_anchor/food: 1–7 дней; anchor: 1–30 дней
    valid_days = Column(Integer, default=1, nullable=False)
    # Конец временного окна въезда (для записи ЧЧ:ММ–ЧЧ:ММ)
    planned_date_end = Column(DateTime, nullable=True)

    sla_deadline = Column(DateTime, nullable=True)
    escalated_at = Column(DateTime, nullable=True)
    rating = Column(Integer, nullable=True)
    rating_comment = Column(Text, nullable=True)
    closed_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)


class WorkRequest(Base):
    """Заявка на технические или ремонтно-монтажные работы.

    Поле category различает:
      - technical: тех. неисправность, ML классифицирует тип техника
      - repair_construction: простой ремонт (полку, кран), идёт к handyman

    Для technical заявок:
      - predicted_work_type ставит ML при поступлении заявки
      - confirmed_work_type ставит диспетчер при подтверждении
        (может отличаться, если ML ошибся)
    """
    __tablename__ = "work_requests"
    id = Column(Integer, primary_key=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id"), nullable=False)
    category = Column(SAEnum(RequestCategory),
                       default=RequestCategory.technical, nullable=False)
    priority = Column(SAEnum(Priority), default=Priority.medium, nullable=False)
    status = Column(SAEnum(RequestStatus), default=RequestStatus.new, nullable=False)

    description = Column(Text, nullable=False)
    preferred_date = Column(DateTime, nullable=True)
    assigned_to = Column(Integer, ForeignKey("admins.id"), nullable=True)
    photo_ids = Column(JSON, nullable=True)

    # ML-классификация
    predicted_work_type = Column(SAEnum(WorkerType), nullable=True)
    predicted_confidence = Column(Float, nullable=True)    # 0..1
    confirmed_work_type = Column(SAEnum(WorkerType), nullable=True)

    # Групповой чат техников (маршрутизация по ВКР)
    tech_chat_id = Column(Integer, ForeignKey("technician_chats.id"), nullable=True)
    accepted_by_worker_id = Column(BigInteger, nullable=True)   # VK user_id техника
    accepted_at = Column(DateTime, nullable=True)
    completed_at = Column(DateTime, nullable=True)
    tech_chat_msg_id = Column(BigInteger, nullable=True)        # message_id в беседе техников (для редактирования)
    # Временной промежуток для наряд-допуска: «с ЧЧ:ММ до ЧЧ:ММ»
    work_time_from = Column(String(5), nullable=True)   # HH:MM
    work_time_to   = Column(String(5), nullable=True)   # HH:MM

    sla_deadline = Column(DateTime, nullable=True)
    escalated_at = Column(DateTime, nullable=True)
    rating = Column(Integer, nullable=True)
    rating_comment = Column(Text, nullable=True)
    closed_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)


class PassRequest(Base):
    """Заявление на постоянный пропуск сотрудника.
    Пропуск нужен для прохода через служебный вход до открытия
    основных входных групп ТЦ. Согласование идёт через администратора,
    который отдельно (вне системы) контактирует с безопасником.
    """

    __tablename__ = "pass_requests"
    id = Column(Integer, primary_key=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id"), nullable=False)
    category = Column(SAEnum(RequestCategory),
                       default=RequestCategory.pass_request, nullable=False)
    priority = Column(SAEnum(Priority), default=Priority.low, nullable=False)
    status = Column(SAEnum(RequestStatus), default=RequestStatus.new, nullable=False)

    applicant_name = Column(String(255), nullable=False)
    outlet = Column(String(255), nullable=True)
    employee_full_name = Column(String(255), nullable=False)
    employee_phone = Column(String(32), nullable=False)
    rendered_text = Column(Text, nullable=True)

    sla_deadline = Column(DateTime, nullable=True)
    escalated_at = Column(DateTime, nullable=True)
    rating = Column(Integer, nullable=True)
    rating_comment = Column(Text, nullable=True)
    closed_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)


class AdminMessage(Base):
    """Произвольное обращение арендатора администрации (прямая связь)."""
    __tablename__ = "admin_messages"
    id = Column(Integer, primary_key=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id"), nullable=False)
    text = Column(Text, nullable=False)
    is_handled = Column(Boolean, default=False, nullable=False)
    handled_by = Column(Integer, ForeignKey("admins.id"), nullable=True)
    handled_at = Column(DateTime, nullable=True)
    photo_ids = Column(JSON, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)


# ============================= СПРАВОЧНИКИ И СЛУЖЕБНЫЕ =============================

class WorkerSchedule(Base):
    """График работы каждого типа техника + параметры расчёта SLA.

    Используется при расчёте динамического дедлайна SLA: учитывается
    текущее время суток, рабочее окно техника и количество активных
    заявок этого типа.

    Один ряд на каждое значение WorkerType.
    """
    __tablename__ = "worker_schedules"
    id = Column(Integer, primary_key=True)
    worker_type = Column(SAEnum(WorkerType), unique=True, nullable=False)
    shift_pattern = Column(String(16), default="2/2", nullable=False)   # «2/2», «5/2», «24/7»
    daily_start = Column(Time, nullable=False)    # начало смены, например 08:00
    daily_end = Column(Time, nullable=False)      # конец смены, например 20:00

    # базовые часы SLA по приоритетам — стартовая точка для расчёта
    base_hours_critical = Column(Integer, default=2, nullable=False)
    base_hours_high = Column(Integer, default=4, nullable=False)
    base_hours_medium = Column(Integer, default=8, nullable=False)
    base_hours_low = Column(Integer, default=24, nullable=False)

    # часов добавлять за каждую активную заявку у этого типа техника
    # пользователь указал +3.5 ч → значит 3.5
    load_factor_hours = Column(Float, default=3.5, nullable=False)

    is_active = Column(Boolean, default=True, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow,
                        onupdate=datetime.utcnow, nullable=False)


class SystemState(Base):
    """Глобальный режим работы системы (singleton — одна запись с id=1).

    При mode = paused бот не запускает FSM-ветки приёма заявок, а
    отвечает арендатору сообщением с указанием причины. Управляется
    через АРМ или специальную команду в чате с ботом от админа.
    """
    __tablename__ = "system_state"
    id = Column(Integer, primary_key=True, default=1)
    mode = Column(SAEnum(SystemMode), default=SystemMode.normal, nullable=False)
    pause_reason = Column(Text, nullable=True)
    paused_by = Column(Integer, ForeignKey("admins.id"), nullable=True)
    paused_at = Column(DateTime, nullable=True)
    resume_after = Column(DateTime, nullable=True)
    updated_at = Column(DateTime, default=datetime.utcnow,
                        onupdate=datetime.utcnow, nullable=False)


class TechnicianChat(Base):
    """
    Справочник групповых чатов техников ВКонтакте.
    По одной записи на каждый WorkerType.
    vk_peer_id — идентификатор беседы (2 000 000 000 + chat_id для групповых чатов VK).
    """
    __tablename__ = "technician_chats"
    id = Column(Integer, primary_key=True)
    worker_type = Column(SAEnum(WorkerType), unique=True, nullable=False)
    vk_peer_id = Column(BigInteger, nullable=False)
    chat_name = Column(String(255), nullable=True)
    is_active = Column(Boolean, default=True, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow,
                        onupdate=datetime.utcnow, nullable=False)


class ImportExportSchedule(Base):
    """
    Регулярный график ввоза/вывоза товаров.
    Арендатор задаёт расписание через бота; сервис schedule_reminder
    присылает напоминания и по подтверждению создаёт заявку автоматически.
    """
    __tablename__ = "import_export_schedules"
    id = Column(Integer, primary_key=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id"), nullable=False)
    contract_id = Column(Integer, ForeignKey("rental_contracts.id"), nullable=False)
    direction = Column(SAEnum(MoveDirection), nullable=False)
    gate = Column(SAEnum(Gate), nullable=False)
    # cron-выражение или строка вида "mon 06:00"
    schedule_cron = Column(String(64), nullable=False)
    default_cargo = Column(Text, nullable=True)
    default_responsible_name = Column(String(255), nullable=True)
    default_responsible_phone = Column(String(32), nullable=True)
    next_fire_at = Column(DateTime, nullable=True)
    is_active = Column(Boolean, default=True, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow,
                        onupdate=datetime.utcnow, nullable=False)


class MlPrediction(Base):
    """
    Журнал предсказаний ML-классификатора для мониторинга качества.
    Каждое предсказание сохраняется вместе с итоговым решением администратора,
    что позволяет контролировать долю корректировок и инициировать переобучение.
    """
    __tablename__ = "ml_predictions"
    id = Column(Integer, primary_key=True)
    request_id = Column(Integer, nullable=False)
    request_type = Column(String(32), nullable=False)   # work / impex / pass
    input_text = Column(Text, nullable=False)
    predicted_label = Column(String(32), nullable=True)
    confidence = Column(Float, nullable=True)
    admin_correction = Column(String(32), nullable=True)  # NULL если не поправил
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)


class AuditLog(Base):
    """Журнал ключевых событий жизненного цикла заявки."""
    __tablename__ = "audit_log"
    id = Column(Integer, primary_key=True)
    request_type = Column(String(32), nullable=False)   # impex / work / pass / message
    request_id = Column(Integer, nullable=False)
    actor_id = Column(Integer, ForeignKey("admins.id"), nullable=True)
    actor_kind = Column(String(16), nullable=False)     # admin / system / tenant / ml
    action = Column(String(64), nullable=False)
    payload = Column(JSON, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)


class ReportSnapshot(Base):
    """Кэшируемая аналитика за период."""
    __tablename__ = "report_snapshots"
    id = Column(Integer, primary_key=True)
    period_type = Column(String(16), nullable=False)   # day / week / month
    period_start = Column(DateTime, nullable=False)
    data_json = Column(JSON, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
