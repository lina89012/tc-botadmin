#!/usr/bin/env python3
"""
Полная инициализация PostgreSQL для rental_chatbot.

ЗАПУСК (из папки проекта):
    python init_database.py
    python init_database.py --host localhost --port 5432 --superuser postgres --superpassword ВАШ_ПАРОЛЬ

Что делает:
  1. Создаёт пользователя 'rental' с паролем 'rental'
  2. Создаёт базу данных 'rental_bot'
  3. Создаёт все 16 таблиц и 8 ENUM-типов
  4. Загружает начальные данные (admin, договоры, расписания техников)
"""

import argparse
import getpass
import sys
from pathlib import Path

HERE = Path(__file__).parent


# ── Шаг 0: проверяем / устанавливаем psycopg2 ────────────────────────────────

def ensure_psycopg2():
    try:
        import psycopg2
        return psycopg2
    except ImportError:
        pass

    print("📦 psycopg2 не найден, устанавливаю...")
    import subprocess
    result = subprocess.run(
        [sys.executable, "-m", "pip", "install", "psycopg2-binary", "-q"],
        capture_output=True, text=True
    )
    if result.returncode != 0:
        print("❌ Не удалось установить psycopg2-binary:")
        print(result.stderr)
        print("\nПопробуйте вручную:\n  pip install psycopg2-binary")
        sys.exit(1)

    import psycopg2
    print("✅ psycopg2 установлен")
    return psycopg2


# ── Шаг 1: создать роль и БД ─────────────────────────────────────────────────

def create_role_and_db(psycopg2, *, host, port, superuser, superpassword):
    print(f"\n[1/4] Подключение к PostgreSQL ({host}:{port}) как '{superuser}'...")
    try:
        conn = psycopg2.connect(
            host=host, port=port,
            user=superuser, password=superpassword,
            dbname="postgres",
            connect_timeout=5,
        )
    except Exception as e:
        print(f"❌ Не удалось подключиться: {e}")
        print("\nПроверьте:")
        print("  • Запущен ли сервис PostgreSQL (Пуск → services.msc → postgresql-x64-*)")
        print("  • Верный ли пароль пользователя postgres")
        print(f"  • Порт: {port}")
        sys.exit(1)

    conn.autocommit = True
    cur = conn.cursor()

    # Создаём роль
    cur.execute("SELECT 1 FROM pg_roles WHERE rolname='rental'")
    if not cur.fetchone():
        cur.execute("CREATE USER rental WITH PASSWORD 'rental'")
        print("   ✅ Пользователь 'rental' создан (пароль: rental)")
    else:
        print("   ℹ️  Пользователь 'rental' уже существует")

    # Создаём БД
    cur.execute("SELECT 1 FROM pg_database WHERE datname='rental_bot'")
    if not cur.fetchone():
        cur.execute("CREATE DATABASE rental_bot OWNER rental")
        print("   ✅ База данных 'rental_bot' создана")
    else:
        print("   ℹ️  База данных 'rental_bot' уже существует")

    cur.execute("GRANT ALL PRIVILEGES ON DATABASE rental_bot TO rental")
    cur.close()
    conn.close()
    return True


# ── Шаг 2: создать схему (ENUM + таблицы) ────────────────────────────────────

ENUMS_SQL = """
DO $$ BEGIN CREATE TYPE request_status AS ENUM (
    'new','auto_accepted','accepted','in_progress',
    'tech_accepted','tech_done','awaiting_approval',
    'done','closed','rejected'
); EXCEPTION WHEN duplicate_object THEN NULL; END $$;

DO $$ BEGIN CREATE TYPE priority AS ENUM (
    'critical','high','medium','low'
); EXCEPTION WHEN duplicate_object THEN NULL; END $$;

DO $$ BEGIN CREATE TYPE request_category AS ENUM (
    'technical','repair_construction','import_export','pass_request','direct_message'
); EXCEPTION WHEN duplicate_object THEN NULL; END $$;

DO $$ BEGIN CREATE TYPE move_direction AS ENUM (
    'inbound','outbound'
); EXCEPTION WHEN duplicate_object THEN NULL; END $$;

DO $$ BEGIN CREATE TYPE gate AS ENUM (
    'dock1','dock2','service_stairs'
); EXCEPTION WHEN duplicate_object THEN NULL; END $$;

DO $$ BEGIN CREATE TYPE worker_type AS ENUM (
    'electric','plumbing','ventilation','elevator','handyman'
); EXCEPTION WHEN duplicate_object THEN NULL; END $$;

DO $$ BEGIN CREATE TYPE outlet_category AS ENUM (
    'anchor','mini_anchor','regular','island','food'
); EXCEPTION WHEN duplicate_object THEN NULL; END $$;

DO $$ BEGIN CREATE TYPE system_mode AS ENUM (
    'normal','paused'
); EXCEPTION WHEN duplicate_object THEN NULL; END $$;
"""

