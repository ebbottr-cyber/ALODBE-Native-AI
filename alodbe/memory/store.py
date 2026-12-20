"""ALODBE Memory: SQLite tabanlı kalıcı hafıza.

Konuşmalar, kaynaklı bilgiler, tercihler, dersler, beceriler, onaylar ve raporlar tek bir
SQLite dosyasında tutulur. Yeniden başlatmada her şey korunur.
"""
from __future__ import annotations

import json
import re
import sqlite3
import threading
import time
from contextlib import contextmanager
from pathlib import Path

SCHEMA_VERSION = 1
APPLICATION_ID = 0x414C4F44  # "ALOD"

SCHEMA = """
CREATE TABLE conversations (
    id INTEGER PRIMARY KEY, title TEXT NOT NULL, persona TEXT NOT NULL DEFAULT 'assistant',
    created_at REAL NOT NULL
);
CREATE TABLE messages (
    id INTEGER PRIMARY KEY, conversation_id INTEGER NOT NULL REFERENCES conversations(id),
    role TEXT NOT NULL CHECK (role IN ('user','assistant','system','tool')),
    content TEXT NOT NULL, created_at REAL NOT NULL, latency_ms INTEGER,
    feedback INTEGER CHECK (feedback IN (-1, 1)), feedback_note TEXT
);
CREATE INDEX messages_conversation ON messages(conversation_id, id);
CREATE TABLE facts (
    id INTEGER PRIMARY KEY, content TEXT NOT NULL, source TEXT NOT NULL,
    source_type TEXT NOT NULL CHECK (source_type IN ('user','conversation','web','academy')),
    confidence REAL NOT NULL DEFAULT 1.0, verified INTEGER NOT NULL DEFAULT 0,
    active INTEGER NOT NULL DEFAULT 1, created_at REAL NOT NULL, updated_at REAL NOT NULL
);
CREATE TABLE preferences (
    key TEXT PRIMARY KEY, value TEXT NOT NULL, source TEXT NOT NULL, updated_at REAL NOT NULL
);
CREATE TABLE lessons (
    id INTEGER PRIMARY KEY, kind TEXT NOT NULL CHECK (kind IN ('success','failure')),
    task TEXT NOT NULL, lesson TEXT NOT NULL, message_id INTEGER, created_at REAL NOT NULL
);
CREATE TABLE skills (
    id INTEGER PRIMARY KEY, name TEXT NOT NULL, version INTEGER NOT NULL, description TEXT NOT NULL,
    procedure TEXT NOT NULL, triggers TEXT NOT NULL, tests TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('draft','tested','failed','approved','active','retired')),
    evaluation TEXT, created_at REAL NOT NULL, updated_at REAL NOT NULL, UNIQUE(name, version)
);
CREATE TABLE learning_events (
    id INTEGER PRIMARY KEY, stage TEXT NOT NULL, subject TEXT NOT NULL, detail TEXT NOT NULL,
    created_at REAL NOT NULL
);
CREATE TABLE research_items (
    id INTEGER PRIMARY KEY, topic TEXT NOT NULL, content TEXT NOT NULL, source TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('collected','verified','rejected','stored')),
    note TEXT, fact_id INTEGER, created_at REAL NOT NULL, updated_at REAL NOT NULL
);
CREATE TABLE tasks (
    id INTEGER PRIMARY KEY, kind TEXT NOT NULL, input TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('running','done','failed','blocked')),
    plan TEXT, result TEXT, error TEXT, started_at REAL NOT NULL, finished_at REAL
);
CREATE TABLE approvals (
    id INTEGER PRIMARY KEY, action TEXT NOT NULL, tool TEXT NOT NULL, arguments TEXT NOT NULL,
    reason TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('pending','approved','denied','executed','failed')),
    result TEXT, created_at REAL NOT NULL, decided_at REAL
);
CREATE TABLE guardian_events (
    id INTEGER PRIMARY KEY, kind TEXT NOT NULL, detail TEXT NOT NULL, created_at REAL NOT NULL
);
CREATE TABLE evaluations (
    id INTEGER PRIMARY KEY, model TEXT NOT NULL, kind TEXT NOT NULL, summary TEXT NOT NULL,
    created_at REAL NOT NULL
);
CREATE TABLE reports (
    id INTEGER PRIMARY KEY, day TEXT NOT NULL UNIQUE, content TEXT NOT NULL, created_at REAL NOT NULL
);
CREATE TABLE datasets (
    id INTEGER PRIMARY KEY, name TEXT NOT NULL, path TEXT NOT NULL, train_rows INTEGER NOT NULL,
    holdout_rows INTEGER NOT NULL, sha256 TEXT NOT NULL, created_at REAL NOT NULL
);
CREATE TABLE maintenance (key TEXT PRIMARY KEY, value TEXT NOT NULL);
"""

