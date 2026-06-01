-- ============================================================
-- RENTAL BOT — PostgreSQL schema
-- Запустить под суперпользователем Postgres:
--   psql -U postgres -f setup_postgres.sql
--
-- Создаёт:
--   пользователя "rental", пароль "rental"
--   базу данных "rental_bot"
--   все таблицы + ENUM-типы
-- ============================================================

-- ------------ 1. Пользователь и БД ------------
DO $$
BEGIN
  IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'rental') THEN
    CREATE USER rental WITH PASSWORD 'rental';
  END IF;
END
$$;

SELECT 'CREATE DATABASE rental_bot OWNER rental'
WHERE NOT EXISTS (SELECT FROM pg_database WHERE datname = 'rental_bot')\gexec

GRANT ALL PRIVILEGES ON DATABASE rental_bot TO rental;

-- Переключаемся на rental_bot для создания таблиц
\connect rental_bot

-- Права на схему public
GRANT ALL ON SCHEMA public TO rental;

-- ============================================================
-- 2. ENUM-типы
-- ============================================================

DO $$ BEGIN
  CREATE TYPE request_status AS ENUM (
    'new',
    'auto_accepted',
    'accepted',
    'in_progress',
    'tech_accepted',
    'tech_done',
    'awaiting_approval',
    'done',
    'closed',
    'rejected'
  );
EXCEPTION WHEN duplicate_object THEN NULL; END $$;

DO $$ BEGIN
  CREATE TYPE priority AS ENUM (
    'critical',
    'high',
    'medium',
    'low'
  );
EXCEPTION WHEN duplicate_object THEN NULL; END $$;

DO $$ BEGIN
  CREATE TYPE request_category AS ENUM (
    'technical',
    'repair_construction',
    'import_export',
    'pass_request',
    'direct_message'
  );
EXCEPTION WHEN duplicate_object THEN NULL; END $$;

DO $$ BEGIN
  CREATE TYPE move_direction AS ENUM (
    'inbound',
    'outbound'
  );
EXCEPTION WHEN duplicate_object THEN NULL; END $$;

DO $$ BEGIN
  CREATE TYPE gate AS ENUM (
    'dock1',
    'dock2',
    'service_stairs'
  );
EXCEPTION WHEN duplicate_object THEN NULL; END $$;

DO $$ BEGIN
  CREATE TYPE worker_type AS ENUM (
    'electric',
    'plumbing',
    'ventilation',
    'elevator',
    'handyman'
  );
EXCEPTION WHEN duplicate_object THEN NULL; END $$;

DO $$ BEGIN
  CREATE TYPE outlet_category AS ENUM (
    'anchor',
    'mini_anchor',
    'regular',
    'island',
    'food'
  );
EXCEPTION WHEN duplicate_object THEN NULL; END $$;

DO $$ BEGIN
  CREATE TYPE system_mode AS ENUM (
    'normal',
    'paused'
  );
EXCEPTION WHEN duplicate_object THEN NULL; END $$;

-- ============================================================
-- 3. ТАБЛИЦЫ
-- ============================================================

