"""Osnovnoy dispatcher soobshcheniy ot pol'zovateley VK.

Pod novuyu biznes-logiku:
- Pered kazhdym dialogom proveryaetsya SystemState (rezhim pauzy).
- Kategorii technical / repair_construction trebuyut tech_service_included=True.
- Dlya vvoza/vyvoza: proverka vremeni (22-10), vybor prokhoda.
- Tekh. zayavka: tip opredelyaet ML, pol'zovatel' ne vybiraet.
- Komandy /pause /resume /status dlya adminov.
"""
import json
from datetime import datetime

from loguru import logger
from sqlalchemy.orm import Session

from app.config import settings
from app.db import models
from app.db.session import SessionLocal
from app.bot import fsm, texts, keyboards, validators
from app.bot import states as S
from app.bot.notifications import AdminNotifier, render_pass_application
from app.services.sla import compute_dynamic_deadline, format_deadline
from app.services.photo_upload import parse_photo_attachments
from app.services import system_state, ml_router
from app.services.rate_limit import check_rate_limit


# === Vspomogatel'nye funktsii ================================================

def _payload_cmd(raw):
    """payload prikhodit JSON-strokoy, zabiraem pole cmd."""
    if not raw:
        return None
    try:
        return json.loads(raw).get('cmd')
    except Exception:
        return None


def _parse_dt(s):
    """Parsiruet datu v formatakh 'DD.MM.YYYY HH:MM' ili 'DD.MM.YYYY'."""
    s = (s or '').strip()
    for fmt in ('%d.%m.%Y %H:%M', '%d.%m.%Y'):
        try:
            return datetime.strptime(s, fmt)
        except ValueError:
            pass
    return None


def _parse_dt_with_time(s):
    """Parsiruet tol'ko format 'DD.MM.YYYY HH:MM' — vremya obyazatel'no."""
    s = (s or '').strip()
    try:
        return datetime.strptime(s, '%d.%m.%Y %H:%M')
    except ValueError:
        return None


def _parse_dt_range(s):
    """
    Парсит формат 'ДД.ММ.ГГГГ ЧЧ:ММ-ЧЧ:ММ', например '20.05.2026 22:30-23:00'.
    Возвращает (datetime_start, datetime_end) или (None, None) при ошибке.
    Если время_конца < времени_начала — конец относится к следующему дню (ночной въезд).
    """
    import re
    from datetime import timedelta
    s = (s or '').strip()
    m = re.match(r'^(\d{2}\.\d{2}\.\d{4})\s+(\d{2}:\d{2})-(\d{2}:\d{2})$', s)
    if not m:
        return None, None
    date_str, t_from, t_to = m.groups()
    try:
        dt_start = datetime.strptime(f"{date_str} {t_from}", '%d.%m.%Y %H:%M')
        dt_end   = datetime.strptime(f"{date_str} {t_to}",   '%d.%m.%Y %H:%M')
        if dt_end <= dt_start:          # ночной переход (22:30 → 01:00)
            dt_end += timedelta(days=1)
        return dt_start, dt_end
    except ValueError:
        return None, None


def _parse_time_range(s):
    """
    Парсит формат 'ЧЧ:ММ-ЧЧ:ММ' (без даты), например '09:00-18:00'.
    Возвращает ('HH:MM', 'HH:MM') или (None, None) при ошибке.
    """
    import re
    s = (s or '').strip()
    m = re.match(r'^(\d{2}:\d{2})-(\d{2}:\d{2})$', s)
    if not m:
        return None, None
    t_from, t_to = m.groups()
    # Проверяем корректность значений
    try:
        datetime.strptime(t_from, '%H:%M')
        datetime.strptime(t_to,   '%H:%M')
        return t_from, t_to
    except ValueError:
        return None, None


def _tenant(db, vk_id):
    return db.query(models.Tenant).filter_by(vk_user_id=vk_id).first()


def _active_contract(tenant: models.Tenant) -> models.RentalContract:
    """Vozvrashchaet aktivnyy dogovor arendatora (active_contract_id ili contract_id)."""
    return tenant.active_contract if tenant.active_contract_id else tenant.contract


_PRIORITY_MAP = {
    'priority_critical': models.Priority.critical,
    'priority_high':     models.Priority.high,
    'priority_medium':   models.Priority.medium,
    'priority_low':      models.Priority.low,
}

_GATE_MAP = {
    'gate_service_stairs':      models.Gate.service_stairs,
    'gate_stairs1':             models.Gate.stairs1,
    'gate_stairs2':             models.Gate.stairs2,
    'gate_stairs3':             models.Gate.stairs3,
    'gate_stairs4':             models.Gate.stairs4,
    'gate_stairs5':             models.Gate.stairs5,
    'gate_freight_elevator1':   models.Gate.freight_elevator1,
    'gate_freight_elevator2':   models.Gate.freight_elevator2,
    'gate_freight_elevator3':   models.Gate.freight_elevator3,
    'gate_freight_elevator4':   models.Gate.freight_elevator4,
}

# Klyuchevye slova, ukazyvayushchie na marketingovye / reklamnyye raboty
_MARKETING_KEYWORDS = (
    "reklam", "panel", "vyvеsk", "banner", "oformleni", "vitrin",
    "brending", "ukazatel", "poster", "plakat", "laytboks", "stend",
    "logotip", "firmenn",
    # Kiriллица
    "реклам",
    "панел",
    "вывеск",
    "баннер",
    "оформлен",
    "витрин",
    "брендинг",
    "указател",
    "постер",
    "плакат",
    "лайтбокс",
    "стенд",
    "логотип",
    "фирменн",
)

# Klyuchevye slova dlya avto-opredeleniya kritichnosti tekh. zayavki
_CRITICAL_EL_KEYWORDS = (
    "выбил",
    "нет света",
    "замыкание",
    "не горит",
    "искр",
    "авари",
    "пожар",
    "задымлен",
    "короткое",
    "обгор",
)
_HIGH_PL_KEYWORDS = (
    "течёт",
    "течет",
    "затоплен",
    "прорвал",
    "прорвало",
    "потоп",
    "вода",
    "затекает",
    "авари",
)


