# Технический экскурс по коду проекта rental_chatbot

## Архитектурный обзор

Проект разбит на четыре независимых слоя:

```
rental_chatbot/
├── app/db/          ← модели данных (SQLAlchemy ORM + PostgreSQL)
├── app/bot/         ← FSM-бот ВКонтакте (VK Bots Long Poll API)
├── app/services/    ← бизнес-логика: SLA, ML, эскалация, маршрутизация
├── app/api/         ← REST API на FastAPI (JWT/bcrypt, для АРМ)
└── app/ml/          ← обучение и инференс классификатора заявок
```

Бот и API — два отдельных процесса. Бот слушает Long Poll VK, API обслуживает дашборд. Общаются через единую БД PostgreSQL.

---

## 1. Слой данных — `app/db/models.py`

**16 таблиц и 8 enum-типов**, реализованных через `sqlalchemy.orm.DeclarativeBase`.

### Основные enum'ы

- `RequestStatus` — 10 состояний жизненного цикла заявки: `new → auto_accepted / accepted → in_progress → tech_accepted → tech_done → awaiting_approval → done → closed / rejected`. Это не избыточность, а отражение реального бизнес-процесса — каждый переход имеет смысл (например `auto_accepted` означает, что ML сама направила заявку технику без участия администратора).
- `WorkerType` — 5 специализаций: `electric, plumbing, ventilation, elevator, handyman`. Именно по этому полю ML-классификатор маршрутизирует заявки.
- `Priority` — 4 уровня: `critical, high, medium, low`. Влияет на расчёт SLA.

### Ключевые таблицы

**`BotState`** — персистентный FSM. Вместо хранения состояний диалога в памяти процесса они пишутся в БД. Это позволяет перезапускать бот без потери сессий. Структура: `vk_user_id PK, state VARCHAR, data JSONB`. `data` — это произвольный словарь, в котором накапливаются ответы пользователя по мере прохождения диалога (например `{"car_info": "А123БВ77", "gate": "dock1"}`).

**`WorkRequest`** — центральная таблица. Содержит два поля типа: `predicted_work_type` (от ML) и `confirmed_work_type` (выбранный пользователем вручную или подтверждённый). Наличие обоих позволяет считать точность ML post-hoc. Поле `tech_chat_msg_id` хранит ID сообщения в беседе техников — нужно для редактирования карточки при нажатии кнопок «Принял» / «Готово».

**`RentalContract`** ↔ **`Tenant`** — у одного арендатора может быть несколько договоров (M:N через таблицу `TenantContract`). Поле `active_contract_id` в `Tenant` определяет, от имени какого договора арендатор работает в данный момент. Смена через команду `/switch`.

**`SystemState`** — singleton-таблица (всегда одна строка). Хранит режим системы `normal / paused`. Когда режим `paused`, бот отклоняет новые заявки и сообщает об этом пользователям. Администратор переключает через `PATCH /api/system/state`.

**`MlPrediction`** — аудит-лог всех предсказаний ML: что предсказано, с какой уверенностью, что было подтверждено позже. Используется для мониторинга деградации модели.

---

## 2. FSM-бот — `app/bot/`

### `fsm.py` — тонкая обёртка над `BotState`

Три функции: `get_state(db, vk_user_id)`, `set_state(db, vk_user_id, state, data)`, `reset(db, vk_user_id)`. Никакой логики — только персистентность состояния. `data` хранится в JSONB-колонке и при `get_state` возвращается как обычный Python-словарь.

### `states.py` — константы состояний

Порядка 30 строковых констант. Пример цепочки для ввоза/вывоза:

```
IMPEX_WAIT_DIR → IMPEX_WAIT_CAR → IMPEX_WAIT_DATE →
IMPEX_WAIT_GATE → IMPEX_WAIT_DURATION → IMPEX_WAIT_RESP →
IMPEX_WAIT_RESP_PHONE → IMPEX_WAIT_CARGO
```

