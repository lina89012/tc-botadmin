"""
Заполняет таблицу worker_schedules начальными данными.
Запуск: python seed_schedules.py
"""
import sys, os
sys.path.insert(0, os.path.dirname(__file__))

from datetime import time
from app.db.session import SessionLocal
from app.db.models import WorkerSchedule, WorkerType

SCHEDULES = [
    dict(
        worker_type=WorkerType.electric,
        shift_pattern="9-18",
        daily_start=time(9, 0),
        daily_end=time(18, 0),
        base_hours_critical=2,
        base_hours_high=8,
        base_hours_medium=24,
        base_hours_low=72,
        load_factor_hours=2.0,
        is_active=True,
    ),
    dict(
        worker_type=WorkerType.plumbing,
        shift_pattern="9-18",
        daily_start=time(9, 0),
        daily_end=time(18, 0),
        base_hours_critical=2,
        base_hours_high=8,
        base_hours_medium=24,
        base_hours_low=72,
        load_factor_hours=2.0,
        is_active=True,
    ),
    dict(
        worker_type=WorkerType.ventilation,
        shift_pattern="9-18",
        daily_start=time(9, 0),
        daily_end=time(18, 0),
        base_hours_critical=4,
        base_hours_high=24,
        base_hours_medium=48,
        base_hours_low=96,
        load_factor_hours=3.0,
        is_active=True,
    ),
    dict(
        worker_type=WorkerType.handyman,
        shift_pattern="9-18",
        daily_start=time(9, 0),
        daily_end=time(18, 0),
        base_hours_critical=4,
        base_hours_high=24,
        base_hours_medium=72,
        base_hours_low=168,
        load_factor_hours=3.5,
        is_active=True,
    ),
]

with SessionLocal() as db:
    added = 0
    for s in SCHEDULES:
        exists = db.query(WorkerSchedule).filter_by(worker_type=s["worker_type"]).first()
        if exists:
            print(f"  Уже есть: {s['worker_type'].value}")
            continue
        db.add(WorkerSchedule(**s))
        added += 1
        print(f"  Добавлен: {s['worker_type'].value} ({s['shift_pattern']})")
    db.commit()
    print(f"\nГотово. Добавлено записей: {added}")
