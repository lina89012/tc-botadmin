from app.db.session import engine
from sqlalchemy import text

try:
    with engine.connect() as c:
        result = c.execute(text('SELECT 1')).scalar()
        print("БД подключена, результат:", result)
except Exception as e:
    print("Ошибка подключения к БД:", e)