TABLES_SQL = """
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

CREATE TABLE IF NOT EXISTS rental_contracts (
  id                    SERIAL PRIMARY KEY,
  number                VARCHAR(64)     NOT NULL UNIQUE,
  tenant_name           VARCHAR(255)    NOT NULL,
  outlet                VARCHAR(255),
  phone                 VARCHAR(32),
  outlet_category       outlet_category NOT NULL DEFAULT 'regular',
  area_sqm              INTEGER,
  tech_service_included BOOLEAN         NOT NULL DEFAULT FALSE,
  can_load_anytime      BOOLEAN         NOT NULL DEFAULT FALSE,
  is_active             BOOLEAN         NOT NULL DEFAULT TRUE,
  created_at            TIMESTAMP       NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS ix_rental_contracts_number ON rental_contracts (number);

CREATE TABLE IF NOT EXISTS tenants (
  id                 SERIAL    PRIMARY KEY,
  vk_user_id         BIGINT    NOT NULL UNIQUE,
  contract_id        INTEGER   NOT NULL REFERENCES rental_contracts(id),
  active_contract_id INTEGER   REFERENCES rental_contracts(id),
  display_name       VARCHAR(255),
  push_allowed       BOOLEAN   NOT NULL DEFAULT FALSE,
  authorized_at      TIMESTAMP NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS ix_tenants_vk_user_id ON tenants (vk_user_id);

CREATE TABLE IF NOT EXISTS tenant_contracts (
  id          SERIAL    PRIMARY KEY,
  tenant_id   INTEGER   NOT NULL REFERENCES tenants(id),
  contract_id INTEGER   NOT NULL REFERENCES rental_contracts(id),
  added_at    TIMESTAMP NOT NULL DEFAULT NOW(),
  UNIQUE (tenant_id, contract_id)
);
CREATE INDEX IF NOT EXISTS ix_tc_tenant_id ON tenant_contracts (tenant_id);

CREATE TABLE IF NOT EXISTS bot_states (
  vk_user_id BIGINT      PRIMARY KEY,
  state      VARCHAR(64) NOT NULL DEFAULT 'start',
  data       JSONB       NOT NULL DEFAULT '{}',
  updated_at TIMESTAMP   NOT NULL DEFAULT NOW()
);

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

CREATE TABLE IF NOT EXISTS technician_chats (
  id          SERIAL      PRIMARY KEY,
  worker_type worker_type NOT NULL UNIQUE,
  vk_peer_id  BIGINT      NOT NULL,
  is_active   BOOLEAN     NOT NULL DEFAULT FALSE,
  updated_at  TIMESTAMP   NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS work_requests (
  id                    SERIAL           PRIMARY KEY,
  tenant_id             INTEGER          NOT NULL REFERENCES tenants(id),
  category              request_category NOT NULL DEFAULT 'technical',
  priority              priority         NOT NULL DEFAULT 'medium',
  status                request_status   NOT NULL DEFAULT 'new',
  description           TEXT             NOT NULL,
  preferred_date        TIMESTAMP,
  assigned_to           INTEGER          REFERENCES admins(id),
  photo_ids             JSONB,
  predicted_work_type   worker_type,
  predicted_confidence  FLOAT,
  confirmed_work_type   worker_type,
  tech_chat_id          INTEGER          REFERENCES technician_chats(id),
  accepted_by_worker_id BIGINT,
  accepted_at           TIMESTAMP,
  completed_at          TIMESTAMP,
  sla_deadline          TIMESTAMP,
  escalated_at          TIMESTAMP,
  rating                INTEGER          CHECK (rating BETWEEN 1 AND 5),
  rating_comment        TEXT,
  closed_at             TIMESTAMP,
  created_at            TIMESTAMP        NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS ix_wr_tenant_id ON work_requests (tenant_id);
CREATE INDEX IF NOT EXISTS ix_wr_status    ON work_requests (status);
CREATE INDEX IF NOT EXISTS ix_wr_category  ON work_requests (category);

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

CREATE TABLE IF NOT EXISTS admin_messages (
  id         SERIAL    PRIMARY KEY,
  tenant_id  INTEGER   NOT NULL REFERENCES tenants(id),
  text       TEXT      NOT NULL,
  is_handled BOOLEAN   NOT NULL DEFAULT FALSE,
  handled_by INTEGER   REFERENCES admins(id),
  handled_at TIMESTAMP,
  photo_ids  JSONB,
  created_at TIMESTAMP NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS ix_am_tenant_id  ON admin_messages (tenant_id);
CREATE INDEX IF NOT EXISTS ix_am_is_handled ON admin_messages (is_handled);

CREATE TABLE IF NOT EXISTS worker_schedules (
  id                  SERIAL      PRIMARY KEY,
  worker_type         worker_type NOT NULL UNIQUE,
  shift_pattern       VARCHAR(16) NOT NULL DEFAULT '2/2',
  daily_start         TIME        NOT NULL,
  daily_end           TIME        NOT NULL,
  base_hours_critical INTEGER     NOT NULL DEFAULT 2,
  base_hours_high     INTEGER     NOT NULL DEFAULT 4,
  base_hours_medium   INTEGER     NOT NULL DEFAULT 8,
  base_hours_low      INTEGER     NOT NULL DEFAULT 24,
  load_factor_hours   FLOAT       NOT NULL DEFAULT 3.5,
  is_active           BOOLEAN     NOT NULL DEFAULT TRUE,
  updated_at          TIMESTAMP   NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS system_state (
  id           INTEGER     PRIMARY KEY DEFAULT 1,
  mode         system_mode NOT NULL DEFAULT 'normal',
  pause_reason TEXT,
  paused_by    INTEGER     REFERENCES admins(id),
  paused_at    TIMESTAMP,
  resume_after TIMESTAMP,
  updated_at   TIMESTAMP   NOT NULL DEFAULT NOW(),
  CONSTRAINT singleton CHECK (id = 1)
);

CREATE TABLE IF NOT EXISTS audit_log (
  id           SERIAL      PRIMARY KEY,
  request_type VARCHAR(32) NOT NULL,
  request_id   INTEGER     NOT NULL,
  actor_id     INTEGER     REFERENCES admins(id),
  actor_kind   VARCHAR(16) NOT NULL,
  action       VARCHAR(64) NOT NULL,
  payload      JSONB,
  created_at   TIMESTAMP   NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS ix_al_request ON audit_log (request_type, request_id);

CREATE TABLE IF NOT EXISTS report_snapshots (
  id           SERIAL      PRIMARY KEY,
  period_type  VARCHAR(16) NOT NULL,
  period_start TIMESTAMP   NOT NULL,
  period_end   TIMESTAMP   NOT NULL,
  metrics      JSONB        NOT NULL,
  created_at   TIMESTAMP   NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS ix_rs_period ON report_snapshots (period_type, period_start);

CREATE TABLE IF NOT EXISTS import_export_schedules (
  id                  SERIAL         PRIMARY KEY,
  tenant_id           INTEGER        NOT NULL REFERENCES tenants(id),
  title               VARCHAR(255)   NOT NULL,
  direction           move_direction NOT NULL,
  gate                gate           NOT NULL,
  cron_expr           VARCHAR(64)    NOT NULL,
  car_info            VARCHAR(255),
  responsible_name    VARCHAR(255),
  responsible_phone   VARCHAR(32),
  remind_hours_before INTEGER        NOT NULL DEFAULT 2,
  is_active           BOOLEAN        NOT NULL DEFAULT TRUE,
  created_at          TIMESTAMP      NOT NULL DEFAULT NOW(),
  updated_at          TIMESTAMP      NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS ix_ies_tenant_id ON import_export_schedules (tenant_id);

CREATE TABLE IF NOT EXISTS ml_predictions (
  id              SERIAL      PRIMARY KEY,
  request_id      INTEGER,
  request_type    VARCHAR(32) NOT NULL DEFAULT 'work_request',
  input_text      TEXT        NOT NULL,
  predicted_label VARCHAR(64) NOT NULL,
  confidence      FLOAT       NOT NULL,
  confirmed_label VARCHAR(64),
  was_correct     BOOLEAN,
  model_version   VARCHAR(32),
  created_at      TIMESTAMP   NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS ix_mlp_request    ON ml_predictions (request_type, request_id);
CREATE INDEX IF NOT EXISTS ix_mlp_created_at ON ml_predictions (created_at);

GRANT ALL PRIVILEGES ON ALL TABLES    IN SCHEMA public TO rental;
GRANT ALL PRIVILEGES ON ALL SEQUENCES IN SCHEMA public TO rental;
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT ALL ON TABLES    TO rental;
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT ALL ON SEQUENCES TO rental;
"""