Устаревшие псевдонимы (`REPAIR_WAIT_DESC` и т.д.) оставлены для совместимости с уже существующими сессиями в БД — нельзя просто удалить константу, если у живых пользователей состояние ещё не сброшено.

### `handlers.py` — главный диспетчер

Класс `BotHandler` с двумя зависимостями: `sender` (функция отправки сообщений) и `notifier: AdminNotifier`. Это — **Dependency Injection**: бот не знает, как именно отправляется сообщение, что позволяет в тестах заменить `sender` на mock-функцию без подъёма VK API.

Метод `handle(vk_user_id, text, attachments, db)` — цепочка приоритетных проверок:

1. **Команды администратора** — если VK-ID пользователя в `ADMIN_VK_IDS`, обрабатываем отдельно.
2. **Глобальный cancel/menu** — перехватывает «Отмена» на любом этапе диалога.
3. **Системный режим** — если `paused`, возвращаем пользователю сообщение об этом.
4. **Anti-spam** — `check_rate_limit(db, tenant.id)` через таблицу с временными метками. Не даёт создавать более N заявок в сутки.
5. **Диспетчер по состоянию** — `handler_map: dict[str, Callable]` маппит строку состояния на метод класса. Это чище, чем большой `if/elif`.

Метод `_work_photo()` — точка интеграции ML. Когда пользователь прикладывает фото к технической заявке, вызывается `ml_router.classify_for_worker(description)`. Если `confidence >= threshold (0.65)`: статус сразу `auto_accepted`, заявка уходит в беседу техников без участия администратора. Если ниже — статус `new`, ждёт ручной обработки.

Метод `_auto_priority(worker_type, description)` — простая эвристика до ML:
- лифт всегда `critical`
- для электрики/сантехники ищет ключевые слова опасности в тексте описания

`_MARKETING_KEYWORDS` — если в описании наряд-допуска обнаружены маркетинговые ключевые слова, статус переводится в `awaiting_approval` (ждёт согласования руководителем).

---

## 3. Сервисы — `app/services/`

### `sla.py` — динамический расчёт SLA

Функция `compute_dynamic_deadline(db, worker_type, priority)` работает в три шага:

**Шаг 1 — стартовый момент.** Читается `WorkerSchedule` для данного `worker_type`. Если расписание `24/7` — старт сейчас. Если дневное — `max(now, начало_смены_сегодня)`. Если смена уже закончилась — старт завтра в начале смены. Если расписания нет совсем — возвращает `now + 72h` (консервативный фоллбэк).

**Шаг 2 — базовое время.** Берётся из колонок `base_hours_critical/high/medium/low` записи `WorkerSchedule`. Это позволяет администратору настраивать SLA через АРМ, не меняя код.

**Шаг 3 — поправка за загрузку.** Считаются активные заявки для данного `worker_type` (по `confirmed_work_type`) плюс ожидающие (по `predicted_work_type` без подтверждения). Формула:

```
steps = ceil(total_load / 2)
load_hours = steps × load_factor_hours
deadline = shift_start + base_hours + load_hours
```

Ступенчатый рост выбран намеренно: маленькие флуктуации не должны сильно менять дедлайн. При 0 заявках — штраф 0. При 1–2 — один шаг. При 3–4 — два шага.

### `ml_router.py` — обёртка над классификатором

Функция `classify_for_worker(text, threshold)` — тонкий адаптер. Вызывает `predict_request_type` из `classifier.py`, конвертирует строковую метку в enum `WorkerType`, отсекает нерелевантные классы (`impex`, `pass_req`, `contact`) через `_NON_TECH_LABELS`. Все ошибки перехватываются — при отсутствии файла модели или любом исключении возвращает `(None, 0.0)`, то есть graceful degradation: заявка не потеряется, просто пойдёт на ручную обработку.

Маппинг меток:

```python
_LABEL_TO_WORKER = {
    "work_el":  WorkerType.electric,
    "work_pl":  WorkerType.plumbing,
    "work_ac":  WorkerType.ventilation,
    "elevator": WorkerType.elevator,
}
```

