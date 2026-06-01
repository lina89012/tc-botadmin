# Архитектура системы и бизнес-процессы

Документ описывает архитектуру прототипа «Чат-бот ВКонтакте + АРМ + ML-модуль»
для автоматизированной обработки заявок арендаторов торгового центра, а также
формализует основные бизнес-процессы в нотациях UML (use-case, sequence) и
BPMN (диаграммы потоков).

Все диаграммы — на языке Mermaid; их можно открыть в VS Code (с расширением
Markdown Preview Mermaid Support), GitHub/GitLab или экспортировать в .png/.svg
через mermaid.live для вставки в пояснительную записку.

---

## 1. Контекст и роли пользователей

```mermaid
%%{init: {'theme':'neutral'}}%%
flowchart LR
    Tenant([👤 Арендатор])
    Admin([👨‍💼 Администратор УК])
    System(["🤖 Система: бот + АРМ + ML"])

    Tenant -- ВК-сообщения --> System
    System -- ответ / уведомление --> Tenant
    Admin -- управление через АРМ --> System
    System -- уведомление в ВК --> Admin
```

**Арендатор** — пользователь ВКонтакте, владелец/представитель торговой точки.
Взаимодействует с системой только через бот в ЛС сообщества.

**Администратор УК** — сотрудник управляющей компании. Работает с заявками
через веб-интерфейс (АРМ) и получает оперативные уведомления в ВК.

---

## 2. Use-case диаграмма

```mermaid
%%{init: {'theme':'neutral'}}%%
graph LR
    classDef actor fill:#e3f2fd,stroke:#1565c0
    classDef uc fill:#fff3e0,stroke:#e65100

    A((Арендатор)):::actor
    B((Администратор)):::actor

    UC1([Авторизоваться по № договора]):::uc
    UC2([Подать заявку на ввоз/вывоз]):::uc
    UC3([Подать заявку на работы]):::uc
    UC4([Подать заявление на пропуск]):::uc
    UC5([Написать администратору]):::uc
    UC6([Получить уведомление о статусе]):::uc

    UC7([Просмотреть заявки]):::uc
    UC8([Изменить статус заявки]):::uc
    UC9([Управлять справочником договоров]):::uc
    UC10([Обработать сообщение прямой связи]):::uc

    A --- UC1
    A --- UC2
    A --- UC3
    A --- UC4
    A --- UC5
    A --- UC6

    B --- UC7
    B --- UC8
    B --- UC9
    B --- UC10
```

---

## 3. Архитектура системы (компонентная диаграмма)

```mermaid
%%{init: {'theme':'neutral'}}%%
flowchart TB
    subgraph clients["Клиенты"]
        VK[/Пользователь ВКонтакте\nЛС сообщества/]
        Browser[/Браузер админа\ndashboard.html/]
    end

    subgraph backend["Backend (Python)"]
        Bot["Bot Worker\napp.bot.main\nLong Poll"]
        API["FastAPI\napp.api.main\nport 8000"]
        ML["ML-модуль\napp.ml.classifier\nTF-IDF + LogReg"]
        Notify["Notifier\napp.services.vk_messaging"]
    end

    DB[("PostgreSQL / SQLite\nrental_bot.db")]
    Model[("model.joblib")]

    VK <-- HTTPS --> Bot
    Browser <-- REST/JSON --> API

    Bot --> DB
    Bot --> ML
    Bot --> Notify
    API --> DB
    API --> Notify
    ML --> Model

    Notify -- messages.send --> VK
```

**Слои и их ответственность:**

- **Bot Worker** (`app/bot/`) — постоянно работающий процесс, опрашивает Bots
  Long Poll API ВКонтакте, обрабатывает сообщения через FSM, сохраняет заявки
  в БД, отправляет уведомления администраторам.
- **FastAPI** (`app/api/`) — REST-сервис для АРМ: авторизация (JWT),
  управление договорами, просмотр и смена статуса заявок, обработка прямых
  сообщений.
- **ML-модуль** (`app/ml/`) — классификатор типа обращения и оценщик сроков.
  Используется при свободных сообщениях арендатора для подсказки админу.
- **Notifier** (`app/services/vk_messaging.py`) — отправка сообщений
  пользователям ВК (как со стороны API, так и со стороны бота).
