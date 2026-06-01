"""
FastAPI приложение для АРМ администратора.
Запуск:
    uvicorn app.api.main:app --reload --host 0.0.0.0 --port 8000
"""
import pathlib

from fastapi import FastAPI, Depends, HTTPException, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.security import OAuth2PasswordRequestForm
from fastapi.staticfiles import StaticFiles
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.db import models
from app.db.init_db import init_db
from app.api.security import verify_password, create_access_token, get_current_admin
from app.api import schemas
from app.api.reports import router as reports_router
from app.api.vk_silent_auth import router as vk_silent_router
from app.api.vk_auth import router as vk_auth_router
from app.api.status_routes import router as status_router
from app.api.routers.system import router as system_router
from app.services.escalator import start_scheduler, stop_scheduler
from app.services.schedule_reminder import start_reminder_scheduler, stop_reminder_scheduler


# --- Создание приложения ---

app = FastAPI(title="Rental Bot API", version="0.3.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["ngrok-skip-browser-warning"],
)

@app.middleware("http")
async def add_ngrok_bypass(request, call_next):
    response = await call_next(request)
    response.headers["ngrok-skip-browser-warning"] = "true"
    return response

# --- Подключение роутеров ---

app.include_router(vk_auth_router)
app.include_router(status_router)
app.include_router(system_router)
app.include_router(reports_router)
app.include_router(vk_silent_router)

# --- Статические файлы Mini App ---

MINIAPP_DIR = pathlib.Path(__file__).resolve().parents[2] / "miniapp"
if MINIAPP_DIR.exists():
    app.mount("/miniapp", StaticFiles(directory=str(MINIAPP_DIR), html=True), name="miniapp")

# --- Дашборд администратора ---

DASHBOARD_FILE = pathlib.Path(__file__).resolve().parents[2] / "dashboard.html"


@app.get("/dashboard", include_in_schema=False)
def serve_dashboard():
    """Отдаёт HTML-дашборд администратора."""
    from fastapi.responses import FileResponse
    return FileResponse(str(DASHBOARD_FILE))


# --- Жизненный цикл приложения ---

@app.on_event("startup")
def _on_startup() -> None:
    """Инициализация БД и запуск фоновых планировщиков при старте."""
    init_db()
    start_scheduler()
    start_reminder_scheduler()


@app.on_event("shutdown")
def _on_shutdown() -> None:
    """Остановка фоновых планировщиков при завершении."""
    stop_scheduler()
    stop_reminder_scheduler()


# ------------ AUTH ------------

@app.post("/api/auth/login", response_model=schemas.Token)
def login(
    form: OAuth2PasswordRequestForm = Depends(),
    db: Session = Depends(get_db),
):
    """Авторизация администратора по логину и паролю, выдача JWT."""
    admin = db.query(models.Admin).filter_by(login=form.username, is_active=True).first()
    if admin is None or not verify_password(form.password, admin.password_hash):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Неверный логин или пароль")
    return schemas.Token(access_token=create_access_token(admin.login))


# ------------ CONTRACTS ------------

@app.get("/api/contracts", response_model=list[schemas.ContractOut])
def list_contracts(
    db: Session = Depends(get_db),
    _admin: models.Admin = Depends(get_current_admin),
):
    """Список всех договоров аренды."""
    return db.query(models.RentalContract).order_by(models.RentalContract.id.desc()).all()


@app.post("/api/contracts", response_model=schemas.ContractOut)
def create_contract(
    payload: schemas.ContractIn,
    db: Session = Depends(get_db),
    _admin: models.Admin = Depends(get_current_admin),
):
    """Создать новый договор аренды."""
    if db.query(models.RentalContract).filter_by(number=payload.number).first():
        raise HTTPException(400, "Договор с таким номером уже существует")
    c = models.RentalContract(**payload.model_dump())
    db.add(c)
    db.commit()
    db.refresh(c)
    return c