-- Администраторы АРМ
CREATE TABLE IF NOT EXISTS admins (
  id            SERIAL PRIMARY KEY,
  login         VARCHAR(64)  NOT NULL UNIQUE,
  password_hash VARCHAR(255) NOT NULL,
  name          VARCHAR(128) NOT NULL,
  is_active     BOOLEAN      NOT NULL DEFAULT TRUE,
  role          VARCHAR(32)  NOT NULL DEFAULT 'dispatcher',
  created_at    TIMESTAMP    NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS ix_admins_login ON admins (login);

-- Договоры аренды
CREATE TABLE IF NOT EXISTS rental_contracts (
  id                    SERIAL PRIMARY KEY,
  number                VARCHAR(64)      NOT NULL UNIQUE,
  tenant_name           VARCHAR(255)     NOT NULL,
  outlet                VARCHAR(255),
  phone                 VARCHAR(32),
  outlet_category       outlet_category  NOT NULL DEFAULT 'regular',
  area_sqm              INTEGER,
  tech_service_included BOOLEAN          NOT NULL DEFAULT FALSE,
  can_load_anytime      BOOLEAN          NOT NULL DEFAULT FALSE,
  is_active             BOOLEAN          NOT NULL DEFAULT TRUE,
  created_at            TIMESTAMP        NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS ix_rental_contracts_number ON rental_contracts (number);

-- Арендаторы (авторизованные пользователи чат-бота)
CREATE TABLE IF NOT EXISTS tenants (
  id                 SERIAL    PRIMARY KEY,
  vk_user_id         BIGINT    NOT NULL UNIQUE,
  contract_id        INTEGER   NOT NULL REFERENCES rental_contracts(id),
  active_contract_id INTEGER   REFERENCES rental_contracts(id),  -- активный договор (/switch)
  display_name       VARCHAR(255),
  push_allowed       BOOLEAN   NOT NULL DEFAULT FALSE,
  authorized_at      TIMESTAMP NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS ix_tenants_vk_user_id ON tenants (vk_user_id);

-- Дополнительные договоры арендатора (M:N для /switch и мультиточечных арендаторов)
CREATE TABLE IF NOT EXISTS tenant_contracts (
  id          SERIAL    PRIMARY KEY,
  tenant_id   INTEGER   NOT NULL REFERENCES tenants(id),
  contract_id INTEGER   NOT NULL REFERENCES rental_contracts(id),
  added_at    TIMESTAMP NOT NULL DEFAULT NOW(),
  UNIQUE (tenant_id, contract_id)
);
CREATE INDEX IF NOT EXISTS ix_tc_tenant_id ON tenant_contracts (tenant_id);

-- Состояния FSM диалогов
CREATE TABLE IF NOT EXISTS bot_states (
  vk_user_id BIGINT    PRIMARY KEY,
  state      VARCHAR(64) NOT NULL DEFAULT 'start',
  data       JSONB       NOT NULL DEFAULT '{}',
  updated_at TIMESTAMP   NOT NULL DEFAULT NOW()
);

-- Заявки на ввоз/вывоз
CREATE TABLE IF NOT EXISTS import_export_requests (
  id                SERIAL           PRIMARY KEY,
  tenant_id         INTEGER          NOT NULL REFERENCES tenants(id),
  category          request_category NOT NULL DEFAULT 'import_export',
  priority          priority         NOT NULL DEFAULT 'medium',
  status            request_status   NOT NULL DEFAULT 'new',
  direction         move_direction   NOT NULL,
  car_info          VARCHAR(255)     NOT NULL,
  planned_date      TIMESTAMP        NOT NULL,
  responsible_name  VARCHAR(255)     NOT NULL,
  responsible_phone VARCHAR(32)      NOT NULL,
  cargo             TEXT             NOT NULL,
  comment           TEXT,
  photo_ids         JSONB,
  gate              gate             NOT NULL,
  sla_deadline      TIMESTAMP,
  escalated_at      TIMESTAMP,
  rating            INTEGER          CHECK (rating BETWEEN 1 AND 5),
  rating_comment    TEXT,
  closed_at         TIMESTAMP,
  created_at        TIMESTAMP        NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS ix_ier_tenant_id ON import_export_requests (tenant_id);
CREATE INDEX IF NOT EXISTS ix_ier_status    ON import_export_requests (status);

-- Заявки на технические / ремонтно-монтажные работы
CREATE TABLE IF NOT EXISTS work_requests (
  id                     SERIAL           PRIMARY KEY,
  tenant_id              INTEGER          NOT NULL REFERENCES tenants(id),
  category               request_category NOT NULL DEFAULT 'technical',
  priority               priority         NOT NULL DEFAULT 'medium',
  status                 request_status   NOT NULL DEFAULT 'new',
  description            TEXT             NOT NULL,
  preferred_date         TIMESTAMP,
  assigned_to            INTEGER          REFERENCES admins(id),
  photo_ids              JSONB,
  predicted_work_type    worker_type,
  predicted_confidence   FLOAT,
  confirmed_work_type    worker_type,
  tech_chat_id           INTEGER,          -- FK добавлен ниже через ALTER TABLE
  accepted_by_worker_id  BIGINT,
  accepted_at            TIMESTAMP,
  completed_at           TIMESTAMP,
  sla_deadline           TIMESTAMP,
  escalated_at           TIMESTAMP,
  rating                 INTEGER          CHECK (rating BETWEEN 1 AND 5),
  rating_comment         TEXT,
  closed_at              TIMESTAMP,
  created_at             TIMESTAMP        NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS ix_wr_tenant_id ON work_requests (tenant_id);
CREATE INDEX IF NOT EXISTS ix_wr_status    ON work_requests (status);
CREATE INDEX IF NOT EXISTS ix_wr_category  ON work_requests (category);

-- Заявления на пропуска
CREATE TABLE IF NOT EXISTS pass_requests (
  id                 SERIAL           PRIMARY KEY,
  tenant_id          INTEGER          NOT NULL REFERENCES tenants(id),
  category           request_category NOT NULL DEFAULT 'pass_request',
  priority           priority         NOT NULL DEFAULT 'low',
  status             request_status   NOT NULL DEFAULT 'new',
  applicant_name     VARCHAR(255)     NOT NULL,
  outlet             VARCHAR(255),
  employee_full_name VARCHAR(255)     NOT NULL,
  employee_phone     VARCHAR(32)      NOT NULL,
  rendered_text      TEXT,
  sla_deadline       TIMESTAMP,
  escalated_at       TIMESTAMP,
  rating             INTEGER          CHECK (rating BETWEEN 1 AND 5),
  rating_comment     TEXT,
  closed_at          TIMESTAMP,
  created_at         TIMESTAMP        NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS ix_pr_tenant_id ON pass_requests (tenant_id);
CREATE INDEX IF NOT EXISTS ix_pr_status    ON pass_requests (status);

-- Свободные сообщения арендаторов администрации
CREATE TABLE IF NOT EXISTS admin_messages (
  id          SERIAL    PRIMARY KEY,
  tenant_id   INTEGER   NOT NULL REFERENCES tenants(id),
  text        TEXT      NOT NULL,
  is_handled  BOOLEAN   NOT NULL DEFAULT FALSE,
  handled_by  INTEGER   REFERENCES admins(id),
  handled_at  TIMESTAMP,
  photo_ids   JSONB,
  created_at  TIMESTAMP NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS ix_am_tenant_id  ON admin_messages (tenant_id);
CREATE INDEX IF NOT EXISTS ix_am_is_handled ON admin_messages (is_handled);

-- Графики работы техников + параметры SLA
CREATE TABLE IF NOT EXISTS worker_schedules (
  id                   SERIAL      PRIMARY KEY,
  worker_type          worker_type NOT NULL UNIQUE,
  shift_pattern        VARCHAR(16) NOT NULL DEFAULT '2/2',
  daily_start          TIME        NOT NULL,
  daily_end            TIME        NOT NULL,
  base_hours_critical  INTEGER     NOT NULL DEFAULT 2,
  base_hours_high      INTEGER     NOT NULL DEFAULT 4,
  base_hours_medium    INTEGER     NOT NULL DEFAULT 8,
  base_hours_low       INTEGER     NOT NULL DEFAULT 24,
  load_factor_hours    FLOAT       NOT NULL DEFAULT 3.5,
  is_active            BOOLEAN     NOT NULL DEFAULT TRUE,
  updated_at           TIMESTAMP   NOT NULL DEFAULT NOW()
);

-- Глобальный режим системы (singleton, id=1)
CREATE TABLE IF NOT EXISTS system_state (
  id            INTEGER     PRIMARY KEY DEFAULT 1,
  mode          system_mode NOT NULL DEFAULT 'normal',
  pause_reason  TEXT,
  paused_by     INTEGER     REFERENCES admins(id),
  paused_at     TIMESTAMP,
  resume_after  TIMESTAMP,
  updated_at    TIMESTAMP   NOT NULL DEFAULT NOW(),
  CONSTRAINT singleton CHECK (id = 1)
);

-- Журнал событий жизненного цикла заявок
CREATE TABLE IF NOT EXISTS audit_log (
  id           SERIAL    PRIMARY KEY,
  request_type VARCHAR(32) NOT NULL,
  request_id   INTEGER     NOT NULL,
  actor_id     INTEGER     REFERENCES admins(id),
  actor_kind   VARCHAR(16) NOT NULL,
  action       VARCHAR(64) NOT NULL,
  payload      JSONB,
  created_at   TIMESTAMP   NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS ix_al_request ON audit_log (request_type, request_id);

-- Кэш аналитических отчётов
CREATE TABLE IF NOT EXISTS report_snapshots (
  id           SERIAL    PRIMARY KEY,
  period_type  VARCHAR(16) NOT NULL,
  period_start TIMESTAMP   NOT NULL,
  period_end   TIMESTAMP   NOT NULL,
  metrics      JSONB       NOT NULL,
  created_at   TIMESTAMP   NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS ix_rs_period ON report_snapshots (period_type, period_start);

-- Групповые чаты техников в ВКонтакте (по одному чату на WorkerType)
CREATE TABLE IF NOT EXISTS technician_chats (
  id           SERIAL      PRIMARY KEY,
  worker_type  worker_type NOT NULL UNIQUE,
  vk_peer_id   BIGINT      NOT NULL,
  is_active    BOOLEAN     NOT NULL DEFAULT TRUE,
  updated_at   TIMESTAMP   NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS ix_tc_worker_type ON technician_chats (worker_type);

-- Привязать work_requests.tech_chat_id → technician_chats(id)
ALTER TABLE work_requests
  ADD CONSTRAINT IF NOT EXISTS fk_wr_tech_chat
  FOREIGN KEY (tech_chat_id) REFERENCES technician_chats(id);

-- Регулярные расписания поставок арендаторов
CREATE TABLE IF NOT EXISTS import_export_schedules (
  id               SERIAL          PRIMARY KEY,
  tenant_id        INTEGER         NOT NULL REFERENCES tenants(id),
  title            VARCHAR(255)    NOT NULL,
  direction        move_direction  NOT NULL,
  gate             gate            NOT NULL,
  cron_expr        VARCHAR(64)     NOT NULL,   -- напр. "0 23 * * 1,3,5"
  car_info         VARCHAR(255),
  responsible_name VARCHAR(255),
  responsible_phone VARCHAR(32),
  remind_hours_before INTEGER      NOT NULL DEFAULT 2,
  is_active        BOOLEAN         NOT NULL DEFAULT TRUE,
  created_at       TIMESTAMP       NOT NULL DEFAULT NOW(),
  updated_at       TIMESTAMP       NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS ix_ies_tenant_id ON import_export_schedules (tenant_id);
CREATE INDEX IF NOT EXISTS ix_ies_is_active ON import_export_schedules (is_active);

-- Журнал предсказаний ML-классификатора (мониторинг качества)
CREATE TABLE IF NOT EXISTS ml_predictions (
  id              SERIAL      PRIMARY KEY,
  request_id      INTEGER,                        -- NULL пока заявка не сохранена
  request_type    VARCHAR(32) NOT NULL DEFAULT 'work_request',
  input_text      TEXT        NOT NULL,
  predicted_label VARCHAR(64) NOT NULL,
  confidence      FLOAT       NOT NULL,
  confirmed_label VARCHAR(64),                    -- заполняется диспетчером
  was_correct     BOOLEAN,                        -- вычисляется при подтверждении
  model_version   VARCHAR(32),
  created_at      TIMESTAMP   NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS ix_mlp_request    ON ml_predictions (request_type, request_id);
CREATE INDEX IF NOT EXISTS ix_mlp_created_at ON ml_predictions (created_at);

-- ============================================================
-- Передаём rental права на все таблицы
-- ============================================================
GRANT ALL PRIVILEGES ON ALL TABLES    IN SCHEMA public TO rental;
GRANT ALL PRIVILEGES ON ALL SEQUENCES IN SCHEMA public TO rental;
ALTER DEFAULT PRIVILEGES IN SCHEMA public
  GRANT ALL ON TABLES    TO rental;
ALTER DEFAULT PRIVILEGES IN SCHEMA public
  GRANT ALL ON SEQUENCES TO rental;

\echo ''
\echo '✅  Схема rental_bot создана успешно.'
\echo ''
