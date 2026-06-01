-- ============================================================
-- RENTAL BOT — seed-данные для PostgreSQL
-- Запустить ПОСЛЕ setup_postgres.sql:
--   psql -U rental -d rental_bot -f seed_postgres.sql
--
-- Вставляет:
--   • admin-аккаунт (login: admin, password: admin123)
--   • 4 демо-договора (regular / anchor / food / island)
--   • графики работы 5 типов техников
--   • запись system_state (режим normal)
-- ============================================================

-- Пароль admin123, хэш bcrypt
-- Сгенерирован: python -c "from passlib.context import CryptContext; print(CryptContext(['bcrypt']).hash('admin123'))"
INSERT INTO admins (login, password_hash, name, role, is_active)
VALUES (
  'admin',
  '$2b$12$EIXmL3GOXqFbZKLdBs8mou7pCRLjhVnqxcQBr9XfaAnpqp4lMCluG',
  'Admin',
  'dispatcher',
  TRUE
)
ON CONFLICT (login) DO NOTHING;

-- ============================================================
-- Демо-договоры
-- ============================================================
INSERT INTO rental_contracts
  (number, tenant_name, outlet, phone,
   outlet_category, area_sqm, tech_service_included, can_load_anytime, is_active)
VALUES
  -- Обычный арендатор с тех. обслуживанием, окно ввоза 22:00-10:00
  ('A-001/2025', 'ИП Иванов И.И.', 'ТТ № 12, павильон 5', '+7 900 000-00-01',
   'regular', 120, TRUE, FALSE, TRUE),

  -- Якорный арендатор (кинотеатр) — ввоз без ограничений по времени
  ('A-002/2025', 'ООО "СинемаПарк"', '3 этаж, кинотеатр', '+7 900 000-00-02',
   'anchor', 2500, TRUE, TRUE, TRUE),

  -- Фудкорт — общепит, тоже без ограничений
  ('A-003/2025', 'ООО "Бургеры и Ко"', 'Фудкорт, точка 4', '+7 900 000-00-03',
   'food', 85, TRUE, TRUE, TRUE),

  -- Остров без тех. обслуживания — не может подавать техзаявки
  ('A-004/2025', 'ИП Петрова А.С.', '1 этаж, остров № 3', '+7 900 000-00-04',
   'island', 24, FALSE, FALSE, TRUE)

ON CONFLICT (number) DO NOTHING;

-- ============================================================
-- Графики работы техников
-- ============================================================
INSERT INTO worker_schedules
  (worker_type, shift_pattern, daily_start, daily_end,
   base_hours_critical, base_hours_high, base_hours_medium, base_hours_low,
   load_factor_hours, is_active)
VALUES
  -- Электрик: 2/2, 08:00–20:00
  ('electric',    '2/2',  '08:00', '20:00', 2,  4,  8,  24,  3.5, TRUE),
  -- Сантехник: 5/2, 09:00–18:00
  ('plumbing',    '5/2',  '09:00', '18:00', 2,  6,  12, 48,  3.0, TRUE),
  -- Инженер ВКМ (вентиляция/кондиционирование): 5/2, 09:00–18:00
  ('ventilation', '5/2',  '09:00', '18:00', 3,  8,  24, 72,  4.0, TRUE),
  -- Лифтёр: 24/7
  ('elevator',    '24/7', '00:00', '23:59', 1,  4,  12, 48,  2.0, TRUE),
  -- Разнорабочий (repair_construction): 5/2, 09:00–18:00
  ('handyman',    '5/2',  '09:00', '18:00', 4,  12, 48, 168, 6.0, TRUE)

ON CONFLICT (worker_type) DO NOTHING;

-- ============================================================
-- Singleton системного состояния
-- ============================================================
INSERT INTO system_state (id, mode)
VALUES (1, 'normal')
ON CONFLICT (id) DO NOTHING;

-- ============================================================
-- Чаты техников (placeholder — заменить реальными peer_id из ВК)
-- ============================================================
-- vk_peer_id: для беседы ВКонтакте = 2000000000 + ID беседы
-- Пример: беседа #1 → peer_id = 2000000001
INSERT INTO technician_chats (worker_type, vk_peer_id, is_active)
VALUES
  ('electric',    2000000001, FALSE),  -- ⚠️ заменить реальным peer_id
  ('plumbing',    2000000002, FALSE),  -- ⚠️ заменить реальным peer_id
  ('ventilation', 2000000003, FALSE),  -- ⚠️ заменить реальным peer_id
  ('elevator',    2000000004, FALSE),  -- ⚠️ заменить реальным peer_id
  ('handyman',    2000000005, FALSE)   -- ⚠️ заменить реальным peer_id
ON CONFLICT (worker_type) DO NOTHING;

\echo ''
\echo '✅  Seed-данные загружены.'
\echo '    Логин: admin  |  Пароль: admin123'
\echo '    Договоры: A-001/2025 … A-004/2025'
\echo '    Чаты техников: is_active=FALSE — задайте реальные vk_peer_id и включите!'
\echo ''
