"""
Pydantic-схемы для API.
"""
from datetime import datetime
from typing import Optional
from pydantic import BaseModel


class Token(BaseModel):
    access_token: str
    token_type: str = "bearer"


class ContractIn(BaseModel):
    number: str
    tenant_name: str
    outlet: Optional[str] = None
    phone: Optional[str] = None
    outlet_category: Optional[str] = "regular"
    area_sqm: Optional[int] = None
    tech_service_included: Optional[bool] = False
    can_load_anytime: Optional[bool] = False


class ContractPatch(BaseModel):
    """Все поля опциональные — для частичного обновления через PATCH."""
    number: Optional[str] = None
    tenant_name: Optional[str] = None
    outlet: Optional[str] = None
    phone: Optional[str] = None
    outlet_category: Optional[str] = None
    area_sqm: Optional[int] = None
    tech_service_included: Optional[bool] = None
    can_load_anytime: Optional[bool] = None
    is_active: Optional[bool] = None


class ContractOut(ContractIn):
    id: int
    is_active: bool
    created_at: datetime

    class Config:
        from_attributes = True


class ImpExOut(BaseModel):
    id: int
    tenant_id: int
    contract_number: str = ""
    direction: str
    car_info: str
    planned_date: datetime
    responsible_name: str
    responsible_phone: Optional[str]
    cargo: str
    status: str
    created_at: datetime

    class Config:
        from_attributes = True


class WorkOut(BaseModel):
    id: int
    tenant_id: int
    contract_number: str = ""
    # predicted_work_type — строковое значение WorkerType, может отсутствовать
    # если ML не смог классифицировать заявку
    predicted_work_type: Optional[str] = None
    confirmed_work_type: Optional[str] = None
    description: str
    preferred_date: Optional[datetime] = None
    status: str
    created_at: datetime

    class Config:
        from_attributes = True


class PassOut(BaseModel):
    id: int
    tenant_id: int
    contract_number: str = ""
    applicant_name: str
    outlet: Optional[str]
    employee_full_name: str
    employee_phone: str
    rendered_text: Optional[str]
    status: str
    created_at: datetime

    class Config:
        from_attributes = True


class ImpExIn(BaseModel):
    """Ручное создание заявки на ввоз/вывоз администратором (в т.ч. задним числом)."""
    contract_id: int
    direction: str                          # inbound / outbound / both
    car_info: str
    planned_date: datetime                  # дата + время начала окна
    planned_date_end: Optional[datetime] = None   # время конца окна
    gate: str                               # dock1 / dock2 / stairs1 / ...
    valid_days: int = 1
    responsible_name: str
    responsible_phone: str
    cargo: str
    status: Optional[str] = "new"
    created_at: Optional[datetime] = None  # если указано -- backdating


class WorkIn(BaseModel):
    """Ручное создание технической заявки / наряд-допуска администратором."""
    contract_id: int
    category: Optional[str] = "technical"  # technical / repair_construction
    description: str
    preferred_date: Optional[datetime] = None
    work_time_from: Optional[str] = None   # HH:MM
    work_time_to: Optional[str] = None     # HH:MM
    status: Optional[str] = "new"
    created_at: Optional[datetime] = None  # если указано -- backdating


class AdminMessageOut(BaseModel):
    id: int
    tenant_id: int
    text: str
    is_handled: bool
    created_at: datetime

    class Config:
        from_attributes = True