def _auto_priority(worker_type, description: str) -> models.Priority:
    """Avtomaticheski opredelyaet prioritet po tipu spetsialista i klyuchevym slovam."""
    desc = description.lower()
    if worker_type == models.WorkerType.elevator:
        return models.Priority.critical
    if worker_type == models.WorkerType.electric:
        if any(kw in desc for kw in _CRITICAL_EL_KEYWORDS):
            return models.Priority.critical
    if worker_type == models.WorkerType.plumbing:
        if any(kw in desc for kw in _HIGH_PL_KEYWORDS):
            return models.Priority.high
    if worker_type == models.WorkerType.ventilation:
        return models.Priority.high
    return models.Priority.medium


def _fmt_sla(dt):
    return dt.strftime('%d.%m.%Y %H:%M') if dt else '-'


def _impex_max_days(outlet_category) -> int:
    """Максимальный срок действия пропуска в зависимости от категории точки."""
    from app.db.models import OutletCategory
    if outlet_category == OutletCategory.anchor:
        return 30
    return 7


# === Funktsiya vyzova iz status_routes.py (zapros otsenki posle done) =========

def request_rating_from_tenant(sender, vk_user_id, req_type, req_id):
    """Otkryt' u arendatora dialog otsenki zayavki (vyzываetsya posle done)."""
    with SessionLocal() as db:
        fsm.set_state(db, vk_user_id, S.RATING_WAIT_STARS,
                      {'req_type': req_type, 'req_id': req_id})
        sender(vk_user_id,
               texts.RATING_ASK_STARS.format(req_id=req_id),
               keyboards.rating_stars_kb())


# === Osnovnoy klass ==========================================================

