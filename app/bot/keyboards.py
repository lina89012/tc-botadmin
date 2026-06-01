"""
Klaviatury VK. Keyboard - JSON-stroka opredelyonnogo formata.
"""
import json
from typing import List, Tuple


PRIMARY = "primary"
SECONDARY = "secondary"
POSITIVE = "positive"
NEGATIVE = "negative"


def _btn(label: str, payload_cmd: str, color: str = SECONDARY, **payload_extra) -> dict:
    payload = {"cmd": payload_cmd, **payload_extra}
    return {
        "action": {
            "type": "text",
            "label": label,
            "payload": json.dumps(payload, ensure_ascii=False),
        },
        "color": color,
    }


def _kb(rows: List[List[Tuple]], one_time: bool = False, inline: bool = False) -> str:
    keyboard = {
        "one_time": one_time,
        "inline": inline,
        "buttons": [[_btn(*b) for b in row] for row in rows],
    }
    return json.dumps(keyboard, ensure_ascii=False)


# === Glavnoe menyu ===
def main_menu_kb() -> str:
    return _kb([
        [("Техническая заявка", "category_technical", PRIMARY)],
        [("Ввоз / Вывоз", "category_impex", PRIMARY)],
        [("Наряд-допуск", "category_permit", PRIMARY)],
        [("Пропуск", "category_other_pass", SECONDARY),
         ("Сообщение администратору", "admin_contact", SECONDARY)],
        [("Мой договор", "my_contract", SECONDARY),
         ("Мои заявки", "my_requests", SECONDARY)],
    ])


def cancel_kb() -> str:
    return _kb([[("Отмена", "cancel", NEGATIVE)]])


def back_to_menu_kb() -> str:
    return _kb([[("<- В главное меню", "to_menu", SECONDARY)]])


# === Vybor prioriteta ===
def priority_kb() -> str:
    return _kb([
        [("Критический (авария)", "priority_critical", NEGATIVE)],
        [("Высокий", "priority_high", PRIMARY)],
        [("Средний", "priority_medium", SECONDARY)],
        [("Низкий", "priority_low", POSITIVE)],
        [("Отмена", "cancel", NEGATIVE)],
    ], one_time=True)


# === Vvoz/Vyvoz: napravlenie ===
def direction_kb() -> str:
    return _kb([
        [("Ввоз", "impex_dir_inbound", POSITIVE),
         ("Вывоз", "impex_dir_outbound", POSITIVE)],
        [("Ввоз-Вывоз", "impex_dir_both", PRIMARY)],
        [("Отмена", "cancel", NEGATIVE)],
    ], one_time=True)


# === Vvoz/Vyvoz: vybor prokhoda ===
def gate_kb() -> str:
    return _kb([
        [("Лестница 1", "gate_stairs1", SECONDARY),
         ("Лестница 2", "gate_stairs2", SECONDARY),
         ("Лестница 3", "gate_stairs3", SECONDARY)],
        [("Лестница 4", "gate_stairs4", SECONDARY),
         ("Лестница 5", "gate_stairs5", SECONDARY)],
        [("Грузовой лифт 1", "gate_freight_elevator1", SECONDARY),
         ("Грузовой лифт 2", "gate_freight_elevator2", SECONDARY)],
        [("Грузовой лифт 3", "gate_freight_elevator3", SECONDARY),
         ("Грузовой лифт 4", "gate_freight_elevator4", SECONDARY)],
        [("Отмена", "cancel", NEGATIVE)],
    ], one_time=True)


# === Tekhnicheskie raboty ===
def work_type_kb() -> str:
    return _kb([
        [("Кондиционер / вентиляция", "work_type_ac", PRIMARY)],
        [("Электрика", "work_type_electric", PRIMARY)],
        [("Сантехника", "work_type_plumbing", PRIMARY)],
        [("Кровля / трубопроводы", "work_type_roof", SECONDARY)],
        [("Лифт / эскалатор", "work_type_elevator", SECONDARY)],
        [("Пожарное оборудование", "work_type_fire_safety", NEGATIVE)],
        [("Другое", "work_type_other", SECONDARY)],
        [("Отмена", "cancel", NEGATIVE)],
    ], one_time=True)