def create_schema(psycopg2, *, host, port, password):
    print("\n[2/4] Создание ENUM-типов и таблиц...")
    conn = psycopg2.connect(
        host=host, port=port,
        user="rental", password="rental",
        dbname="rental_bot",
    )
    conn.autocommit = True
    cur = conn.cursor()
    cur.execute(ENUMS_SQL)
    cur.execute(TABLES_SQL)
    cur.close()
    conn.close()
    print("   ✅ 16 таблиц и 8 ENUM-типов созданы")


# ── Шаг 3: seed-данные ───────────────────────────────────────────────────────

SEED_SQL = """
INSERT INTO admins (login, password_hash, name, role, is_active)
VALUES (
  'admin',
  '$2b$12$EIXmL3GOXqFbZKLdBs8mou7pCRLjhVnqxcQBr9XfaAnpqp4lMCluG',
  'Admin', 'dispatcher', TRUE
) ON CONFLICT (login) DO NOTHING;

INSERT INTO rental_contracts
  (number, tenant_name, outlet, phone, outlet_category, area_sqm,
   tech_service_included, can_load_anytime, is_active)
VALUES
  ('A-001/2025', 'ИП Иванов И.И.',    'ТТ № 12, павильон 5',  '+7 900 000-00-01', 'regular', 120,  TRUE,  FALSE, TRUE),
  ('A-002/2025', 'ООО "СинемаПарк"', '3 этаж, кинотеатр',    '+7 900 000-00-02', 'anchor',  2500, TRUE,  TRUE,  TRUE),
  ('A-003/2025', 'ООО "Бургеры и Ко"','Фудкорт, точка 4',     '+7 900 000-00-03', 'food',    85,   TRUE,  TRUE,  TRUE),
  ('A-004/2025', 'ИП Петрова А.С.',   '1 этаж, остров № 3',   '+7 900 000-00-04', 'island',  24,   FALSE, FALSE, TRUE)
ON CONFLICT (number) DO NOTHING;

INSERT INTO worker_schedules
  (worker_type, shift_pattern, daily_start, daily_end,
   base_hours_critical, base_hours_high, base_hours_medium, base_hours_low,
   load_factor_hours, is_active)
VALUES
  ('electric',    '2/2',  '08:00', '20:00', 2, 4,  8,   24,  3.5, TRUE),
  ('plumbing',    '5/2',  '09:00', '18:00', 2, 6,  12,  48,  3.0, TRUE),
  ('ventilation', '5/2',  '09:00', '18:00', 3, 8,  24,  72,  4.0, TRUE),
  ('elevator',    '24/7', '00:00', '23:59', 1, 4,  12,  48,  2.0, TRUE),
  ('handyman',    '5/2',  '09:00', '18:00', 4, 12, 48,  168, 6.0, TRUE)
ON CONFLICT (worker_type) DO NOTHING;

INSERT INTO system_state (id, mode) VALUES (1, 'normal')
ON CONFLICT (id) DO NOTHING;

INSERT INTO technician_chats (worker_type, vk_peer_id, is_active)
VALUES
  ('electric',    2000000001, FALSE),
  ('plumbing',    2000000002, FALSE),
  ('ventilation', 2000000003, FALSE),
  ('elevator',    2000000004, FALSE),
  ('handyman',    2000000005, FALSE)
ON CONFLICT (worker_type) DO NOTHING;
"""


