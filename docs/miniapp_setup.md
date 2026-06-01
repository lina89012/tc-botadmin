# Развёртывание АРМ как VK Mini App

Mini App — это веб-приложение, открывающееся в iframe внутри ВКонтакте. От
обычного сайта отличается тем, что:

1. ВК сам авторизует пользователя — фронт получает подписанные launch-параметры
   (`vk_user_id`, `vk_app_id` и т.д.) в query-string.
2. Бэкенд верифицирует подпись (HMAC-SHA256 на secure key приложения) и решает,
   разрешить ли пользователю работать. Никаких отдельных логин/пароль.
3. Mini App должен быть доступен по HTTPS — `http://localhost` ВК не пустит.

В этом проекте Mini App-фронтенд — это `miniapp/index.html`, бэкенд —
существующий FastAPI с новым эндпоинтом `POST /api/auth/vk`.

---

## Сценарий 1: Разработка через ngrok (5 минут)

Самый простой вариант: ваш компьютер остаётся «сервером», ngrok даёт публичный
HTTPS-туннель к нему. Подходит, чтобы быстро попробовать Mini App без аренды
сервера.

### Шаг 1. Установить ngrok

1. Зарегистрироваться: <https://dashboard.ngrok.com/signup> (бесплатно).
2. Скачать клиент: <https://ngrok.com/download> → Windows zip → распаковать,
   например, в `C:\Tools\ngrok`.
3. В терминале выполнить (authtoken из дашборда ngrok):
   ```powershell
   C:\Tools\ngrok\ngrok.exe config add-authtoken <ВАШ_ТОКЕН>
   ```

### Шаг 2. Запустить API и туннель

В **первом** окне PowerShell:

```powershell
cd C:\Users\alina\rental_chatbot
.\.venv\Scripts\Activate.ps1
uvicorn app.api.main:app --host 0.0.0.0 --port 8000
```

Во **втором** окне:

```powershell
C:\Tools\ngrok\ngrok.exe http 8000
```

В выводе будет строка вида:
```
Forwarding   https://abcd-12-34-56-78.ngrok-free.app -> http://localhost:8000
```

Скопируйте URL — это ваш публичный HTTPS-адрес. Назовём его `<NGROK_URL>`.

### Шаг 3. Положить miniapp/index.html в тот же домен

Удобнее всего отдавать `miniapp/index.html` тем же FastAPI:

Откройте `app/api/main.py` и добавьте в конец:

```python
from fastapi.staticfiles import StaticFiles
import pathlib

MINIAPP_DIR = pathlib.Path(__file__).resolve().parents[2] / "miniapp"
if MINIAPP_DIR.exists():
    app.mount("/miniapp", StaticFiles(directory=str(MINIAPP_DIR), html=True), name="miniapp")
```

После перезапуска uvicorn по адресу `<NGROK_URL>/miniapp/` будет открываться
ваш Mini App.

### Шаг 4. Создать VK Mini App

1. Перейти: <https://vk.com/editapp?act=create>.
2. **Тип приложения**: Web-приложение / Mini App.
3. Название — любое (например, «АРМ Аренда»).
4. Сохранить → перейти в раздел **«Настройки»**.
5. Найти и заполнить:
   - **Адрес приложения (HTTPS)**: `<NGROK_URL>/miniapp/`
   - **Адрес приложения для мобильных устройств**: тот же.
6. На той же странице скопировать:
   - **ID приложения** → пойдёт в `.env` как `VK_APP_ID`.
   - **Защищённый ключ** (Secure key) → в `.env` как `VK_APP_SECURE_KEY`.

### Шаг 5. Прописать ключи в .env

```env
VK_APP_ID=1234567
VK_APP_SECURE_KEY=wvl68m4dR1UpLrVRliXXXXXXXXXXXXXX
ADMIN_VK_IDS=123456789   # ваш VK ID, и/или ID коллег-админов
```

Перезапустить API (`Ctrl+C` → `uvicorn ...`).

### Шаг 6. Открыть Mini App

В VK на любой странице приложения нажмите «Запустить». Откроется в фрейме.
При первом запуске вы увидите экран загрузки и через секунду — дашборд.

Если приложение ругается `Пользователь не в списке администраторов` — проверьте
свой VK ID в `ADMIN_VK_IDS`.

> ngrok-туннель бесплатной версии живёт пока не закроете окно ngrok, а URL
> при каждом перезапуске **разный**. После перезапуска нужно обновить адрес
> приложения в настройках VK.

---

## Сценарий 2: Прод. развёртывание

Для постоянной работы нужно: публичный HTTPS-домен с устойчивым URL,
работающий 24/7, отдельные сервисы для бота и API.

### Вариант 2.1 — один VPS (рекомендую для прода)