# === Naryad-dopusk: soglasovanie s marketingom ===
def marketing_confirm_kb() -> str:
    return _kb([
        [("Да, согласовано", "marketing_yes", POSITIVE)],
        [("Нет, не согласовано", "marketing_no", NEGATIVE)],
        [("Отмена", "cancel", NEGATIVE)],
    ], one_time=True)


# === Naryad-dopusk: predlozhenie oformit' vvoz ===
def permit_impex_offer_kb() -> str:
    return _kb([
        [("Да, оформить заявку на ввоз", "permit_offer_yes", POSITIVE)],
        [("Нет, не нужно", "permit_offer_no", SECONDARY)],
    ], one_time=True)


# === Da/Net (universal'naya) ===
def yes_no_kb(yes_cmd: str, no_cmd: str) -> str:
    return _kb([
        [("Да", yes_cmd, POSITIVE), ("Нет / Пропустить", no_cmd, SECONDARY)],
        [("Отмена", "cancel", NEGATIVE)],
    ], one_time=True)


# === Podtverzhdenie propuska ===
def pass_confirm_kb() -> str:
    return _kb([
        [("Подтвердить", "pass_confirm", POSITIVE)],
        [("Заполнить заново", "pass_restart", SECONDARY)],
        [("Отмена", "cancel", NEGATIVE)],
    ], one_time=True)


def my_contract_kb(has_multiple: bool = False) -> str:
    """Клавиатура экрана «Мой договор»."""
    rows = [
        [("Добавить договор", "add_contract", PRIMARY)],
        [("Сменить договор", "switch_contract", SECONDARY)],
        [("Выйти из договора", "logout_contract", NEGATIVE)],
        [("<- В меню", "to_menu", SECONDARY)],
    ]
    return _kb(rows, one_time=True)


def logout_confirm_kb() -> str:
    return _kb([
        [("Да, выйти", "logout_confirm", NEGATIVE)],
        [("Отмена", "cancel", SECONDARY)],
    ], one_time=True)


def admin_contact_kb() -> str:
    return _kb([
        [("Написать администратору", "admin_write", PRIMARY)],
        [("<- В меню", "to_menu", SECONDARY)],
    ], one_time=True)


# === Kategoriya «prochie» — podmenu ===
def other_submenu_kb() -> str:
    return _kb([
        [("Пропуск сотруднику", "pass_start", PRIMARY)],
        [("Сообщение администратору", "admin_contact", SECONDARY)],
        [("<- В меню", "to_menu", SECONDARY)],
    ], one_time=True)


# === Otsenka kachestva ===
def rating_stars_kb() -> str:
    return _kb([
        [("1", "rate_1", SECONDARY),
         ("2", "rate_2", SECONDARY),
         ("3", "rate_3", PRIMARY),
         ("4", "rate_4", POSITIVE),
         ("5", "rate_5", POSITIVE)],
        [("Пропустить оценку", "rate_skip", SECONDARY)],
    ], one_time=True)


def rating_comment_kb() -> str:
    return _kb([
        [("Без комментария", "rate_no_comment", SECONDARY)],
    ], one_time=True)


# === Srok deystviya propuska na vvoz/vyvoz ===
def duration_kb(max_days: int) -> str:
    """
    Быстрые кнопки выбора срока действия пропуска.
    max_days=7  — обычные арендаторы (regular/island/mini_anchor/food)
    max_days=30 — якорные арендаторы (anchor)
    """
    if max_days <= 7:
        rows = [
            [("1 день", "dur_1", SECONDARY),
             ("2 дня", "dur_2", SECONDARY),
             ("3 дня", "dur_3", SECONDARY)],
            [("5 дней", "dur_5", SECONDARY),
             ("7 дней (неделя)", "dur_7", PRIMARY)],
            [("Отмена", "cancel", NEGATIVE)],
        ]
    else:
        rows = [
            [("1 день", "dur_1", SECONDARY),
             ("3 дня", "dur_3", SECONDARY),
             ("7 дней", "dur_7", SECONDARY)],
            [("14 дней", "dur_14", SECONDARY),
             ("30 дней (месяц)", "dur_30", PRIMARY)],
            [("Отмена", "cancel", NEGATIVE)],
        ]
    return _kb(rows, one_time=True)