class BotHandler:
    def __init__(self, sender, notifier: AdminNotifier):
        self.send = sender
        self.notifier = notifier

    def handle(self, vk_user_id, text, payload_raw=None, message_obj=None):
        text = (text or '').strip()
        cmd = _payload_cmd(payload_raw)
        photos = parse_photo_attachments(message_obj or {})

        # --- adminskie komandy (dlya VK ID v ADMIN_VK_IDS) ---
        admin_ids = settings.admin_vk_ids_list or []
        if vk_user_id in admin_ids and text.startswith('/'):
            if self._try_admin_command(vk_user_id, text):
                return

        # --- global'nye komandy otmeny/vozvrata ---
        if cmd == 'cancel' or text.lower() in ('отмена', '/cancel'):
            return self._back_to_menu(vk_user_id, prefix=texts.CANCELLED + '\n\n')

        if cmd == 'to_menu' or text.lower() in ('меню', '/menu', 'start', '/start', 'начать'):
            return self._start(vk_user_id)

        if text.lower() == '/switch' or cmd == 'switch_contract':
            return self._switch_contract(vk_user_id, text, cmd)

        with SessionLocal() as db:
            # --- proverka rezhima sistemy ---
            if not system_state.is_accepting(db):
                state_rec = system_state.get_state(db)
                return self.send(vk_user_id, system_state.pause_message(state_rec))

            state, data = fsm.get_state(db, vk_user_id)
            tenant = _tenant(db, vk_user_id)

            if tenant is None:
                return self._do_auth(db, vk_user_id, state, text)

            # --- anti-spam: limit zayavok (20/ch) ---
            _request_start_cmds = {
                'category_technical', 'category_impex',
                'category_permit', 'category_repair',
                'pass_start', 'pass_restart',
            }
            if cmd in _request_start_cmds and not check_rate_limit(db, tenant.id):
                return self.send(vk_user_id, texts.RATE_LIMIT_EXCEEDED)

            # --- menyu: vybor kategorii ---
            if cmd == 'category_technical':
                return self._on_technical(db, vk_user_id, tenant)

            if cmd == 'category_impex':
                fsm.set_state(db, vk_user_id, S.IMPEX_WAIT_DIR, {})
                return self.send(vk_user_id, texts.IMPEX_CHOOSE_DIRECTION,
                                 keyboards.direction_kb())

            if cmd in ('category_permit', 'category_repair'):
                return self._on_permit(db, vk_user_id, tenant)

            if cmd == 'category_other_pass':
                return self.send(vk_user_id, texts.OTHER_SUBMENU,
                                 keyboards.other_submenu_kb())

            if cmd in ('pass_start', 'pass_restart'):
                fsm.set_state(db, vk_user_id, S.PASS_WAIT_EMPLOYEE_NAME, {})
                self.send(vk_user_id, texts.PASS_INTRO, keyboards.cancel_kb())
                return self.send(vk_user_id, texts.PASS_ASK_NAME, keyboards.cancel_kb())

            if cmd == 'other_doc':
                return self.send(vk_user_id, texts.OTHER_DOC_INFO,
                                 keyboards.back_to_menu_kb())

            if cmd == 'admin_contact':
                contact = settings.ADMIN_CONTACT_INFO or '(контакты не заданы)'
                return self.send(vk_user_id,
                                 texts.ADMIN_INFO.format(contact=contact),
                                 keyboards.admin_contact_kb())

            if cmd == 'admin_write':
                fsm.set_state(db, vk_user_id, S.ADMIN_WAIT_MESSAGE, {})
                return self.send(vk_user_id, texts.ADMIN_ASK_MESSAGE,
                                 keyboards.cancel_kb())

            if cmd == 'my_contract':
                return self._show_my_contract(vk_user_id, tenant)

            if cmd == 'my_requests':
                return self._show_my_requests(db, vk_user_id, tenant)

            if cmd == 'add_contract':
                fsm.set_state(db, vk_user_id, S.ADD_CONTRACT, {})
                return self.send(vk_user_id, texts.ADD_CONTRACT_ASK,
                                 keyboards.cancel_kb())

            if cmd == 'switch_contract':
                return self._switch_contract(vk_user_id, text, cmd)

            if cmd == 'logout_contract':
                fsm.set_state(db, vk_user_id, S.LOGOUT_CONFIRM, {})
                return self.send(vk_user_id, texts.LOGOUT_CONFIRM_ASK,
                                 keyboards.logout_confirm_kb())

            # --- razvetvlenie po tekushchemu sostoyaniyu FSM ---
            # vvoz/vyvoz
            if state == S.IMPEX_WAIT_DIR:
                return self._impex_dir(db, vk_user_id, cmd, data)
            if state == S.IMPEX_WAIT_CAR:
                return self._impex_car(db, vk_user_id, text, data, tenant)
            if state == S.IMPEX_WAIT_DATE:
                return self._impex_date(db, vk_user_id, text, data, tenant)
            if state == S.IMPEX_WAIT_DURATION:
                return self._impex_duration(db, vk_user_id, text, cmd, data, tenant)
            if state == S.IMPEX_WAIT_GATE:
                return self._impex_gate(db, vk_user_id, cmd, data)
            if state == S.IMPEX_WAIT_RESP:
                return self._impex_resp(db, vk_user_id, text, data)
            if state == S.IMPEX_WAIT_RESP_PHONE:
                return self._impex_phone(db, vk_user_id, text, data)
            if state == S.IMPEX_WAIT_CARGO:
                return self._impex_cargo(db, vk_user_id, text, data, tenant)
            # IMPEX_WAIT_PRIORITY устарел — приоритет фиксирован (medium)
            # Оставлен для совместимости с активными сессиями
            if state == S.IMPEX_WAIT_PRIORITY:
                return self._impex_create(db, vk_user_id, data, tenant)

            # tekhnicheskie — prioritet opredelyaetsya avtomaticheski
            if state == S.WORK_WAIT_DESC:
                return self._work_desc(db, vk_user_id, text, data)
            if state == S.WORK_WAIT_PHOTO:
                return self._work_photo(db, vk_user_id, cmd, photos, data, tenant)
            if state == S.WORK_WAIT_PRIORITY:
                return self._work_priority_compat(db, vk_user_id, cmd, data, tenant)

            # naryad-dopusk
            if state == S.PERMIT_WAIT_DESC:
                return self._permit_desc(db, vk_user_id, text, data)
            if state == S.PERMIT_WAIT_PHOTO:
                return self._permit_photo(db, vk_user_id, cmd, photos, data, tenant)
            if state == S.PERMIT_WAIT_TIME:
                return self._permit_time(db, vk_user_id, text, data, tenant)
            if state == S.PERMIT_WAIT_MARKETING:
                return self._permit_marketing(db, vk_user_id, cmd, data, tenant)
            if state == S.PERMIT_WAIT_IMPEX_OFFER:
                return self._permit_impex_offer(db, vk_user_id, cmd, data)

            # ustarevshie sostoyaniya remont. — perenapravlyaem
            if state in (S.RM_WAIT_DESC, S.RM_WAIT_PHOTO, S.RM_WAIT_PRIORITY):
                fsm.set_state(db, vk_user_id, S.MAIN_MENU, {})
                return self.send(vk_user_id,
                                 "Раздел обновлён. Используйте кнопку «Наряд-допуск» в меню.",
                                 keyboards.main_menu_kb())

            # propusk
            if state == S.PASS_WAIT_EMPLOYEE_NAME:
                return self._pass_name(db, vk_user_id, text, data)
            if state == S.PASS_WAIT_EMPLOYEE_PHONE:
                return self._pass_phone(db, vk_user_id, text, data, tenant)
            if state == S.PASS_WAIT_CONFIRM:
                return self._pass_confirm(db, vk_user_id, cmd, data, tenant)

            if state == S.ADD_CONTRACT:
                return self._add_contract(db, vk_user_id, text, tenant)

            if state == S.LOGOUT_CONFIRM:
                return self._logout_contract(db, vk_user_id, cmd, tenant)

            if state == S.ADMIN_WAIT_MESSAGE:
                return self._admin_msg(db, vk_user_id, text, tenant)

            # otsenka kachestva
            if state == S.RATING_WAIT_STARS:
                return self._rate_stars(db, vk_user_id, cmd, data, tenant)
            if state == S.RATING_WAIT_COMMENT:
                return self._rate_comment(db, vk_user_id, cmd, text, data, tenant)

            return self.send(vk_user_id, texts.MENU_PROMPT, keyboards.main_menu_kb())

    # ========== start/menyu/avtorizatsiya =====================================

    def _start(self, vk_user_id):
        with SessionLocal() as db:
            if _tenant(db, vk_user_id) is None:
                fsm.set_state(db, vk_user_id, S.WAIT_CONTRACT, {})
                return self.send(vk_user_id, texts.GREETING_UNAUTH, None)
            fsm.set_state(db, vk_user_id, S.MAIN_MENU, {})
            return self.send(vk_user_id, texts.MENU_PROMPT, keyboards.main_menu_kb())

    def _back_to_menu(self, vk_user_id, prefix=''):
        with SessionLocal() as db:
            if _tenant(db, vk_user_id) is None:
                fsm.set_state(db, vk_user_id, S.WAIT_CONTRACT, {})
                return self.send(vk_user_id, texts.GREETING_UNAUTH, None)
            fsm.set_state(db, vk_user_id, S.MAIN_MENU, {})
            self.send(vk_user_id, prefix + texts.MENU_PROMPT, keyboards.main_menu_kb())

    def _do_auth(self, db, vk_id, state, text):
        if state == S.START or not text:
            fsm.set_state(db, vk_id, S.WAIT_CONTRACT, {})
            return self.send(vk_id, texts.GREETING_UNAUTH, None)

        number = text.strip()
        contract = (db.query(models.RentalContract)
                      .filter(models.RentalContract.number == number,
                              models.RentalContract.is_active.is_(True))
                      .first())
        if not contract:
            return self.send(vk_id, texts.AUTH_NOT_FOUND, None)

        db.add(models.Tenant(
            vk_user_id=vk_id,
            contract_id=contract.id,
            active_contract_id=contract.id,
        ))
        db.commit()
        logger.info(f"AUTH OK: vk_user_id={vk_id}, contract={contract.number}")

        fsm.set_state(db, vk_id, S.MAIN_MENU, {})
        self.send(vk_id,
                  texts.AUTH_OK.format(tenant_name=contract.tenant_name,
                                       outlet=contract.outlet or '-'),
                  keyboards.main_menu_kb())

    def _show_my_contract(self, vk_user_id, tenant):
        with SessionLocal() as db:
            t = db.get(models.Tenant, tenant.id)
            linked_count = db.query(models.TenantContract).filter_by(
                tenant_id=t.id).count() + 1  # +1 за основной договор
        c = _active_contract(tenant)
        cat_ru = texts.OUTLET_CATEGORY_RU.get(c.outlet_category.value,
                                               c.outlet_category.value)
        active_mark = (" [активный]"
                       if tenant.active_contract_id and
                          tenant.active_contract_id != tenant.contract_id
                       else "")
        msg = (f"Договор {c.number}{active_mark}\n"
               f"Арендатор: {c.tenant_name}\n"
               f"Торговая точка: {c.outlet or '-'}\n"
               f"Телефон: {c.phone or '-'}\n"
               f"Категория: {cat_ru}\n"
               f"Тех. обслуживание: "
               f"{'включено' if c.tech_service_included else 'не включено'}\n"
               f"Ввоз без ограничений по времени: "
               f"{'да' if c.can_load_anytime else 'нет (только 22:00–10:00)'}")
        return self.send(vk_user_id, msg,
                         keyboards.my_contract_kb(has_multiple=linked_count > 1))

    def _show_my_requests(self, db, vk_user_id, tenant):
        impex = db.query(models.ImportExportRequest).filter_by(tenant_id=tenant.id).all()
        work = db.query(models.WorkRequest).filter_by(tenant_id=tenant.id).all()
        passes = db.query(models.PassRequest).filter_by(tenant_id=tenant.id).all()
        all_reqs = []
        for r in impex:
            all_reqs.append(("Ввоз/вывоз", r.id, r.status, r.created_at))
        for r in work:
            cat_label = ("Техническая заявка"
                         if r.category == models.RequestCategory.technical
                         else "Наряд-допуск")
            all_reqs.append((cat_label, r.id, r.status, r.created_at))
        for r in passes:
            all_reqs.append(("Пропуск", r.id, r.status, r.created_at))
        all_reqs.sort(key=lambda x: x[3], reverse=True)
        if not all_reqs:
            msg = "У вас пока нет поданных заявок."
        else:
            lines = ["Ваши заявки (последние 10):", ""]
            for label, rid, status, created in all_reqs[:10]:
                st_ru = texts.STATUS_RU.get(status.value, status.value)
                lines.append(
                    f"{label} #{rid} - {st_ru} - {created.strftime('%d.%m %H:%M')}")
            msg = "\n".join(lines)
        return self.send(vk_user_id, msg, keyboards.main_menu_kb())

    # ========== smena aktivnogo dogovora (/switch) ===========================

    def _switch_contract(self, vk_user_id: int, text: str, cmd: str) -> None:
        with SessionLocal() as db:
            tenant = _tenant(db, vk_user_id)
            if tenant is None:
                return self.send(vk_user_id, texts.GREETING_UNAUTH)

            state, data = fsm.get_state(db, vk_user_id)

            if state == S.SWITCH_WAIT_CONTRACT:
                number = text.strip()
                linked_ids = {tc.contract_id for tc in tenant.tenant_contracts}
                linked_ids.add(tenant.contract_id)
                contract = (
                    db.query(models.RentalContract)
                    .filter(
                        models.RentalContract.number == number,
                        models.RentalContract.is_active.is_(True),
                        models.RentalContract.id.in_(linked_ids),
                    )
                    .first()
                )
                if contract is None:
                    return self.send(vk_user_id, texts.SWITCH_NOT_FOUND)

                tenant.active_contract_id = contract.id
                fsm.set_state(db, vk_user_id, S.MAIN_MENU, {})
                db.commit()
                logger.info(
                    f"Tenant #{tenant.id} switched to contract #{contract.id}")
                return self.send(
                    vk_user_id,
                    texts.SWITCH_DONE.format(
                        outlet=contract.outlet or "-",
                        tenant_name=contract.tenant_name,
                    ),
                    keyboards.main_menu_kb(),
                )

            linked_ids = {tc.contract_id for tc in tenant.tenant_contracts}
            linked_ids.add(tenant.contract_id)

            if len(linked_ids) <= 1:
                return self.send(vk_user_id, texts.SWITCH_NO_EXTRA)

            contracts = (
                db.query(models.RentalContract)
                .filter(
                    models.RentalContract.id.in_(linked_ids),
                    models.RentalContract.is_active.is_(True),
                )
                .order_by(models.RentalContract.number)
                .all()
            )
            active_id = tenant.active_contract_id or tenant.contract_id
            lines = []
            for c in contracts:
                marker = "[A] " if c.id == active_id else "    "
                lines.append(f"{marker}{c.number} - {c.outlet or c.tenant_name}")
            contracts_list = "\n".join(lines)

            fsm.set_state(db, vk_user_id, S.SWITCH_WAIT_CONTRACT, {})
            self.send(
                vk_user_id,
                texts.SWITCH_LIST.format(contracts_list=contracts_list)
                + "\n\nВведите номер договора:",
            )

    # ========== vykhod iz dogovora ===========================================

    def _logout_contract(self, db, vk_user_id: int, cmd: str,
                         tenant: models.Tenant) -> None:
        if cmd != 'logout_confirm':
            return self._back_to_menu(vk_user_id)

        # Удаляем все дополнительные привязки
        db.query(models.TenantContract).filter_by(tenant_id=tenant.id).delete()
        # Сбрасываем активный договор
        tenant.active_contract_id = None
        # Сбрасываем состояние FSM на начальный экран авторизации
        fsm.set_state(db, vk_user_id, S.WAIT_CONTRACT, {})
        # Удаляем запись Tenant чтобы при следующем сообщении бот запросил договор
        db.delete(tenant)
        db.commit()
        logger.info(f"Tenant vk={vk_user_id} logged out")
        return self.send(vk_user_id, texts.LOGOUT_DONE, None)

    # ========== dobavlenie novogo dogovora ===================================

    def _add_contract(self, db, vk_user_id: int, text: str,
                      tenant: models.Tenant) -> None:
        number = (text or '').strip()
        if not number:
            return self.send(vk_user_id, texts.ADD_CONTRACT_ASK,
                             keyboards.cancel_kb())

        contract = (
            db.query(models.RentalContract)
            .filter(
                models.RentalContract.number == number,
                models.RentalContract.is_active.is_(True),
            )
            .first()
        )
        if contract is None:
            return self.send(vk_user_id, texts.ADD_CONTRACT_NOT_FOUND,
                             keyboards.cancel_kb())

        # Проверяем, не привязан ли уже этот договор
        linked_ids = {tc.contract_id for tc in tenant.tenant_contracts}
        linked_ids.add(tenant.contract_id)
        if contract.id in linked_ids:
            fsm.set_state(db, vk_user_id, S.MAIN_MENU, {})
            return self.send(vk_user_id, texts.ADD_CONTRACT_ALREADY,
                             keyboards.main_menu_kb())

        # Привязываем и делаем активным
        db.add(models.TenantContract(
            tenant_id=tenant.id,
            contract_id=contract.id,
        ))
        tenant.active_contract_id = contract.id
        fsm.set_state(db, vk_user_id, S.MAIN_MENU, {})
        db.commit()
        logger.info(
            f"Tenant #{tenant.id} added contract #{contract.id} ({contract.number})")
        return self.send(
            vk_user_id,
            texts.ADD_CONTRACT_DONE.format(
                number=contract.number,
                outlet=contract.outlet or '-',
                tenant_name=contract.tenant_name,
            ),
            keyboards.main_menu_kb(),
        )

    # ========== adminskie komandy ============================================

    def _try_admin_command(self, vk_id, text):
        t = text.strip()
        with SessionLocal() as db:
            if t.startswith('/pause'):
                reason = t[6:].strip() or 'ne ukazana'
                system_state.pause(db, reason=reason)
                self.send(vk_id, texts.ADMIN_PAUSE_OK.format(reason=reason))
                return True
            if t == '/resume':
                system_state.resume(db)
                self.send(vk_id, texts.ADMIN_RESUME_OK)
                return True
            if t == '/status':
                st = system_state.get_state(db)
                if st.mode == models.SystemMode.normal:
                    self.send(vk_id, texts.ADMIN_STATUS_NORMAL)
                else:
                    self.send(vk_id, texts.ADMIN_STATUS_PAUSED.format(
                        reason=st.pause_reason or 'ne ukazana',
                        paused_at=(st.paused_at.strftime('%H:%M %d.%m')
                                   if st.paused_at else '-'),
                        resume_after=(st.resume_after.strftime('%H:%M %d.%m')
                                      if st.resume_after else 'ne zadano'),
                    ))
                return True
        return False

    # ========== vvoz/vyvoz ===================================================

    def _impex_dir(self, db, vk_id, cmd, data):
        if cmd == 'impex_dir_inbound':
            data['direction'] = 'inbound'
        elif cmd == 'impex_dir_outbound':
            data['direction'] = 'outbound'
        elif cmd == 'impex_dir_both':
            data['direction'] = 'both'
        else:
            return self.send(vk_id, texts.IMPEX_CHOOSE_DIRECTION,
                             keyboards.direction_kb())
        fsm.set_state(db, vk_id, S.IMPEX_WAIT_CAR, data)
        return self.send(vk_id, texts.IMPEX_ASK_CAR, keyboards.cancel_kb())

    def _impex_car(self, db, vk_id, text, data, tenant=None):
        ok, err = validators.validate_car(text)
        if not ok:
            return self.send(vk_id, f" {err}\n\n{texts.IMPEX_ASK_CAR}",
                             keyboards.cancel_kb())
        data['car_info'] = text
        fsm.set_state(db, vk_id, S.IMPEX_WAIT_DATE, data)
        # Подсказка: для ограниченных — с указанием окна 22:00-10:00
        if tenant and tenant.contract.can_load_anytime:
            date_hint = texts.IMPEX_ASK_DATE_ANYTIME
        else:
            date_hint = texts.IMPEX_ASK_DATE
        return self.send(vk_id, date_hint, keyboards.cancel_kb())

    def _impex_date(self, db, vk_id, text, data, tenant):
        dt_start, dt_end = _parse_dt_range(text)
        if dt_start is None:
            return self.send(vk_id, texts.PARSE_DT_RANGE_FAIL,
                             keyboards.cancel_kb())
        ok, err = validators.validate_future_date(dt_start)
        if not ok:
            return self.send(vk_id, f" {err}", keyboards.cancel_kb())
        can_load = tenant.contract.can_load_anytime
        ok, err = validators.validate_loading_time(dt_start, can_load_anytime=can_load)
        if not ok:
            return self.send(vk_id, err, keyboards.cancel_kb())
        # Проверяем также конец окна (если ограниченный арендатор)
        ok, err = validators.validate_loading_time(dt_end, can_load_anytime=can_load)
        if not ok:
            return self.send(vk_id, err, keyboards.cancel_kb())
        data['planned_date'] = dt_start.isoformat()
        data['planned_date_end'] = dt_end.isoformat()
        # Определяем максимальный срок пропуска по категории договора
        max_days = _impex_max_days(tenant.contract.outlet_category)
        data['impex_max_days'] = max_days
        fsm.set_state(db, vk_id, S.IMPEX_WAIT_DURATION, data)
        ask_text = (texts.IMPEX_ASK_DURATION_ANCHOR
                    if max_days == 30
                    else texts.IMPEX_ASK_DURATION_REGULAR)
        return self.send(vk_id, ask_text, keyboards.duration_kb(max_days))

    def _impex_duration(self, db, vk_id, text, cmd, data, tenant):
        max_days = data.get('impex_max_days', 7)
        # Кнопки быстрого выбора: dur_1, dur_2, dur_3, dur_5, dur_7, dur_14, dur_30
        if cmd and cmd.startswith('dur_'):
            days_str = cmd[4:]
        else:
            days_str = (text or '').strip()
        # Проверяем, что это число
        if not days_str.isdigit():
            err = texts.IMPEX_DURATION_ERR_INVALID
            ask = (texts.IMPEX_ASK_DURATION_ANCHOR
                   if max_days == 30 else texts.IMPEX_ASK_DURATION_REGULAR)
            return self.send(vk_id, f"{err}\n\n{ask}",
                             keyboards.duration_kb(max_days))
        days = int(days_str)
        if days < 1 or days > max_days:
            err = (texts.IMPEX_DURATION_ERR_ANCHOR
                   if max_days == 30 else texts.IMPEX_DURATION_ERR_REGULAR)
            return self.send(vk_id, err, keyboards.duration_kb(max_days))
        data['valid_days'] = days
        fsm.set_state(db, vk_id, S.IMPEX_WAIT_GATE, data)
        return self.send(vk_id, texts.IMPEX_ASK_GATE, keyboards.gate_kb())

    def _impex_gate(self, db, vk_id, cmd, data):
        gate = _GATE_MAP.get(cmd)
        if gate is None:
            return self.send(vk_id, "Выберите проход кнопкой:",
                             keyboards.gate_kb())
        data['gate'] = gate.value
        fsm.set_state(db, vk_id, S.IMPEX_WAIT_RESP, data)
        return self.send(vk_id, texts.IMPEX_ASK_RESP, keyboards.cancel_kb())

    def _impex_resp(self, db, vk_id, text, data):
        ok, err = validators.validate_full_name(text)
        if not ok:
            return self.send(vk_id, f" {err}", keyboards.cancel_kb())
        data['responsible_name'] = text
        fsm.set_state(db, vk_id, S.IMPEX_WAIT_RESP_PHONE, data)
        return self.send(vk_id, texts.IMPEX_ASK_RESP_PHONE, keyboards.cancel_kb())

    def _impex_phone(self, db, vk_id, text, data):
        ok, err = validators.validate_phone(text)
        if not ok:
            return self.send(vk_id, f" {err}", keyboards.cancel_kb())
        data['responsible_phone'] = text
        fsm.set_state(db, vk_id, S.IMPEX_WAIT_CARGO, data)
        return self.send(vk_id, texts.IMPEX_ASK_CARGO, keyboards.cancel_kb())

    def _impex_cargo(self, db, vk_id, text, data, tenant):
        ok, err = validators.validate_cargo(text)
        if not ok:
            return self.send(vk_id, f" {err}", keyboards.cancel_kb())
        data['cargo'] = text
        # Приоритет для ввоза/вывоза всегда medium — выбор убран
        return self._impex_create(db, vk_id, data, tenant)

    def _impex_create(self, db, vk_id, data, tenant):
        """Создаёт заявку на ввоз/вывоз. Приоритет фиксирован — medium."""
        prio = models.Priority.medium
        valid_days = data.get('valid_days', 1)
        planned_dt = datetime.fromisoformat(data['planned_date'])
        planned_dt_end = (
            datetime.fromisoformat(data['planned_date_end'])
            if data.get('planned_date_end') else None
        )
        req = models.ImportExportRequest(
            tenant_id=tenant.id,
            category=models.RequestCategory.import_export,
            priority=prio,
            direction=models.MoveDirection(data['direction']),
            car_info=data['car_info'],
            planned_date=planned_dt,
            planned_date_end=planned_dt_end,
            responsible_name=data['responsible_name'],
            responsible_phone=data['responsible_phone'],
            cargo=data['cargo'],
            gate=models.Gate(data['gate']),
            valid_days=valid_days,
        )
        db.add(req)
        db.commit()
        db.refresh(req)
        logger.info(
            f"ImpEx #{req.id} created (priority={prio.value}, "
            f"gate={req.gate.value}, valid_days={valid_days})")
        dir_ru = texts.DIRECTION_RU.get(req.direction.value, req.direction.value)
        # Формируем строку срока действия пропуска
        if valid_days == 1:
            duration_str = "1 день"
        else:
            from datetime import timedelta
            valid_until = planned_dt + timedelta(days=valid_days - 1)
            duration_str = (f"{valid_days} дн. "
                            f"(до {valid_until.strftime('%d.%m.%Y')} включ.)")
        # Форматируем временное окно
        time_window = req.planned_date.strftime('%H:%M')
        if planned_dt_end:
            time_window += f" — {planned_dt_end.strftime('%H:%M')}"
            if planned_dt_end.date() != planned_dt.date():
                time_window += f" ({planned_dt_end.strftime('%d.%m')})"
        det = (f"Направление: {dir_ru}\n"
               f"Авто: {req.car_info}\n"
               f"Дата въезда: {req.planned_date.strftime('%d.%m.%Y')} {time_window}\n"
               f"Срок действия пропуска: {duration_str}\n"
               f"Проход: {texts.GATE_RU.get(req.gate.value, req.gate.value)}\n"
               f"Ответственный: {req.responsible_name} "
               f"(тел. {req.responsible_phone})\n"
               f"Груз: {req.cargo}")
        self._reply_created(vk_id, req, det, eta='')
        self._notify_new(req, tenant, 'impex', det)
        fsm.set_state(db, vk_id, S.MAIN_MENU, {})

    # ========== tekhnicheskie (bez vybora tipa - ML) =========================

    def _on_technical(self, db, vk_id, tenant):
        if not tenant.contract.tech_service_included:
            return self.send(vk_id, texts.TECH_NOT_INCLUDED,
                             keyboards.main_menu_kb())
        fsm.set_state(db, vk_id, S.WORK_WAIT_DESC, {})
        self.send(vk_id, texts.TECH_INTRO, keyboards.cancel_kb())
        return self.send(vk_id, texts.TECH_ASK_DESC, keyboards.cancel_kb())

    def _work_desc(self, db, vk_id, text, data):
        ok, err = validators.validate_description(text)
        if not ok:
            return self.send(vk_id, f" {err}", keyboards.cancel_kb())
        data['description'] = text
        fsm.set_state(db, vk_id, S.WORK_WAIT_PHOTO, data)
        return self.send(vk_id, texts.TECH_ASK_PHOTO,
                         keyboards.yes_no_kb('photo_skip', 'photo_skip'))

    def _work_photo(self, db, vk_id, cmd, photos, data, tenant):
        if photos:
            data['photo_ids'] = photos

        # ML opredelyaet tip spetsialista
        worker_type, conf = ml_router.classify_for_worker(data['description'])

        # Prioritet opredelyaetsya avtomaticheski
        prio = _auto_priority(worker_type, data['description'])

        if worker_type is not None:
            deadline = compute_dynamic_deadline(db, worker_type, prio)
            status = models.RequestStatus.auto_accepted
        else:
            deadline = None
            status = models.RequestStatus.new

        req = models.WorkRequest(
            tenant_id=tenant.id,
            category=models.RequestCategory.technical,
            priority=prio,
            status=status,
            description=data['description'],
            photo_ids=data.get('photo_ids'),
            predicted_work_type=worker_type,
            predicted_confidence=conf,
            sla_deadline=deadline,
        )
        db.add(req)
        db.commit()
        db.refresh(req)
        logger.info(f"Work #{req.id} created (priority={prio.value}, "
                    f"predicted={worker_type and worker_type.value}, conf={conf:.2f})")

        if worker_type is not None:
            worker_ru = texts.WORKER_TYPE_RU.get(worker_type.value, worker_type.value)
            self.send(vk_id, texts.TECH_ACCEPTED_AUTO.format(
                req_id=req.id, worker_type=worker_ru,
                eta=format_deadline(deadline),
            ), keyboards.main_menu_kb())
        else:
            self._reply_created(vk_id, req,
                                f"Описание: {data['description'][:80]}", eta='')

        time_range = ""
        if data.get('work_time_from'):
            time_range = f" (с {data['work_time_from']} до {data['work_time_to']})"
        det = f"Описание: {data['description'][:120]}{time_range}"
        if worker_type:
            det += f"\nОпределяемый тип специалиста: {texts.WORKER_TYPE_RU.get(worker_type.value)}"
        self._notify_new(req, tenant, 'work', det)

        # Otpravit' kartochku v besedu tekhnikov s knopkoy [Prinyat zayavku]
        try:
            from app.services.tech_router import dispatch_to_workers_chat
            ok = dispatch_to_workers_chat(req, tenant)
            logger.info(f"dispatch_to_workers_chat result: {ok}")
        except Exception as exc:
            logger.exception(f"dispatch_to_workers_chat error: {exc}")

        fsm.set_state(db, vk_id, S.MAIN_MENU, {})

    def _work_priority_compat(self, db, vk_id, cmd, data, tenant):
        """Obratnaya sovmestimost': pol'zovatel' zastyal v ustarevsh. shage."""
        fsm.set_state(db, vk_id, S.MAIN_MENU, {})
        return self.send(vk_id,
                         "Shag vybora prioriteta ubrann - bot opredelyaet ego avtomaticheski.\n\n"
                         + texts.MENU_PROMPT,
                         keyboards.main_menu_kb())

    # ========== naryad-dopusk ================================================

    def _on_permit(self, db, vk_id, tenant):
        if not tenant.contract.tech_service_included:
            return self.send(vk_id, texts.TECH_NOT_INCLUDED,
                             keyboards.main_menu_kb())
        fsm.set_state(db, vk_id, S.PERMIT_WAIT_DESC, {})
        self.send(vk_id, texts.PERMIT_INTRO, keyboards.cancel_kb())
        return self.send(vk_id, texts.PERMIT_ASK_DESC, keyboards.cancel_kb())

    def _permit_desc(self, db, vk_id, text, data):
        ok, err = validators.validate_description(text, min_words=5)
        if not ok:
            return self.send(vk_id, f" {err}", keyboards.cancel_kb())
        data['description'] = text
        data['is_marketing'] = any(kw in text.lower() for kw in _MARKETING_KEYWORDS)
        fsm.set_state(db, vk_id, S.PERMIT_WAIT_PHOTO, data)
        return self.send(vk_id, texts.PERMIT_ASK_PHOTO,
                         keyboards.yes_no_kb('photo_skip', 'photo_skip'))

    def _permit_photo(self, db, vk_id, cmd, photos, data, tenant):
        if photos:
            data['photo_ids'] = photos
        # После фото всегда запрашиваем временной промежуток работ
        fsm.set_state(db, vk_id, S.PERMIT_WAIT_TIME, data)
        return self.send(vk_id, texts.PERMIT_ASK_TIME, keyboards.cancel_kb())

    def _permit_time(self, db, vk_id, text, data, tenant):
        t_from, t_to = _parse_time_range(text)
        if t_from is None:
            return self.send(vk_id, texts.PERMIT_TIME_ERR, keyboards.cancel_kb())
        data['work_time_from'] = t_from
        data['work_time_to'] = t_to
        if data.get('is_marketing'):
            fsm.set_state(db, vk_id, S.PERMIT_WAIT_MARKETING, data)
            return self.send(vk_id, texts.PERMIT_MARKETING_QUESTION,
                             keyboards.marketing_confirm_kb())
        return self._permit_create(db, vk_id, data, tenant, marketing_approved=None)

    def _permit_marketing(self, db, vk_id, cmd, data, tenant):
        if cmd not in ('marketing_yes', 'marketing_no'):
            return self.send(vk_id, texts.PERMIT_MARKETING_QUESTION,
                             keyboards.marketing_confirm_kb())
        data['marketing_approved'] = (cmd == 'marketing_yes')
        return self._permit_create(db, vk_id, data, tenant,
                                   marketing_approved=data['marketing_approved'])

    def _permit_create(self, db, vk_id, data, tenant, marketing_approved):
        """Sozdayot WorkRequest po naryad-dopusku i predlagaet oformit' vvoz."""
        status = (models.RequestStatus.awaiting_approval
                  if data.get('is_marketing')
                  else models.RequestStatus.auto_accepted)

        req = models.WorkRequest(
            tenant_id=tenant.id,
            category=models.RequestCategory.repair_construction,
            priority=models.Priority.medium,
            status=status,
            description=data['description'],
            photo_ids=data.get('photo_ids'),
            predicted_work_type=models.WorkerType.handyman,
            confirmed_work_type=models.WorkerType.handyman,
            work_time_from=data.get('work_time_from'),
            work_time_to=data.get('work_time_to'),
            sla_deadline=compute_dynamic_deadline(
                db, models.WorkerType.handyman, models.Priority.medium
            ),
        )
        db.add(req)
        db.commit()
        db.refresh(req)
        logger.info(f"Permit #{req.id} created "
                    f"(marketing={data.get('is_marketing')}, "
                    f"approved={marketing_approved})")

        det = f"Описание: {data['description'][:120]}"
        if data.get('is_marketing'):
            approved_ru = 'da' if marketing_approved else 'net'
            det += f"\nMarketing soglasovan: {approved_ru}"
        self._notify_new(req, tenant, 'work', det)

        if data.get('is_marketing') and not marketing_approved:
            self.send(vk_id, texts.PERMIT_MARKETING_NOT_APPROVED, keyboards.cancel_kb())

        fsm.set_state(db, vk_id, S.PERMIT_WAIT_IMPEX_OFFER,
                      {'permit_req_id': req.id})
        return self.send(vk_id,
                         texts.PERMIT_OFFER_IMPEX.format(req_id=req.id),
                         keyboards.permit_impex_offer_kb())

    def _permit_impex_offer(self, db, vk_id, cmd, data):
        """Pol'zovatel' otvetil na predlozhenie oformit' vvoz posle naryad-dopuska."""
        if cmd == 'permit_offer_yes':
            fsm.set_state(db, vk_id, S.IMPEX_WAIT_CAR, {'direction': 'inbound'})
            return self.send(vk_id, texts.IMPEX_ASK_CAR, keyboards.cancel_kb())
        fsm.set_state(db, vk_id, S.MAIN_MENU, {})
        return self.send(vk_id, texts.MENU_PROMPT, keyboards.main_menu_kb())

    # ========== propusk ======================================================

    def _pass_name(self, db, vk_id, text, data):
        ok, err = validators.validate_full_name(text)
        if not ok:
            return self.send(vk_id, f" {err}", keyboards.cancel_kb())
        data['employee_full_name'] = text
        fsm.set_state(db, vk_id, S.PASS_WAIT_EMPLOYEE_PHONE, data)
        return self.send(vk_id, texts.PASS_ASK_PHONE, keyboards.cancel_kb())

    def _pass_phone(self, db, vk_id, text, data, tenant):
        ok, err = validators.validate_phone(text)
        if not ok:
            return self.send(vk_id, f" {err}", keyboards.cancel_kb())
        data['employee_phone'] = text
        rendered = render_pass_application(
            applicant_name=tenant.contract.tenant_name,
            outlet=tenant.contract.outlet or '-',
            employee_name=data['employee_full_name'],
            employee_phone=data['employee_phone'],
        )
        data['rendered'] = rendered
        fsm.set_state(db, vk_id, S.PASS_WAIT_CONFIRM, data)
        return self.send(vk_id,
                         texts.PASS_CONFIRM_HEADER.format(rendered=rendered),
                         keyboards.pass_confirm_kb())

    def _pass_confirm(self, db, vk_id, cmd, data, tenant):
        if cmd == 'pass_restart':
            fsm.set_state(db, vk_id, S.PASS_WAIT_EMPLOYEE_NAME, {})
            return self.send(vk_id, texts.PASS_ASK_NAME, keyboards.cancel_kb())
        if cmd != 'pass_confirm':
            return self.send(vk_id, "Подтвердите кнопкой:",
                             keyboards.pass_confirm_kb())
        req = models.PassRequest(
            tenant_id=tenant.id,
            category=models.RequestCategory.pass_request,
            priority=models.Priority.low,
            applicant_name=tenant.contract.tenant_name,
            outlet=tenant.contract.outlet,
            employee_full_name=data['employee_full_name'],
            employee_phone=data['employee_phone'],
            rendered_text=data['rendered'],
        )
        db.add(req)
        db.commit()
        db.refresh(req)
        logger.info(f"Pass #{req.id} created")
        det = (f"Sotrudnik: {req.employee_full_name}\n"
               f"Telefon: {req.employee_phone}")
        self._reply_created(vk_id, req, det, eta='')
        self._notify_new(req, tenant, 'pass', det)
        fsm.set_state(db, vk_id, S.MAIN_MENU, {})

    # ========== soobshchenie administratoru ==================================

    def _admin_msg(self, db, vk_id, text, tenant):
        if not text or len(text) < 3:
            return self.send(vk_id, "Сообщение слишком короткое.",
                             keyboards.cancel_kb())
        msg = models.AdminMessage(tenant_id=tenant.id, text=text)
        db.add(msg)
        db.commit()
        db.refresh(msg)
        self.notifier.notify_admin_message(msg, tenant)
        self.send(vk_id, texts.ADMIN_MSG_FORWARDED, keyboards.main_menu_kb())
        fsm.set_state(db, vk_id, S.MAIN_MENU, {})

    # ========== otsenka kachestva ============================================

    _STARS = {'rate_1': 1, 'rate_2': 2, 'rate_3': 3, 'rate_4': 4, 'rate_5': 5}

    def _rate_stars(self, db, vk_id, cmd, data, tenant):
        if cmd == 'rate_skip':
            fsm.set_state(db, vk_id, S.MAIN_MENU, {})
            return self.send(vk_id, texts.RATING_THANKS, keyboards.main_menu_kb())
        stars = self._STARS.get(cmd)
        if stars is None:
            return self.send(
                vk_id,
                texts.RATING_ASK_STARS.format(req_id=data.get('req_id', '?')),
                keyboards.rating_stars_kb())
        data['stars'] = stars
        fsm.set_state(db, vk_id, S.RATING_WAIT_COMMENT, data)
        return self.send(vk_id, texts.RATING_ASK_COMMENT,
                         keyboards.rating_comment_kb())

    def _rate_comment(self, db, vk_id, cmd, text, data, tenant=None):
        if cmd == 'rate_no_comment':
            comment = None
        else:
            comment = text or None
        req_type = data.get('req_type', 'work')
        req_id = data.get('req_id')
        stars = data.get('stars')
        if req_id and stars is not None:
            try:
                if req_type == 'impex':
                    req = db.query(models.ImportExportRequest).get(req_id)
                else:
                    req = db.query(models.WorkRequest).get(req_id)
                if req:
                    req.rating = stars
                    req.rating_comment = comment
                    db.commit()
            except Exception:
                logger.exception("Ошибка сохранения оценки")
        fsm.set_state(db, vk_id, S.MAIN_MENU, {})
        return self.send(vk_id, texts.RATING_THANKS, keyboards.main_menu_kb())

    # ========== otvet na sozdannuyu zayavku ====================================

    def _reply_created(self, vk_id, req, details, eta=''):
        cat = (texts.CATEGORY_RU.get(req.category.value, req.category.value)
               if hasattr(req, 'category') else '')
        prio = texts.PRIORITY_RU.get(req.priority.value, req.priority.value)
        sla = _fmt_sla(req.sla_deadline)
        self.send(vk_id, texts.REQUEST_CREATED.format(
            req_id=req.id, category=cat, priority=prio,
            details=details, sla=sla, eta_comment=eta,
        ), keyboards.main_menu_kb())

    def _notify_new(self, req, tenant, req_type, details):
        try:
            self.notifier.notify_new_request(req, tenant, req_type, details)
        except Exception:
            logger.exception("Oshibka otpravki uvedomleniya administratoram")
