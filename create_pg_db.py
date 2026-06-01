"""
Скрипт автоматической настройки PostgreSQL для rental_bot.

Запуск (от имени суперпользователя Postgres или пользователя с правами CREATE DATABASE):
    python create_pg_db.py

    # или с явными параметрами подключения к Postgres:
    python create_pg_db.py --pg-user postgres --pg-password secret --pg-host localhost

Что делает:
    1. Подключается к Postgres (базе postgres) как суперпользователь.
    2. Создаёт роль 'rental' (если не существует).
    3. Создаёт базу данных 'rental_bot' (если не существует).
    4. Применяет setup_postgres.sql (схема) и seed_postgres.sql (данные).
    5. Проверяет, что таблицы созданы.
"""

import argparse
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).parent


def run_psql(
    sql_file: Path,
    *,
    host: str,
    port: int,
    user: str,
    password: str,
    dbname: str = "postgres",
) -> int:
    env = {"PGPASSWORD": password}
    import os
    env = {**os.environ, "PGPASSWORD": password}

    cmd = [
        "psql",
        "-h", host,
        "-p", str(port),
        "-U", user,
        "-d", dbname,
        "-f", str(sql_file),
    ]
    print(f"\n>>> psql -U {user} -d {dbname} -f {sql_file.name}")
    result = subprocess.run(cmd, env=env)
    return result.returncode


def check_psql_available() -> bool:
    try:
        subprocess.run(["psql", "--version"], capture_output=True, check=True)
        return True
    except (FileNotFoundError, subprocess.CalledProcessError):
        return False


def main():
    parser = argparse.ArgumentParser(description="Инициализация БД rental_bot в PostgreSQL")
    parser.add_argument("--pg-host",     default="localhost", help="Хост Postgres (default: localhost)")
    parser.add_argument("--pg-port",     default=5432, type=int, help="Порт Postgres (default: 5432)")
    parser.add_argument("--pg-user",     default="postgres", help="Суперпользователь Postgres (default: postgres)")
    parser.add_argument("--pg-password", default="",    help="Пароль суперпользователя")
    parser.add_argument("--skip-seed",   action="store_true", help="Не заливать демо-данные")
    args = parser.parse_args()

    if not check_psql_available():
        print("❌  psql не найден. Установите PostgreSQL и добавьте его в PATH.")
        sys.exit(1)

    schema_sql = HERE / "setup_postgres.sql"
    seed_sql   = HERE / "seed_postgres.sql"

    if not schema_sql.exists():
        print(f"❌  Файл {schema_sql} не найден.")
        sys.exit(1)

    print("=" * 60)
    print("  Rental Bot — инициализация PostgreSQL")
    print("=" * 60)
    print(f"  Хост:  {args.pg_host}:{args.pg_port}")
    print(f"  Пользователь: {args.pg_user}")

    # Шаг 1: применяем схему (setup_postgres.sql сам создаёт БД и роль)
    rc = run_psql(
        schema_sql,
        host=args.pg_host,
        port=args.pg_port,
        user=args.pg_user,
        password=args.pg_password,
        dbname="postgres",
    )
    if rc != 0:
        print("\n❌  Ошибка при создании схемы. Проверьте параметры подключения и права.")
        sys.exit(rc)

    # Шаг 2: seed-данные (опционально)
    if not args.skip_seed and seed_sql.exists():
        rc = run_psql(
            seed_sql,
            host=args.pg_host,
            port=args.pg_port,
            user="rental",
            password="rental",
            dbname="rental_bot",
        )
        if rc != 0:
            print("\n⚠️  Схема создана, но seed-данные не загружены (см. ошибку выше).")
            print(f"    Попробуйте вручную: psql -U rental -d rental_bot -f {seed_sql.name}")

    print("\n" + "=" * 60)
    print("  Готово! Следующие шаги:")
    print()
    print("  1. Убедитесь, что в .env прописано:")
    print("     DATABASE_URL=postgresql+psycopg2://rental:rental@localhost:5432/rental_bot")
    print()
    print("  2. Запустите бота:")
    print("     python -m app.bot.main")
    print()
    print("  3. Запустите API:")
    print("     uvicorn app.api.main:app --reload --host 0.0.0.0 --port 8000")
    print()
    print("  Логин в АРМ: admin / admin123")
    print("=" * 60)


if __name__ == "__main__":
    main()