def seed_data(psycopg2, *, host, port):
    print("\n[3/4] Загрузка начальных данных...")
    conn = psycopg2.connect(
        host=host, port=port,
        user="rental", password="rental",
        dbname="rental_bot",
    )
    conn.autocommit = True
    cur = conn.cursor()
    cur.execute(SEED_SQL)
    cur.close()
    conn.close()
    print("   ✅ Данные загружены")


# ── Шаг 4: верификация ───────────────────────────────────────────────────────

def verify(psycopg2, *, host, port):
    print("\n[4/4] Проверка результата...")
    conn = psycopg2.connect(
        host=host, port=port,
        user="rental", password="rental",
        dbname="rental_bot",
    )
    cur = conn.cursor()

    cur.execute("""
        SELECT table_name FROM information_schema.tables
        WHERE table_schema='public' ORDER BY table_name
    """)
    tables = [r[0] for r in cur.fetchall()]
    print(f"   Таблицы ({len(tables)}): {', '.join(tables)}")

    cur.execute("SELECT COUNT(*) FROM admins")
    admins = cur.fetchone()[0]
    cur.execute("SELECT COUNT(*) FROM rental_contracts")
    contracts = cur.fetchone()[0]
    cur.execute("SELECT COUNT(*) FROM worker_schedules")
    schedules = cur.fetchone()[0]
    print(f"   Администраторы: {admins} | Договоры: {contracts} | Расписания: {schedules}")

    cur.close()
    conn.close()
    return len(tables) >= 14


