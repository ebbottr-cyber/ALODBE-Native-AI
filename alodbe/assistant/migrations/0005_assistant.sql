-- V2.1.0: Türkçe kalite ve günlük yaşam. Yalnızca yeni tablolar.
CREATE TABLE IF NOT EXISTS assistant_reminders (id INTEGER PRIMARY KEY, text TEXT NOT NULL, due_at REAL NOT NULL, repeat TEXT,
  status TEXT NOT NULL DEFAULT 'bekliyor', created_at REAL NOT NULL, notified_at REAL);
CREATE INDEX IF NOT EXISTS assistant_reminders_due ON assistant_reminders(status, due_at);
CREATE TABLE IF NOT EXISTS assistant_items (id INTEGER PRIMARY KEY, list TEXT NOT NULL, text TEXT NOT NULL, done INTEGER NOT NULL DEFAULT 0,
  created_at REAL NOT NULL, done_at REAL);
CREATE TABLE IF NOT EXISTS assistant_money (id INTEGER PRIMARY KEY, kind TEXT NOT NULL, amount REAL NOT NULL CHECK(amount > 0), category TEXT NOT NULL,
  note TEXT NOT NULL DEFAULT '', day TEXT NOT NULL, created_at REAL NOT NULL);
CREATE INDEX IF NOT EXISTS assistant_money_day ON assistant_money(day);
CREATE TABLE IF NOT EXISTS assistant_spelling (wrong TEXT PRIMARY KEY, right TEXT NOT NULL, created_at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS assistant_language (day TEXT NOT NULL, code TEXT NOT NULL, n INTEGER NOT NULL, PRIMARY KEY(day, code));
-- Kendi kendine eğitim: her denemenin kanıtı ve sınanmış dersler.
CREATE TABLE IF NOT EXISTS assistant_practice (id INTEGER PRIMARY KEY, at REAL NOT NULL, source TEXT NOT NULL, area TEXT NOT NULL, question_id TEXT NOT NULL,
  question TEXT NOT NULL, answer TEXT NOT NULL, first_ok INTEGER NOT NULL, final_ok INTEGER NOT NULL, language_issues INTEGER NOT NULL, lesson_id INTEGER,
  detail TEXT NOT NULL DEFAULT '', model TEXT);
CREATE INDEX IF NOT EXISTS assistant_practice_question ON assistant_practice(question_id, id);
CREATE TABLE IF NOT EXISTS assistant_lessons (id INTEGER PRIMARY KEY, area TEXT NOT NULL, question_id TEXT NOT NULL, title TEXT NOT NULL, chunk TEXT NOT NULL,
  triggers TEXT NOT NULL, status TEXT NOT NULL CHECK (status IN ('etkin','reddedildi','kapali')), evidence TEXT NOT NULL, created_at REAL NOT NULL);