FTS_SCHEMA = """
CREATE VIRTUAL TABLE facts_fts USING fts5(content, source, content='facts', content_rowid='id',
                                          tokenize='unicode61 remove_diacritics 2');
CREATE TRIGGER facts_ai AFTER INSERT ON facts BEGIN
    INSERT INTO facts_fts(rowid, content, source) VALUES (new.id, new.content, new.source);
END;
CREATE TRIGGER facts_au AFTER UPDATE OF content, source ON facts BEGIN
    INSERT INTO facts_fts(facts_fts, rowid, content, source) VALUES ('delete', old.id, old.content, old.source);
    INSERT INTO facts_fts(rowid, content, source) VALUES (new.id, new.content, new.source);
END;
"""

WORD = re.compile(r"\w+", re.UNICODE)
STOPWORDS = {"ve", "ile", "bir", "bu", "şu", "da", "de", "mi", "mı", "mu", "mü", "ne", "için", "gibi",
             "çok", "daha", "ben", "sen", "o", "biz", "siz", "onlar", "nedir", "nasıl", "neden", "the", "a"}


def now() -> float:
    return time.time()


class Memory:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._db = sqlite3.connect(self.path, check_same_thread=False, timeout=30, isolation_level=None)
        self._db.row_factory = sqlite3.Row
        self._db.execute("PRAGMA journal_mode=WAL")
        self._db.execute("PRAGMA foreign_keys=ON")
        self._db.execute("PRAGMA busy_timeout=30000")
        self.fts = False
        self._migrate()

    # -- altyapı -----------------------------------------------------------------
    def _migrate(self):
        with self._lock:
            app_id = self._db.execute("PRAGMA application_id").fetchone()[0]
            version = self._db.execute("PRAGMA user_version").fetchone()[0]
            tables = self._db.execute("SELECT count(*) FROM sqlite_master WHERE type='table'").fetchone()[0]
            if version == 0 and tables == 0:
                self._db.executescript("BEGIN;" + SCHEMA + f"PRAGMA application_id={APPLICATION_ID};"
                                       f"PRAGMA user_version={SCHEMA_VERSION};COMMIT;")
                try:  # FTS5 yoksa arama LIKE ile çalışır.
                    self._db.executescript("BEGIN;" + FTS_SCHEMA + "COMMIT;")
                except sqlite3.OperationalError:
                    if self._db.in_transaction:
                        self._db.execute("ROLLBACK")
            elif app_id != APPLICATION_ID:
                raise RuntimeError(f"{self.path} bir ALODBE veritabanı değil")
            elif version > SCHEMA_VERSION:
                raise RuntimeError(f"Veritabanı şeması ({version}) bu sürümden yeni ({SCHEMA_VERSION})")
            self.fts = bool(self._db.execute(
                "SELECT 1 FROM sqlite_master WHERE name='facts_fts'").fetchone())

    @contextmanager
    def transaction(self):
        with self._lock:
            self._db.execute("BEGIN IMMEDIATE")
            try:
                yield self._db
            except BaseException:
                self._db.execute("ROLLBACK")
                raise
            else:
                self._db.execute("COMMIT")

    def query(self, sql: str, params=()) -> list[dict]:
        with self._lock:
            return [dict(row) for row in self._db.execute(sql, params).fetchall()]

    def one(self, sql: str, params=()) -> dict | None:
        rows = self.query(sql, params)
        return rows[0] if rows else None

    def execute(self, sql: str, params=()) -> int:
        with self.transaction() as db:
            return db.execute(sql, params).lastrowid

    def integrity(self) -> str:
        return self.one("PRAGMA quick_check")["quick_check"]

    def backup_to(self, target: Path):
        target.parent.mkdir(parents=True, exist_ok=True)
        with self._lock:
            out = sqlite3.connect(target)
            try:
                self._db.backup(out)
            finally:
                out.close()

    def close(self):
        with self._lock:
            self._db.close()

    # -- konuşmalar ----------------------------------------------------------------
    def new_conversation(self, title: str, persona: str = "assistant") -> int:
        return self.execute("INSERT INTO conversations(title, persona, created_at) VALUES (?,?,?)",
                            (title[:120] or "Sohbet", persona, now()))

    def add_message(self, conversation_id: int, role: str, content: str, latency_ms: int | None = None) -> int:
        return self.execute(
            "INSERT INTO messages(conversation_id, role, content, created_at, latency_ms) VALUES (?,?,?,?,?)",
            (conversation_id, role, content, now(), latency_ms))

    def history(self, conversation_id: int, limit: int = 12) -> list[dict]:
        rows = self.query("SELECT id, role, content, created_at, feedback FROM messages "
                          "WHERE conversation_id=? ORDER BY id DESC LIMIT ?", (conversation_id, limit))
        return list(reversed(rows))

    def conversations(self, limit: int = 50) -> list[dict]:
        return self.query("SELECT c.id, c.title, c.persona, c.created_at, count(m.id) AS messages "
                          "FROM conversations c LEFT JOIN messages m ON m.conversation_id=c.id "
                          "GROUP BY c.id ORDER BY c.id DESC LIMIT ?", (limit,))

    def message(self, message_id: int) -> dict | None:
        return self.one("SELECT * FROM messages WHERE id=?", (message_id,))

    def set_feedback(self, message_id: int, value: int, note: str = ""):
        with self.transaction() as db:
            changed = db.execute("UPDATE messages SET feedback=?, feedback_note=? WHERE id=? AND role='assistant'",
                                 (value, note[:500], message_id)).rowcount
        if not changed:
            raise KeyError("Asistan mesajı bulunamadı")

    # -- bilgiler ------------------------------------------------------------------
    def add_fact(self, content: str, source: str, source_type: str = "user", confidence: float = 1.0,
                 verified: bool = False) -> int:
        content, source = content.strip(), source.strip()
        if not content:
            raise ValueError("Bilgi boş olamaz")
        if not source:
            raise ValueError("Her bilginin bir kaynağı olmalı")
        existing = self.one("SELECT id FROM facts WHERE active=1 AND lower(content)=lower(?)", (content,))
        if existing:
            return existing["id"]
        t = now()
        return self.execute(
            "INSERT INTO facts(content, source, source_type, confidence, verified, created_at, updated_at) "
            "VALUES (?,?,?,?,?,?,?)", (content[:4000], source[:500], source_type, confidence, int(verified), t, t))

    def deactivate_fact(self, fact_id: int) -> bool:
        with self.transaction() as db:
            return db.execute("UPDATE facts SET active=0, updated_at=? WHERE id=? AND active=1",
                              (now(), fact_id)).rowcount > 0

    def facts(self, limit: int = 100) -> list[dict]:
        return self.query("SELECT * FROM facts WHERE active=1 ORDER BY id DESC LIMIT ?", (limit,))

    @staticmethod
    def keywords(text: str) -> list[str]:
        words = [w.lower() for w in WORD.findall(text)]
        return [w for w in dict.fromkeys(words) if len(w) > 1 and w not in STOPWORDS][:12]

    def search(self, text: str, limit: int = 5) -> list[dict]:
        words = self.keywords(text)
        if not words:
            return []
        if self.fts:
            match = " OR ".join('"' + w.replace('"', '') + '"*' for w in words)
            try:
                return self.query(
                    "SELECT f.* FROM facts_fts JOIN facts f ON f.id=facts_fts.rowid "
                    "WHERE facts_fts MATCH ? AND f.active=1 ORDER BY bm25(facts_fts) LIMIT ?", (match, limit))
            except sqlite3.OperationalError:
                pass
        clauses = " OR ".join("lower(content) LIKE ?" for _ in words)
        return self.query(f"SELECT * FROM facts WHERE active=1 AND ({clauses}) ORDER BY id DESC LIMIT ?",
                          [f"%{w}%" for w in words] + [limit])

    # -- tercihler -----------------------------------------------------------------
    def set_preference(self, key: str, value: str, source: str):
        key = key.strip().lower()[:80]
        if not key or not value.strip():
            raise ValueError("Tercih anahtarı ve değeri boş olamaz")
        self.execute("INSERT INTO preferences(key, value, source, updated_at) VALUES (?,?,?,?) "
                     "ON CONFLICT(key) DO UPDATE SET value=excluded.value, source=excluded.source, "
                     "updated_at=excluded.updated_at", (key, value.strip()[:500], source[:200], now()))

    def preferences(self) -> dict[str, str]:
        return {row["key"]: row["value"] for row in self.query("SELECT key, value FROM preferences ORDER BY key")}

    def preference_rows(self) -> list[dict]:
        return self.query("SELECT * FROM preferences ORDER BY key")

    # -- günlükler -----------------------------------------------------------------
    def add_lesson(self, kind: str, task: str, lesson: str, message_id: int | None = None) -> int:
        return self.execute("INSERT INTO lessons(kind, task, lesson, message_id, created_at) VALUES (?,?,?,?,?)",
                            (kind, task[:500], lesson[:1000], message_id, now()))

    def lessons(self, limit: int = 50) -> list[dict]:
        return self.query("SELECT * FROM lessons ORDER BY id DESC LIMIT ?", (limit,))

    def event(self, stage: str, subject: str, detail: str | dict = "") -> int:
        if not isinstance(detail, str):
            detail = json.dumps(detail, ensure_ascii=False)
        return self.execute("INSERT INTO learning_events(stage, subject, detail, created_at) VALUES (?,?,?,?)",
                            (stage, subject[:200], detail[:2000], now()))

    def events(self, limit: int = 100) -> list[dict]:
        return self.query("SELECT * FROM learning_events ORDER BY id DESC LIMIT ?", (limit,))

    def guardian_event(self, kind: str, detail: str):
        self.execute("INSERT INTO guardian_events(kind, detail, created_at) VALUES (?,?,?)",
                     (kind, detail[:1000], now()))

    def guardian_events(self, limit: int = 50) -> list[dict]:
        return self.query("SELECT * FROM guardian_events ORDER BY id DESC LIMIT ?", (limit,))

    def get_maintenance(self, key: str) -> str | None:
        row = self.one("SELECT value FROM maintenance WHERE key=?", (key,))
        return row["value"] if row else None

    def set_maintenance(self, key: str, value: str):
        self.execute("INSERT INTO maintenance(key, value) VALUES (?,?) "
                     "ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key, value))

    def counts(self) -> dict[str, int]:
        tables = ("conversations", "messages", "facts", "preferences", "lessons", "skills",
                  "research_items", "tasks", "approvals")
        return {t: self.one(f"SELECT count(*) AS n FROM {t}")["n"] for t in tables}