# ── main ──────────────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(description="Инициализация PostgreSQL для rental_chatbot")
    parser.add_argument("--host",          default="localhost")
    parser.add_argument("--port",          default=5432, type=int)
    parser.add_argument("--superuser",     default="postgres",
                        help="Суперпользователь PostgreSQL (default: postgres)")
    parser.add_argument("--superpassword", default=None,
                        help="Пароль суперпользователя (если не указан — спросит интерактивно)")
    parser.add_argument("--skip-seed",     action="store_true",
                        help="Не загружать начальные данные")
    args = parser.parse_args()

    print("=" * 60)
    print("  Rental Bot — Инициализация PostgreSQL")
    print("=" * 60)
    print(f"  Хост: {args.host}:{args.port}")
    print(f"  Суперпользователь: {args.superuser}")

    superpassword = args.superpassword
    if superpassword is None:
        superpassword = getpass.getpass(f"\nПароль пользователя '{args.superuser}': ")

    psycopg2 = ensure_psycopg2()

    create_role_and_db(psycopg2,
                       host=args.host, port=args.port,
                       superuser=args.superuser, superpassword=superpassword)

    create_schema(psycopg2, host=args.host, port=args.port, password="rental")

    if not args.skip_seed:
        seed_data(psycopg2, host=args.host, port=args.port)

    ok = verify(psycopg2, host=args.host, port=args.port)

    print("\n" + "=" * 60)
    if ok:
        print("  ✅  БАЗА ДАННЫХ ГОТОВА!")
    else:
        print("  ⚠️  Созданы не все таблицы, проверьте вывод выше.")
    print()
    print("  Строка подключения (.env):")
    print(f"  DATABASE_URL=postgresql+psycopg2://rental:rental@{args.host}:{args.port}/rental_bot")
    print()
    print("  Логин в АРМ:  admin / admin123")
    print("  Договоры:     A-001/2025, A-002/2025, A-003/2025, A-004/2025")
    print()
    print("  ⚠️  Чаты техников: задайте реальные vk_peer_id в таблице")
    print("      technician_chats и выставьте is_active = TRUE")
    print("=" * 60)


if __name__ == "__main__":
    main()
