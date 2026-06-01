from app.db.session import SessionLocal
from app.db import models
from app.api.security import hash_password

db = SessionLocal()
admin = db.query(models.Admin).filter_by(login="admin").first()

if admin:
    admin.password_hash = hash_password("admin123")
    db.commit()
    print("Пароль сброшен: admin / admin123")
else:
    db.add(models.Admin(
        login="admin",
        password_hash=hash_password("admin123"),
        name="Admin",
        role="dispatcher",
        is_active=True,
    ))
    db.commit()
    print("Администратор создан: admin / admin123")

db.close()