- **БД** — SQLAlchemy 2.0, схема в `app/db/models.py` (8 таблиц).

---

## 4. Бизнес-процессы (BPMN)

### 4.1. Авторизация арендатора

```mermaid
%%{init: {'theme':'neutral'}}%%
flowchart TD
    Start([Старт диалога])
    Greet[Бот: приглашение ввести № договора]
    GetNumber[Арендатор отправляет № договора]
    Check{Договор найден\nи активен?}
    Bind[Создать запись tenant\nvk_user_id ↔ contract_id]
    Menu[Бот: показать главное меню]
    Retry[Бот: «Договор не найден,\nпопробуйте ещё раз»]
    End([Авторизация завершена])

    Start --> Greet --> GetNumber --> Check
    Check -- да --> Bind --> Menu --> End
    Check -- нет --> Retry --> GetNumber
```

### 4.2. Подача заявки на ввоз/вывоз (BPMN)

```mermaid
%%{init: {'theme':'neutral'}}%%
flowchart LR
    S([Старт]) --> A1[Выбрать тип:\nввоз / вывоз]
    A1 --> A2[Ввести\nмарку и гос. номер]
    A2 --> A3[Ввести\nдату и время]
    A3 --> V1{Дата валидна?}
    V1 -- нет --> A3
    V1 -- да --> A4[Ввести ФИО\nответственного]
    A4 --> A5[Ввести телефон\nответственного]
    A5 --> A6[Описать груз]
    A6 --> Save[(Сохранить\nImportExportRequest)]
    Save --> N1[Уведомить\nарендатора:\n«Заявка №X принята»]
    Save --> N2[Уведомить\nадмина в ВК]
    N1 --> E([Финиш])
    N2 --> E
```

### 4.3. Подача заявления на пропуск

```mermaid
%%{init: {'theme':'neutral'}}%%
flowchart TD
    S([Старт]) --> Q1[Запросить ФИО сотрудника]
    Q1 --> V1{Длина ≥ 4?}
    V1 -- нет --> Q1
    V1 -- да --> Q2[Запросить телефон\nсотрудника]
    Q2 --> V2{≥ 7 цифр?}
    V2 -- нет --> Q2
    V2 -- да --> Render[Сформировать текст\nзаявления по бланку]
    Render --> Show[Показать арендатору\nдля проверки]
    Show --> Conf{Подтвердить?}
    Conf -- «заполнить заново» --> Q1
    Conf -- «подтвердить» --> Save[(Сохранить\nPassRequest)]
    Save --> NotifyAdm[Уведомить админа\nс полным текстом заявления]
    NotifyAdm --> NotifyTen[Уведомить арендатора\n«Заявка принята»]
    NotifyTen --> E([Финиш])
```

### 4.4. Обработка заявки администратором + эскалация

```mermaid
%%{init: {'theme':'neutral'}}%%
flowchart TD
    NewReq([Новая заявка в БД\nstatus=new])
    AdminVK[Админ получает\nуведомление в ВК]
    OpenARM[Админ открывает АРМ]
    Review{Заявка ясна?}
    Contact[Связаться\nс арендатором]
    ToWork[Кнопка «Принять\nв работу»]
    SetProgress[(status=in_progress)]
    NotifyT1[Уведомить арендатора:\n«Принята в работу»]
    Done[Выполнить работы /\nоформить документы]
    Close[Кнопка «Выполнено»]
    SetDone[(status=done)]
    NotifyT2[Уведомить арендатора:\n«Выполнено»]

    NewReq --> AdminVK --> OpenARM --> Review
    Review -- да --> ToWork --> SetProgress --> NotifyT1 --> Done --> Close --> SetDone --> NotifyT2
    Review -- нет --> Contact --> Review
```

### 4.5. Свободное сообщение → ML-классификация → эскалация

```mermaid
%%{init: {'theme':'neutral'}}%%
flowchart LR
    Tenant([Арендатор пишет\nсвободный текст]) --> Bot[Бот получает\nMessage]
    Bot --> Save[(AdminMessage:\nсохранить в БД)]
    Bot --> ML["ML: predict_request_type(text)"]
    ML --> Decision{confidence\n≥ 0.35?}
    Decision -- нет --> Forward[Переслать как есть\nадмину в ВК]
    Decision -- да --> Suggest[Подсказать арендатору:\n«Похоже это {тип},\nоформить как заявку?»]
    Decision -- да --> AdminTag[Уведомить админа\nс предсказанным типом + ETA]
    Forward --> End([Финиш])
    Suggest --> End
    AdminTag --> End
```