@app.patch("/api/contracts/{contract_id}", response_model=schemas.ContractOut)
def update_contract(
    contract_id: int,
    payload: schemas.ContractPatch,
    db: Session = Depends(get_db),
    _admin: models.Admin = Depends(get_current_admin),
):
    """Частичное обновление договора аренды."""
    c = db.get(models.RentalContract, contract_id)
    if c is None:
        raise HTTPException(404, "Договор не найден")
    data = payload.model_dump(exclude_unset=True)
    if "number" in data and data["number"] != c.number:
        if db.query(models.RentalContract).filter_by(number=data["number"]).first():
            raise HTTPException(400, "Договор с таким номером уже существует")
    for k, v in data.items():
        setattr(c, k, v)
    db.commit()
    db.refresh(c)
    return c


# ------------ REQUESTS ------------

@app.get("/api/requests/import-export", response_model=list[schemas.ImpExOut])
def list_impex(
    db: Session = Depends(get_db),
    _admin: models.Admin = Depends(get_current_admin),
):
    """Список заявок на ввоз/вывоз."""
    rows = db.query(models.ImportExportRequest).order_by(models.ImportExportRequest.id.desc()).all()
    result = []
    for r in rows:
        d = {c.name: getattr(r, c.name) for c in r.__table__.columns}
        d['direction'] = r.direction.value if hasattr(r.direction, 'value') else str(r.direction)
        d['status']    = r.status.value    if hasattr(r.status,    'value') else str(r.status)
        try:
            d['contract_number'] = r.tenant.contract.number
        except Exception:
            d['contract_number'] = ''
        result.append(d)
    return result


@app.get("/api/requests/work", response_model=list[schemas.WorkOut])
def list_work(
    db: Session = Depends(get_db),
    _admin: models.Admin = Depends(get_current_admin),
):
    """Список технических заявок и заявок на ремонтно-монтажные работы."""
    rows = db.query(models.WorkRequest).order_by(models.WorkRequest.id.desc()).all()
    result = []
    for r in rows:
        d = {c.name: getattr(r, c.name) for c in r.__table__.columns}
        d['status']   = r.status.value   if hasattr(r.status,   'value') else str(r.status)
        d['category'] = r.category.value if hasattr(r.category, 'value') else str(r.category)
        try:
            d['contract_number'] = r.tenant.contract.number
        except Exception:
            d['contract_number'] = ''
        result.append(d)
    return result


@app.post("/api/requests/import-export", response_model=schemas.ImpExOut)
def create_impex(
    payload: schemas.ImpExIn,
    db: Session = Depends(get_db),
    _admin: models.Admin = Depends(get_current_admin),
):
    """Ручное создание заявки на ввоз/вывоз (в т.ч. задним числом)."""
    tenant = db.query(models.Tenant).filter_by(contract_id=payload.contract_id).first()
    if tenant is None:
        raise HTTPException(404, "Арендатор по данному договору не найден в системе")
    try:
        direction = models.MoveDirection(payload.direction)
    except ValueError:
        raise HTTPException(400, f"Недопустимое значение direction: {payload.direction}")
    try:
        gate = models.Gate(payload.gate)
    except ValueError:
        raise HTTPException(400, f"Недопустимое значение gate: {payload.gate}")
    try:
        req_status = models.RequestStatus(payload.status or "new")
    except ValueError:
        req_status = models.RequestStatus.new

    from datetime import datetime as _dt
    ts = payload.created_at or _dt.utcnow()

    req = models.ImportExportRequest(
        tenant_id=tenant.id,
        direction=direction,
        car_info=payload.car_info,
        planned_date=payload.planned_date,
        planned_date_end=payload.planned_date_end,
        gate=gate,
        valid_days=payload.valid_days,
        responsible_name=payload.responsible_name,
        responsible_phone=payload.responsible_phone,
        cargo=payload.cargo,
        status=req_status,
        priority=models.Priority.medium,
        created_at=ts,
    )
    db.add(req)
    db.commit()
    db.refresh(req)
    return req


