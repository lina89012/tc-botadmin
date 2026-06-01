@echo off
chcp 65001 >nul
title Обучение ML-модели

cd /d "%~dp0"

echo ============================================================
echo  Обучение ML-модели классификатора заявок
echo  Лог сохраняется в: train_model.log
echo ============================================================
echo.

REM Очищаем лог
echo Запуск %date% %time% > train_model.log

REM Ищем Python
set PYTHON=
if exist ".venv\Scripts\python.exe" (
    set PYTHON=.venv\Scripts\python.exe
    echo [OK] Python: .venv
    echo [OK] Python: .venv >> train_model.log
) else if exist "env\Scripts\python.exe" (
    set PYTHON=env\Scripts\python.exe
    echo [OK] Python: env
    echo [OK] Python: env >> train_model.log
) else (
    where python >nul 2>&1
    if %errorlevel%==0 (
        set PYTHON=python
        echo [OK] Python: системный
        echo [OK] Python: системный >> train_model.log
    ) else (
        echo [ОШИБКА] Python не найден. Установите Python или активируйте venv.
        echo [ОШИБКА] Python не найден >> train_model.log
        pause
        exit /b 1
    )
)

REM Показываем версию Python
%PYTHON% --version
%PYTHON% --version >> train_model.log 2>&1

REM Проверяем .env
if not exist ".env" (
    echo [ОШИБКА] Файл .env не найден в папке проекта
    echo [ОШИБКА] .env не найден >> train_model.log
    pause
    exit /b 1
)
echo [OK] .env найден

echo.
echo [1/3] Установка scikit-learn и joblib...
%PYTHON% -m pip install "scikit-learn>=1.4.0" "joblib>=1.3.0" >> train_model.log 2>&1
if errorlevel 1 (
    echo [ОШИБКА] Не удалось установить зависимости. Проверьте train_model.log
    pause
    exit /b 1
)
echo [OK] Зависимости установлены

echo.
echo [2/3] Создание директории ml_data...
if not exist "ml_data" mkdir ml_data

echo.
echo [3/3] Запуск обучения...
echo ===========================================================p=
echo.

%PYTHON% -m app.ml.train 2>&1 | tee train_model.log
set EXITCODE=%ERRORLEVEL%

echo.
if %EXITCODE%==0 (
    echo ============================================================
    echo  Готово! Модель сохранена в ml_data\model.joblib
    echo ============================================================
) else (
    echo ============================================================
    echo  [ОШИБКА] Обучение завершилось с кодом %EXITCODE%
    echo  Подробности: train_model.log
    echo ============================================================
)

pause
