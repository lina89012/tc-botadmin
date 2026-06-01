"""
Сброс зависшего состояния FSM для арендатора/пользователя.
Запуск: python reset_bot_state.py
"""
import sys
import os

# Добавляем корень проекта в path
sys.path.insert(0, os.path.dirname(__file__))

from app.db.session import SessionLocal
from app.db import models

def reset_all_states():
    with SessionLocal() as db:
        states = db.query(models.BotState).all()
        if not states:
            print("Нет зависших состояний.")
            return
        for s in states:
            print(f"  Сбрасываю vk_user_id={s.vk_user_id}: {s.state} → main_menu")
            s.state = "main_menu"
            s.data = {}
        db.commit()
        print(f"Сброшено состояний: {len(states)}")

def reset_one(vk_user_id: int):
    with SessionLocal() as db:
        row = db.get(models.BotState, vk_user_id)
        if row is None:
            print(f"Пользователь {vk_user_id} не найден.")
            return
        print(f"  Текущее состояние: {row.state}")
        row.state = "main_menu"
        row.data = {}
        db.commit()
        print(f"  Сброшено в main_menu ✓")

if __name__ == "__main__":
    if len(sys.argv) > 1:
        uid = int(sys.argv[1])
        print(f"Сбрасываю состояние для vk_user_id={uid}")
        reset_one(uid)
    else:
        print("Сбрасываю все зависшие состояния...")
        reset_all_states()