---

## 5. Sequence-диаграмма: смена статуса заявки

```mermaid
%%{init: {'theme':'neutral'}}%%
sequenceDiagram
    actor A as Администратор
    participant UI as dashboard.html
    participant API as FastAPI
    participant DB as БД
    participant VKM as VK Messaging
    participant VK as VK API
    actor T as Арендатор

    A->>UI: Клик «Принять в работу»
    UI->>API: PATCH /api/requests/{type}/{id}/status<br/>{"status":"in_progress"}
    API->>DB: UPDATE status, fetch tenant
    DB-->>API: tenant.vk_user_id
    API->>VKM: send_message(uid, "Принята в работу")
    VKM->>VK: messages.send
    VK-->>T: 🔔 Заявка №12 принята в работу
    API-->>UI: 200 OK {id, status}
    UI-->>A: Кнопки заявки обновились
```

---

## 6. Sequence-диаграмма: подача заявки на работы

```mermaid
%%{init: {'theme':'neutral'}}%%
sequenceDiagram
    actor T as Арендатор
    participant VK as VK API
    participant Bot as Bot Worker
    participant FSM as bot_states (БД)
    participant DB as БД заявок
    participant VKM as VK Messaging
    actor A as Админ

    T->>VK: «🛠 Заявка на работы»
    VK->>Bot: Long Poll: message_new
    Bot->>FSM: get_state(uid)
    FSM-->>Bot: MAIN_MENU
    Bot->>FSM: set_state(WORK_WAIT_TYPE)
    Bot->>VK: «Какие работы?» + кнопки
    VK-->>T: Кнопки [Кондиционер][Электрик]...
    T->>VK: «Кондиционер»
    VK->>Bot: payload cmd=work_type_ac
    Bot->>FSM: data.type=ac, state=WORK_WAIT_DESC
    Bot->>VK: «Опишите проблему»
    T->>VK: «Не охлаждает второй день»
    VK->>Bot: text
    Bot->>FSM: data.desc=..., state=WORK_WAIT_DATE
    Bot->>VK: «Желаемая дата?»
    T->>VK: «20.05.2026»
    Bot->>DB: INSERT WorkRequest
    DB-->>Bot: id=42
    Bot->>VK: «Заявка №42 принята»
    Bot->>VKM: notify_admins(text)
    VKM->>VK: messages.send -> admins
    VK-->>A: 🔔 Новая заявка №42
```

---

## 7. Модель данных (ER-диаграмма)

```mermaid
%%{init: {'theme':'neutral'}}%%
erDiagram
    RentalContract ||--o{ Tenant : "1..N"
    Tenant ||--o{ ImportExportRequest : "1..N"
    Tenant ||--o{ WorkRequest : "1..N"
    Tenant ||--o{ PassRequest : "1..N"
    Tenant ||--o{ AdminMessage : "1..N"
    Tenant ||--|| BotState : "1..1"

    RentalContract {
        int id PK
        string number "уникальный № договора"
        string tenant_name
        string outlet
        string phone
        bool is_active
        datetime created_at
    }
    Tenant {
        int id PK
        bigint vk_user_id "уникальный"
        int contract_id FK
        string display_name
        datetime authorized_at
    }
    BotState {
        bigint vk_user_id PK
        string state "FSM-состояние"
        json data "собранные поля диалога"
    }
    ImportExportRequest {
        int id PK
        int tenant_id FK
        enum direction "inbound/outbound"
        string car_info
        datetime planned_date
        string responsible_name
        string responsible_phone
        text cargo
        enum status "new/in_progress/done/rejected"
    }
    WorkRequest {
        int id PK
        int tenant_id FK
        enum work_type "ac/electric/plumbing/other"
        text description
        datetime preferred_date
        enum status
    }
    PassRequest {
        int id PK
        int tenant_id FK
        string applicant_name
        string outlet
        string employee_full_name
        string employee_phone
        text rendered_text "готовый текст заявления"
        enum status
    }
    AdminMessage {
        int id PK
        int tenant_id FK
        text text
        bool is_handled
    }
    Admin {
        int id PK
        string login "уникальный"
        string password_hash "bcrypt"
        string name
        bool is_active
    }
```

