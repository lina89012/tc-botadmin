"""
Валидаторы входных данных от пользователей бота.
"""
from datetime import datetime
from typing import Tuple, Optional


# ─── описание/текст заявки ────────────────────────────────────────────────────

def validate_description(
    text: str,
    min_words: int = 3,
    max_length: int = 1000,
) -> Tuple[bool, Optional[str]]:
    text = (text or "").strip()
    if not text:
        return False, "Описание не может быть пустым."
    words = text.split()
    if len(words) < min_words:
        return False, (
            f"Описание слишком короткое — нужно минимум {min_words} слова.\n"
            "Опишите проблему подробнее."
        )
    if len(text) > max_length:
        return False, f"Описание слишком длинное (максимум {max_length} символов)."
    return True, None


# ─── телефон ──────────────────────────────────────────────────────────────────

def validate_phone(text: str) -> Tuple[bool, Optional[str]]:
    text = (text or "").strip()
    digits = "".join(c for c in text if c.isdigit())
    if len(digits) < 10 or len(digits) > 15:
        return False, (
            "Введите корректный номер телефона.\n"
            "Пример: +7 900 123-45-67"
        )
    return True, None


# ─── дата (не в прошлом) ─────────────────────────────────────────────────────

def validate_future_date(dt: datetime) -> Tuple[bool, Optional[str]]:
    today_start = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
    if dt < today_start:
        return False, "Дата не может быть в прошлом. Введите актуальную дату."
    return True, None


# ─── ввоз/вывоз: окно времени ────────────────────────────────────────────────

def validate_loading_time(
    dt: datetime,
    can_load_anytime: bool = False,
) -> Tuple[bool, Optional[str]]:
    """
    Проверяет, разрешено ли время ввоза/вывоза.

    Обычные арендаторы (can_load_anytime=False) могут ввозить только
    вне часов работы ТЦ: с 22:00 до 10:00.
    Якорные и фудкорт (can_load_anytime=True) — без ограничений.
    """
    if can_load_anytime:
        return True, None
    hour = dt.hour
    # Запрещено если 10:00 <= время < 22:00 (рабочие часы ТЦ)
    if 10 <= hour < 22:
        return False, (
            "Ввоз/вывоз для вашей торговой точки запрещён во время работы ТЦ "
            "(с 10:00 до 22:00).\n\n"
            "Разрешённое окно: с 22:00 до 10:00.\n\n"
            "Если необходимо провести ввоз/вывоз в рабочее время — "
            "обратитесь к администратору для согласования исключения."
        )
    return True, None


# ─── текст грузовых позиций ───────────────────────────────────────────────────

_VAGUE_CARGO_WORDS = {
    "коробки", "паллеты", "паллет", "товар", "вещи", "грузы",
    "груз", "stuff", "goods", "boxes",
}


def validate_cargo(text: str) -> Tuple[bool, Optional[str]]:
    """
    Проверяет, что описание груза достаточно конкретно.
    Запрещает расплывчатые слова-пустышки как единственное описание.
    """
    text = (text or "").strip()
    if not text:
        return False, "Опишите, что именно ввозится/вывозится."
    words = {w.lower().strip(".,!?;:") for w in text.split()}
    if len(text) < 10 and words.issubset(_VAGUE_CARGO_WORDS):
        return False, (
            "Уточните груз — укажите конкретно что и в каком количестве.\n"
            "Например: «3 поддона с фруктами» или «холодильник Bosch (1 шт)»."
        )
    if len(text) > 500:
        return False, "Описание слишком длинное (максимум 500 символов)."
    return True, None


# ─── гос. номер автомобиля ────────────────────────────────────────────────────

def validate_car_info(text: str) -> Tuple[bool, Optional[str]]:
    """Минимальная проверка записи об автомобиле — хоть что-то введено."""
    text = (text or "").strip()
    if len(text) < 5:
        return False, (
            "Укажите информацию об автомобиле: марка и гос. номер.\n"
            "Пример: Газель А123БВ77"
        )
    return True, None


# ─── ФИО ─────────────────────────────────────────────────────────────────────

def validate_full_name(text: str) -> Tuple[bool, Optional[str]]:
    """Проверяет, что введено ФИО — минимум два слова."""
    text = (text or "").strip()
    if not text:
        return False, "ФИО не может быть пустым."
    words = text.split()
    if len(words) < 2:
        return False, (
            "Введите полное ФИО — минимум имя и фамилию.\n"
            "Пример: Петров Пётр Петрович"
        )
    if len(text) > 150:
        return False, "Слишком длинное значение (максимум 150 символов)."
    return True, None


# ─── Время загрузки (устаревший псевдоним) ───────────────────────────────────

def validate_loading_time_legacy(
    hour: int,
    can_load_anytime: bool = False,
) -> Tuple[bool, Optional[str]]:
    """Псевдоним для совместимости — принимает только час."""
    from datetime import datetime as _dt
    dt = _dt.now().replace(hour=hour, minute=0)
    return validate_loading_time(dt, can_load_anytime)


# Псевдоним для обратной совместимости с handlers.py
validate_car = validate_car_info

# ─── Время в формате ЧЧ:ММ ───────────────────────────────────────────────────

def validate_time_str(text: str) -> Tuple[bool, Optional[str]]:
    """Проверяет, что строка содержит корректное время в формате ЧЧ:ММ."""
    from datetime import datetime as _dt
    text = (text or "").strip()
    try:
        _dt.strptime(text, "%H:%M")
        return True, None
    except ValueError:
        return False, "Некорректное время. Используйте формат ЧЧ:ММ, например 22:30."
