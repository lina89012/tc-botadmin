@echo off
chcp 65001 >nul
echo ============================================================
echo   Rental Bot — Автоматическая настройка PostgreSQL
echo ============================================================
echo.

REM ── Поиск psql в стандартных местах установки PostgreSQL ──────────────────
set PSQL=
if exist "C:\Program Files\PostgreSQL\17\bin\psql.exe" set PSQL=C:\Program Files\PostgreSQL\17\bin\psql.exe
if exist "C:\Program Files\PostgreSQL\16\bin\psql.exe" set PSQL=C:\Program Files\PostgreSQL\16\bin\psql.exe
if exist "C:\Program Files\PostgreSQL\15\bin\psql.exe" set PSQL=C:\Program Files\PostgreSQL\15\bin\psql.exe
if exist "C:\Program Files\PostgreSQL\14\bin\psql.exe" set PSQL=C:\Program Files\PostgreSQL\14\bin\psql.exe

REM Если psql уже в PATH — используем его
where psql >nul 2>&1 && set PSQL=psql

if "%PSQL%"=="" (
    echo [ОШИБКА] psql не найден.
    echo.
    echo Установите PostgreSQL с сайта: https://www.postgresql.org/download/windows/
    echo При установке убедитесь, что выбрана опция "Add to PATH".
    echo.
    pause
    exit /b 1
)

echo [OK] psql найден: %PSQL%
echo.

REM ── Запрос пароля суперпользователя postgres ──────────────────────────────
set /p PG_PASSWORD=Введите пароль пользователя postgres (Enter = пустой):

echo.
echo [1/2] Создание схемы БД (пользователь rental, база rental_bot)...
echo       Файл: setup_postgres.sql
echo.

set PGPASSWORD=%PG_PASSWORD%
"%PSQL%" -h localhost -p 5432 -U postgres -d postgres -f "%~dp0setup_postgres.sql"

if %ERRORLEVEL% neq 0 (
    echo.
    echo [ОШИБКА] Не удалось создать схему.
    echo Проверьте:
    echo   - Запущен ли сервер PostgreSQL (services.msc -^> postgresql-x64-XX)
    echo   - Верный ли пароль пользователя postgres
    echo   - Порт 5432 (стандартный)
    echo.
    pause
    exit /b 1
)

echo.
echo [2/2] Загрузка начальных данных (seed)...
echo       Файл: seed_postgres.sql
echo.

set PGPASSWORD=rental
"%PSQL%" -h localhost -p 5432 -U rental -d rental_bot -f "%~dp0seed_postgres.sql"

if %ERRORLEVEL% neq 0 (
    echo.
    echo [ПРЕДУПРЕЖДЕНИЕ] Схема создана, но seed-данные не загружены.
    echo Попробуйте вручную:
    echo   psql -U rental -d rental_bot -f seed_postgres.sql
    echo.
) else (
    echo.
    echo ============================================================
    echo   БАЗА ДАННЫХ УСПЕШНО СОЗДАНА!
    echo ============================================================
    echo.
    echo   Подключение для проекта (.env):
    echo   DATABASE_URL=postgresql+psycopg2://rental:rental@localhost:5432/rental_bot
    echo.
    echo   Логин в АРМ-панели:
    echo   Пользователь: admin
    echo   Пароль:       admin123
    echo.
    echo   Демо-договоры: A-001/2025, A-002/2025, A-003/2025, A-004/2025
    echo ============================================================
)

echo.
pause