---

## 8. ML-модуль: схема обучения и инференса

```mermaid
%%{init: {'theme':'neutral'}}%%
flowchart LR
    subgraph train["ОБУЧЕНИЕ (offline)"]
        direction TB
        DS["Синтетический датасет\n150 примеров × 6 классов\napp/ml/synthetic_data.py"]
        Split["train_test_split\n80/20 стратифицированно"]
        Vec["TfidfVectorizer\nchar_wb 3..5 n-grams"]
        Clf["LogisticRegression\nclass_weight=balanced\nC=2.0"]
        Eval["classification_report"]
        Save["joblib.dump\nml_data/model.joblib"]
        DS --> Split --> Vec --> Clf --> Eval
        Clf --> Save
    end

    subgraph infer["ИНФЕРЕНС (online)"]
        direction TB
        Text["Свободный текст\nот арендатора"]
        Load["joblib.load(model)"]
        Predict["pipeline.predict_proba"]
        Threshold{"confidence\n≥ 0.35?"}
        ETA["Прогноз срока\n(AVG_DURATION_HOURS)"]
        Out["(label, conf, eta)"]

        Text --> Load --> Predict --> Threshold
        Threshold -- да --> ETA --> Out
        Threshold -- нет --> Out
    end

    Save -.используется.-> Load
```

**Классы:**

| Метка | Назначение | Примеры | Средний срок (часов) |
| --- | --- | --- | --- |
| `impex` | Ввоз/вывоз товара | «Газель приедет в 10», «хочу заказать машину» | 4 |
| `work_ac` | Кондиционер | «не работает кондей», «течёт сплит» | 24 |
| `work_el` | Электрика | «выбило автомат», «нет света» | 8 |
| `work_pl` | Сантехника | «прорвало трубу», «засор» | 6 |
| `pass_req` | Пропуск | «оформить пропуск сотруднику» | 48 |
| `contact` | Общий вопрос | «когда платить аренду», «нужна консультация» | 4 |

**Алгоритм:** TF-IDF на символьных n-граммах (3..5) хорошо работает с
короткими русскими репликами, в т.ч. с разговорной лексикой («кондей»,
«кондёр») и опечатками. LogisticRegression обеспечивает интерпретируемость
и быструю обучаемость на малых выборках. Параметр `class_weight=balanced`
компенсирует неравномерность классов в обучающей выборке.

---

## 9. Деплой и операционная модель

```mermaid
%%{init: {'theme':'neutral'}}%%
flowchart LR
    subgraph srv["Сервер УК (systemd)"]
        bot_svc["rental-bot.service\npython -m app.bot.main"]
        api_svc["rental-api.service\nuvicorn app.api.main:app"]
        db[(PostgreSQL)]
    end

    subgraph admins["Рабочее место админа"]
        chrome[Браузер с dashboard.html]
    end

    subgraph vk["ВКонтакте"]
        community[Сообщество TCbot]
        tenants[Арендаторы]
    end

    bot_svc <--Long Poll--> community
    api_svc <--HTTPS--> chrome
    bot_svc --> db
    api_svc --> db
    tenants <--> community
```

---

## 10. Соответствие требованиям ТЗ

| Пункт ТЗ | Реализация |
| --- | --- |
| 1. Формализация бизнес-процессов | Этот документ: use-case, BPMN, sequence, ER, компонентная диаграммы |
| 2. Архитектура: бот + ML + БД + АРМ | §3 — компонентная диаграмма; код в `app/bot/`, `app/ml/`, `app/api/`, `app/db/`, `dashboard.html` |
| 3. Бот: приём заявок + эскалация к админу | §4.1–4.4: 4 BPMN-диаграммы сценариев; эскалация = уведомления в ВК + таблица `admin_messages` |
| 4. ML: классификация + прогноз сроков | §8: схема и таблица классов; код в `app/ml/`, модель `model.joblib` |
| 5. АРМ: управление, статусы, прямая связь | §5–6: sequence-диаграммы; `dashboard.html` + `app/api/status_routes.py` |