@app.post("/api/requests/work", response_model=schemas.WorkOut)
def create_work(
    payload: schemas.WorkIn,
    db: Session = Depends(get_db),
    _admin: models.Admin = Depends(get_current_admin),
):
    """Ручное создание технической заявки / наряд-допуска (в т.ч. задним числом)."""
    tenant = db.query(models.Tenant).filter_by(contract_id=payload.contract_id).first()
    if tenant is None:
        raise HTTPException(404, "Арендатор по данному договору не найден в системе")
    try:
        category = models.RequestCategory(payload.category or "technical")
    except ValueError:
        category = models.RequestCategory.technical
    try:
        req_status = models.RequestStatus(payload.status or "new")
    except ValueError:
        req_status = models.RequestStatus.new

    from datetime import datetime as _dt
    ts = payload.created_at or _dt.utcnow()

    req = models.WorkRequest(
        tenant_id=tenant.id,
        category=category,
        description=payload.description,
        preferred_date=payload.preferred_date,
        work_time_from=payload.work_time_from,
        work_time_to=payload.work_time_to,
        status=req_status,
        priority=models.Priority.medium,
        created_at=ts,
    )
    db.add(req)
    db.commit()
    db.refresh(req)
    return req




@app.delete("/api/requests/import-export/{req_id}", status_code=204)
def delete_impex(
    req_id: int,
    db: Session = Depends(get_db),
    _admin: models.Admin = Depends(get_current_admin),
):
    req = db.get(models.ImportExportRequest, req_id)
    if req is None:
        raise HTTPException(404, "Zayavka ne naydena")
    db.delete(req)
    db.commit()


@app.delete("/api/requests/work/{req_id}", status_code=204)
def delete_work(
    req_id: int,
    db: Session = Depends(get_db),
    _admin: models.Admin = Depends(get_current_admin),
):
    req = db.get(models.WorkRequest, req_id)
    if req is None:
        raise HTTPException(404, "Zayavka ne naydena")
    db.delete(req)
    db.commit()


@app.delete("/api/requests/pass/{req_id}", status_code=204)
def delete_pass(
    req_id: int,
    db: Session = Depends(get_db),
    _admin: models.Admin = Depends(get_current_admin),
):
    req = db.get(models.PassRequest, req_id)
    if req is None:
        raise HTTPException(404, "Zayavka ne naydena")
    db.delete(req)
    db.commit()

@app.get("/api/requests/pass", response_model=list[schemas.PassOut])
def list_pass(
    db: Session = Depends(get_db),
    _admin: models.Admin = Depends(get_current_admin),
):
    """Список заявлений на пропуск."""
    rows = db.query(models.PassRequest).order_by(models.PassRequest.id.desc()).all()
    result = []
    for r in rows:
        d = {c.name: getattr(r, c.name) for c in r.__table__.columns}
        d['status'] = r.status.value if hasattr(r.status, 'value') else str(r.status)
        try:
            d['contract_number'] = r.tenant.contract.number
        except Exception:
            d['contract_number'] = ''
        result.append(d)
    return result


# ------------ MESSAGES ------------

@app.get("/api/messages", response_model=list[schemas.AdminMessageOut])
def list_messages(
    db: Session = Depends(get_db),
    _admin: models.Admin = Depends(get_current_admin),
):
    """Список свободных сообщений от арендаторов администратору."""
    return db.query(models.AdminMessage).order_by(models.AdminMessage.id.desc()).all()


@app.post("/api/messages/{msg_id}/handled", response_model=schemas.AdminMessageOut)
def mark_message_handled(
    msg_id: int,
    db: Session = Depends(get_db),
    _admin: models.Admin = Depends(get_current_admin),
):
    """Отметить сообщение как обработанное."""
    m = db.get(models.AdminMessage, msg_id)
    if m is None:
        raise HTTPException(404, "Не найдено")
    m.is_handled = True
    db.commit()
    db.refresh(m)
    return m


# ------------ HEALTH ------------

@app.get("/api/health")
def health():
    """Proverka dostupnosti API."""
    return {"status": "ok"}


@app.get("/healthz", tags=["system"])
def healthz():
    """Prostoy health-check dlya monitoringa."""
    return {"status": "ok"}