Например, Selectel/REG/Timeweb, VPS от 200₽/мес. Linux Ubuntu 22.

1. Подключить домен и получить SSL-сертификат через Let's Encrypt (5 минут
   через `certbot`).
2. Развернуть проект:
   ```bash
   git clone <repo> /srv/rental_chatbot
   cd /srv/rental_chatbot
   python3 -m venv .venv
   .venv/bin/pip install -r requirements.txt
   ```
3. Поднять PostgreSQL (см. основной README).
4. Сделать systemd-юниты для бота и API (см. основной README раздел
   «Запуск в продакшен»).
5. Настроить nginx как reverse-proxy:
   ```nginx
   server {
       listen 443 ssl http2;
       server_name api.example.ru;
       ssl_certificate /etc/letsencrypt/live/api.example.ru/fullchain.pem;
       ssl_certificate_key /etc/letsencrypt/live/api.example.ru/privkey.pem;

       location /api/ { proxy_pass http://127.0.0.1:8000; }
       location /miniapp/ {
           alias /srv/rental_chatbot/miniapp/;
           try_files $uri $uri/ /miniapp/index.html;
       }
   }
   ```
6. В настройках VK Mini App указать:
   - HTTPS адрес: `https://api.example.ru/miniapp/`.

### Вариант 2.2 — фронт и бэк на разных хостингах (бесплатно)

**Фронтенд (статика)** — GitHub Pages или Vercel:
1. Создайте репозиторий на GitHub, положите туда `miniapp/index.html` (можно
   на корень). В файле перед `<script>` добавьте:
   ```html
   <script>window.__API_BASE__ = "https://your-api.onrender.com";</script>
   ```
2. В GitHub → Settings → Pages → выбрать ветку и `/root`. Получите URL вида
   `https://username.github.io/rental-miniapp/`.

**Backend** — Render.com / Railway.app (бесплатные тарифы):
1. Создать новый Web Service из вашего репозитория с `app/`.
2. Build command:
   ```
   pip install -r requirements.txt
   ```
3. Start command:
   ```
   uvicorn app.api.main:app --host 0.0.0.0 --port $PORT
   ```
4. Переменные окружения — те же что в `.env`, плюс пустить PostgreSQL (Render
   даёт бесплатный Postgres add-on).
5. Получите HTTPS-URL вида `https://your-api.onrender.com`.

В CORS-конфигурации backend (`app/api/main.py`) добавить ваш фронт-домен:

```python
app.add_middleware(
    CORSMiddleware,
    allow_origins=["https://username.github.io"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
```

В настройках VK Mini App указать:
- HTTPS адрес: `https://username.github.io/rental-miniapp/`.

> Бот (`app.bot.main`) по-прежнему должен где-то работать постоянно. Render
> поддерживает «Background workers», Railway — обычные сервисы. Либо
> бот может работать на вашем компьютере / Raspberry Pi — длительный URL
> ему не нужен (он использует Long Poll сам).

---

## Что нужно в `.env`

Дополните существующий файл следующими переменными:

```env
# === VK Mini App ===
VK_APP_ID=1234567
VK_APP_SECURE_KEY=wvl68m4dR1UpLrVRli...
```

Без этих переменных бэкенд не сможет проверить подпись и эндпоинт
`POST /api/auth/vk` будет возвращать 500.

---

## Как протестировать локально без ngrok

Можно открыть `miniapp/index.html` напрямую и подставить тестовые launch-
параметры (для отладки UI без VK):

```
file:///C:/.../miniapp/index.html?vk_user_id=123&vk_app_id=12345...&sign=xxx
```

Но `sign` нужно сгенерировать руками с правильным secure_key. Проще
протестировать через ngrok — займёт те же 5 минут.

---

## Безопасность

- `VK_APP_SECURE_KEY` — секрет, эквивалентный паролю приложения. **Не**
  коммитьте в git, **не** показывайте в скриншотах. Утечка позволит
  посторонним выдавать себя за ваших пользователей.
- На бэкенде список разрешённых админов хранится в `ADMIN_VK_IDS`. Удалите
  оттуда уволенного сотрудника — он мгновенно потеряет доступ.
- JWT-токены, выданные через `POST /api/auth/vk`, валидны
  `JWT_EXPIRES_MIN` минут (по умолчанию 720, т.е. 12 часов). После истечения
  Mini App при следующем запуске сам пройдёт повторную авторизацию через
  VK Bridge.

---

## Что использовать когда

| Задача | Файл |
| --- | --- |
| Локальный админ-интерфейс на вашем компе | `dashboard.html` (логин/пароль) |
| Mini App внутри ВКонтакте | `miniapp/index.html` (VK Bridge) |

Оба используют один и тот же FastAPI бэкенд и одну БД. Можно использовать
параллельно.