Функция `merge_predictions` — задел для будущего: объединяет предсказание по тексту (вес 0.7) и по фото CV-модели (вес 0.3) методом взвешенного голосования. При расхождении текстовая модель приоритетнее, но уверенность снижается на 15%.

### `escalator.py` — фоновый мониторинг SLA

`APScheduler BackgroundScheduler` — не asyncio, работает в отдельном потоке, не блокирует основной event loop FastAPI. Запускается с задержкой 30 секунд после старта (чтобы БД успела инициализироваться).

Задача `check_overdue_requests()` — итерирует по трём таблицам заявок (`ImportExportRequest`, `WorkRequest`, `PassRequest`), для каждой вызывает `is_overdue(deadline, status)`. Поле `escalated_at` — идемпотентность: однажды эскалированная заявка больше не попадёт в уведомление. При срабатывании шлётся VK-сообщение каждому из `SUPERVISOR_VK_IDS`. Если список пуст — фоллбэк на `ADMIN_VK_IDS`. Вся транзакция под `try/except/rollback` — сбой в одной итерации не роняет всю задачу.

### `tech_router.py` — беседа техников

Флоу трёхшаговый:

**Шаг 1.** `dispatch_to_workers_chat(req, tenant)` — форматирует карточку заявки и отправляет в беседу через `send_to_peer()`. Сохраняет `msg_id` обратно в `WorkRequest.tech_chat_msg_id`.

**Шаг 2.** Техник нажимает кнопку «Принял заявку» — VK отправляет `callback`-событие. `handle_tech_callback()` → `_cb_accept()`: меняет статус на `tech_accepted`, записывает `accepted_by_worker_id`, вызывает `edit_peer_msg()` — редактирует уже существующее сообщение (меняет текст карточки и кнопку на «Готово»). Арендатор получает уведомление с ETA.

**Шаг 3.** Техник нажимает «Готово» → `_cb_done()`: статус `done`, карточка обновляется без кнопок, у арендатора инициируется диалог оценки (`RATING_WAIT_STARS`).

Резервный путь — текстовые команды `/accept N` и `/done N` через `handle_tech_command()`. Удобно для техников, которые предпочитают текст кнопкам.

Определение `peer_id` беседы — сначала ищется в таблице `TechnicianChat` по `worker_type` (позволяет иметь разные беседы для электриков, сантехников и т.д.), затем фоллбэк на `TECH_CHAT_PEER_ID` из `.env`.

---

## 4. ML-подсистема — `app/ml/`

### `train.py` — обучение

**Архитектура Pipeline** — `FeatureUnion` из двух `TfidfVectorizer`:

```python
FeatureUnion([
    ("word", TfidfVectorizer(analyzer="word", ngram_range=(1, 2))),   # словосочетания
    ("char", TfidfVectorizer(analyzer="char_wb", ngram_range=(3, 5))) # символьные n-граммы
])
→ LogisticRegression(class_weight="balanced", C=3.0)
```

`word`-признаки хорошо работают на нормальных фразах. `char_wb`-признаки ловят разговорный сленг — «кондей», «кондёр», «выбило автомат». Параметр `balanced` критичен: датасет несбалансирован (заявок на электрику больше, чем на лифты), без балансировки модель игнорировала бы редкие классы.

**Стратегия оценки — три уровня:**

1. Hold-out 20% с `stratify=labels` — честная оценка без data leakage.
2. Кросс-валидация 5-fold по всему датасету — оценка дисперсии метрики (`f1_weighted`).
3. Финальная модель — обучается на 100% данных (hold-out возвращается обратно).
4. Smoke-тест — 9 конкретных примеров с ожидаемыми метками.

Модель сохраняется через `joblib` в `ml_data/model.joblib`.

### `classifier.py` — инференс

`_ModelHolder` — паттерн lazy initialization: первый вызов `predict_request_type` загружает модель с диска, последующие используют кэш в памяти процесса. `predict_proba([text])` возвращает вектор вероятностей по всем классам; берём `argmax`. `AVG_DURATION_HOURS` — словарь из `synthetic_data.py`, возвращается как `eta_hours` для информирования пользователя.

---

## 5. REST API — `app/api/main.py`

**FastAPI** с двумя lifecycle-хуками (`@app.on_event("startup/shutdown")`): при старте вызывается `init_db()` (создаёт таблицы если нет) и запускаются два планировщика — `escalator` и `schedule_reminder`. При остановке оба корректно шатдаунятся.

**Роутеры:**

| Роутер | Назначение |
|--------|------------|
| `vk_auth_router` | Аутентификация через VK Mini App (HMAC-подпись launch_params) |
| `status_router` | `PATCH /api/requests/{type}/{id}/status` |
| `system_router` | `PATCH /api/system/state` (переключение `paused`) |
| `reports_router` | `GET /api/reports/...` (экспорт в Excel) |
| `vk_silent_router` | Тихая авторизация через VK Bridge |

**Аутентификация** — `security.py`. `create_access_token(sub)` кодирует `sub` в JWT (HS256, TTL из `JWT_EXPIRES_MIN`). `get_current_admin` — FastAPI Depends, декодирует токен. Поддерживаются два типа `sub`: обычный логин (`sub="admin_login"`) и VK Mini App (`sub="vk:123456"`). Для VK-пользователей `VKAdmin` — лёгкая обёртка без записи в БД, права проверяются по `ADMIN_VK_IDS` из `.env`. Пароли хранятся через bcrypt (`passlib.CryptContext`).

**Статика** — `/miniapp` смонтирован как `StaticFiles(html=True)`, то есть `index.html` отдаётся на любой незнакомый URL (SPA-режим). `/dashboard` — отдельный HTML-файл, отдаётся через `FileResponse`.

---

## 6. Связность компонентов — общая схема потока

```
VK Long Poll → bot/main.py → BotHandler.handle()
                                ├── fsm.get_state()          (db: BotState)
                                ├── ml_router.classify()     (app/ml/classifier.py)
                                ├── sla.compute_deadline()   (db: WorkerSchedule)
                                ├── WorkRequest INSERT        (db: WorkRequest)
                                └── tech_router.dispatch()   → VK беседа техников
                                                                     ↓
                                              callback: tech_accept / tech_done
                                                             ↓
                                         арендатор: уведомление + диалог оценки

APScheduler (фон) → escalator.check_overdue_requests()
                         ├── sla.is_overdue()
                         └── VK-сообщение руководителю

FastAPI API ← dashboard.html / miniapp/index.html
          ├── JWT auth (security.py)
          ├── CRUD: contracts, requests
          └── PATCH /api/system/state → SystemState (паузирует бота)
```

### Ключевые архитектурные решения

**Разделение бота и API через БД.** Бот не делает HTTP-запросы к своему же API — это исключило бы возможность раздельного масштабирования и усложнило бы тесты. Оба процесса читают/пишут в PostgreSQL напрямую через SQLAlchemy, транзакционность обеспечивается на уровне БД.

**Персистентный FSM в БД вместо памяти.** Позволяет перезапускать бот-процесс в любой момент без потери диалоговых сессий пользователей. Обратная сторона — каждый шаг диалога делает 1–2 обращения к БД, но для данной нагрузки это приемлемо.

**Graceful degradation ML.** Если файл модели не найден или классификатор упал с исключением, заявка не теряется — она создаётся со статусом `new` и уходит на ручную обработку. Система работает без ML.

**Идемпотентность эскалации.** Поле `escalated_at` гарантирует, что руководитель получит уведомление о просрочке ровно один раз, даже если планировщик запустится несколько раз подряд.

**Dual-type в WorkRequest.** Хранение `predicted_work_type` и `confirmed_work_type` одновременно позволяет в любой момент вычислить точность ML на реальных данных без дополнительного логирования.
