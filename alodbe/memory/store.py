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
from collections import OrderedDict
from contextlib import contextmanager
from pathlib import Path

SCHEMA_VERSION = 5
# V1.2.x -> V2.0.0 (Commerce Hunter): yalnızca yeni commerce_* tabloları.
MIGRATION_V4 = Path(__file__).parents[1] / "commerce" / "migrations" / "0004_commerce.sql"
# V2.0.0 -> V2.1.0: yalnızca yeni assistant_* tabloları.
MIGRATION_V5 = Path(__file__).parents[1] / "assistant" / "migrations" / "0005_assistant.sql"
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

# V1.0.001 -> V1.1.0: yalnızca ekleme yapar (ALTER TABLE ADD COLUMN, yeni tablolar); hiçbir satır silinmez.
MIGRATION_V2 = """
ALTER TABLE facts ADD COLUMN memory_type TEXT NOT NULL DEFAULT 'semantic';
ALTER TABLE facts ADD COLUMN scope TEXT NOT NULL DEFAULT 'shared';
ALTER TABLE facts ADD COLUMN owner TEXT;
ALTER TABLE facts ADD COLUMN expires_at REAL;
ALTER TABLE facts ADD COLUMN superseded_by INTEGER;
ALTER TABLE facts ADD COLUMN origin TEXT;
ALTER TABLE messages ADD COLUMN employee TEXT;
ALTER TABLE lessons ADD COLUMN employee TEXT;
ALTER TABLE skills ADD COLUMN origin TEXT NOT NULL DEFAULT 'user';
ALTER TABLE skills ADD COLUMN employee TEXT;
ALTER TABLE research_items ADD COLUMN reliability REAL;
ALTER TABLE research_items ADD COLUMN employee TEXT;
ALTER TABLE research_items ADD COLUMN kind TEXT NOT NULL DEFAULT 'manual';
CREATE INDEX facts_scope ON facts(active, scope, owner);
CREATE TABLE errors (
    id INTEGER PRIMARY KEY, question TEXT NOT NULL, wrong_answer TEXT NOT NULL, correct_answer TEXT NOT NULL,
    employee TEXT, message_id INTEGER, fact_id INTEGER, repeat_count INTEGER NOT NULL DEFAULT 0,
    prevented_count INTEGER NOT NULL DEFAULT 0, last_seen_at REAL, created_at REAL NOT NULL
);
CREATE TABLE fact_conflicts (
    id INTEGER PRIMARY KEY, fact_a INTEGER NOT NULL, fact_b INTEGER NOT NULL, reason TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open','resolved','dismissed')),
    resolution TEXT, created_at REAL NOT NULL, resolved_at REAL, UNIQUE(fact_a, fact_b)
);
CREATE TABLE jobs (
    id INTEGER PRIMARY KEY, title TEXT NOT NULL, input TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('queued','running','paused','waiting_approval','done','failed','cancelled')),
    priority INTEGER NOT NULL DEFAULT 3, assignee TEXT, parent_id INTEGER REFERENCES jobs(id),
    created_by TEXT NOT NULL DEFAULT 'user', attempts INTEGER NOT NULL DEFAULT 0, max_attempts INTEGER NOT NULL DEFAULT 2,
    scheduled_at REAL, repeat_seconds INTEGER, plan TEXT, result TEXT, error TEXT, approval_id INTEGER,
    legacy_task_id INTEGER, created_at REAL NOT NULL, started_at REAL, finished_at REAL, updated_at REAL NOT NULL
);
CREATE INDEX jobs_queue ON jobs(status, priority, scheduled_at);
CREATE INDEX jobs_parent ON jobs(parent_id);
CREATE TABLE meetings (
    id INTEGER PRIMARY KEY, topic TEXT NOT NULL, organizer TEXT NOT NULL, participants TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('planned','running','done','failed')), summary TEXT, error TEXT,
    created_at REAL NOT NULL, finished_at REAL
);
CREATE TABLE meeting_messages (
    id INTEGER PRIMARY KEY, meeting_id INTEGER NOT NULL REFERENCES meetings(id), employee TEXT NOT NULL,
    content TEXT NOT NULL, created_at REAL NOT NULL
);
CREATE TABLE agent_state (
    employee TEXT PRIMARY KEY, state TEXT NOT NULL, room TEXT, detail TEXT, job_id INTEGER, updated_at REAL NOT NULL
);
CREATE TABLE learning_programs (
    id INTEGER PRIMARY KEY, employee TEXT NOT NULL, topic TEXT NOT NULL, goal TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active','paused','done')),
    created_at REAL NOT NULL, updated_at REAL NOT NULL
);
INSERT INTO jobs(title, input, status, priority, created_by, attempts, plan, result, error, legacy_task_id,
                 created_at, started_at, finished_at, updated_at)
    SELECT substr(input, 1, 120), input,
           CASE status WHEN 'done' THEN 'done' ELSE 'failed' END, 3, 'user', 1, plan, result,
           CASE status WHEN 'running' THEN 'V1.0.001 görevi yarıda kalmıştı'
                       WHEN 'blocked' THEN 'V1.0.001 görevi onay bekliyordu' ELSE error END,
           id, started_at, started_at, finished_at, coalesce(finished_at, started_at)
    FROM tasks;
UPDATE conversations SET persona = CASE persona
    WHEN 'director' THEN 'emre' WHEN 'assistant' THEN 'sevil' WHEN 'finance' THEN 'arin'
    WHEN 'cybersecurity' THEN 'ethem' WHEN 'social' THEN 'sinem' WHEN 'research' THEN 'berna'
    WHEN 'developer' THEN 'orhan' WHEN 'operations' THEN 'efe' ELSE persona END;
"""

# V1.1.x -> V1.2.0 (Akademi V2): yalnızca yeni tablolar; mevcut tablolara ve satırlara dokunulmaz.
MIGRATION_V3 = """
CREATE TABLE training_packs (
    id TEXT PRIMARY KEY, agent TEXT NOT NULL, title TEXT NOT NULL, version TEXT NOT NULL, sha256 TEXT NOT NULL,
    sources TEXT NOT NULL, item_count INTEGER NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('pending','approved','rejected','rolled_back')),
    conflicts INTEGER NOT NULL DEFAULT 0, imported_at REAL NOT NULL, decided_at REAL, note TEXT
);
CREATE TABLE training_items (
    id TEXT PRIMARY KEY, pack_id TEXT NOT NULL REFERENCES training_packs(id), agent TEXT NOT NULL,
    kind TEXT NOT NULL CHECK (kind IN ('fact','qa','scenario','error','decision')),
    level INTEGER NOT NULL CHECK (level BETWEEN 1 AND 5), topic TEXT NOT NULL, content TEXT NOT NULL,
    source TEXT NOT NULL, difficulty TEXT NOT NULL, verification TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('pending','approved','rejected','rolled_back')),
    conflict TEXT, fact_id INTEGER, created_at REAL NOT NULL, decided_at REAL
);
CREATE INDEX training_items_pack ON training_items(pack_id, status);
CREATE TABLE exam_questions (
    id TEXT PRIMARY KEY, agent TEXT NOT NULL, level INTEGER NOT NULL CHECK (level BETWEEN 1 AND 5),
    topic TEXT NOT NULL, question TEXT NOT NULL, reference TEXT NOT NULL, keywords TEXT NOT NULL,
    min_hits INTEGER NOT NULL, source TEXT NOT NULL, created_at REAL NOT NULL
);
CREATE TABLE exam_runs (
    id INTEGER PRIMARY KEY, agent TEXT NOT NULL, level INTEGER NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('queued','running','done','failed','cancelled')),
    total INTEGER NOT NULL DEFAULT 0, answered INTEGER NOT NULL DEFAULT 0, correct INTEGER NOT NULL DEFAULT 0,
    score REAL, passed INTEGER, threshold REAL NOT NULL, model TEXT, error TEXT,
    created_at REAL NOT NULL, started_at REAL, finished_at REAL
);
CREATE TABLE exam_answers (
    id INTEGER PRIMARY KEY, run_id INTEGER NOT NULL REFERENCES exam_runs(id), question_id TEXT NOT NULL,
    answer TEXT NOT NULL, hits INTEGER NOT NULL, correct INTEGER NOT NULL, latency_ms INTEGER, created_at REAL NOT NULL
);
CREATE TABLE retraining_plans (
    id INTEGER PRIMARY KEY, agent TEXT NOT NULL, level INTEGER NOT NULL, topic TEXT NOT NULL, run_id INTEGER,
    items TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open','done')),
    created_at REAL NOT NULL, UNIQUE(agent, level, topic, run_id)
);
"""

MANAGERS = ("emre", "berfin")
SCOPES = ("shared", "employee", "private")
MEMORY_TYPES = ("semantic", "procedural", "experience", "task", "short")
NEGATION = re.compile(r"\b(değil|degil|yok|hayır|asla|olmaz)\b", re.IGNORECASE)
NUMBER = re.compile(r"\d+(?:[.,]\d+)?")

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
        self.migrated_from: int | None = None
        self._migrate()
        # Yalnızca bu bağlantı için. Mesaj yazmak arama önbelleğini bozmamalı.
        self._search_cache = OrderedDict()
        self._revision = None
        self.cache_hits = 0
        self.cache_misses = 0
        self._db.execute("CREATE TEMP TABLE fact_revision (n INTEGER)")
        self._db.execute("INSERT INTO fact_revision VALUES (0)")
        for op in ("INSERT", "UPDATE", "DELETE"):
            self._db.execute(f"CREATE TEMP TRIGGER fact_{op} AFTER {op} ON main.facts "
                             "BEGIN UPDATE fact_revision SET n=n+1; END")

    # -- altyapı -----------------------------------------------------------------
    def _migrate(self):
        with self._lock:
            app_id = self._db.execute("PRAGMA application_id").fetchone()[0]
            version = self._db.execute("PRAGMA user_version").fetchone()[0]
            tables = self._db.execute("SELECT count(*) FROM sqlite_master WHERE type='table'").fetchone()[0]
            if version == 0 and tables == 0:
                self._db.executescript("BEGIN;" + SCHEMA + f"PRAGMA application_id={APPLICATION_ID};"
                                       "PRAGMA user_version=1;COMMIT;")
                try:  # FTS5 yoksa arama LIKE ile çalışır.
                    self._db.executescript("BEGIN;" + FTS_SCHEMA + "COMMIT;")
                except sqlite3.OperationalError:
                    if self._db.in_transaction:
                        self._db.execute("ROLLBACK")
                version = 1
            elif app_id != APPLICATION_ID:
                raise RuntimeError(f"{self.path} bir ALODBE veritabanı değil")
            elif version > SCHEMA_VERSION:
                raise RuntimeError(f"Veritabanı şeması ({version}) bu sürümden yeni ({SCHEMA_VERSION})")
            if version == 1:
                # Tek işlem: hata olursa hiçbir değişiklik kalmaz.
                try:
                    self._db.executescript("BEGIN IMMEDIATE;" + MIGRATION_V2 + "PRAGMA user_version=2;COMMIT;")
                except sqlite3.Error:
                    if self._db.in_transaction:
                        self._db.execute("ROLLBACK")
                    raise
                self.migrated_from = 1
                version = 2
            if version == 2:
                try:
                    self._db.executescript("BEGIN IMMEDIATE;" + MIGRATION_V3 + "PRAGMA user_version=3;COMMIT;")
                except sqlite3.Error:
                    if self._db.in_transaction:
                        self._db.execute("ROLLBACK")
                    raise
                self.migrated_from = self.migrated_from or 2
                version = 3
            if version == 3:
                try:
                    self._db.executescript("BEGIN IMMEDIATE;" + MIGRATION_V4.read_text(encoding="utf-8") +
                                           "PRAGMA user_version=4;COMMIT;")
                except sqlite3.Error:
                    if self._db.in_transaction:
                        self._db.execute("ROLLBACK")
                    raise
                self.migrated_from = self.migrated_from or 3
                version = 4
            if version == 4:
                try:
                    self._db.executescript("BEGIN IMMEDIATE;" + MIGRATION_V5.read_text(encoding="utf-8") +
                                           "PRAGMA user_version=5;COMMIT;")
                except sqlite3.Error:
                    if self._db.in_transaction:
                        self._db.execute("ROLLBACK")
                    raise
                self.migrated_from = self.migrated_from or 4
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

    def add_message(self, conversation_id: int, role: str, content: str, latency_ms: int | None = None,
                    employee: str | None = None) -> int:
        return self.execute(
            "INSERT INTO messages(conversation_id, role, content, created_at, latency_ms, employee) VALUES (?,?,?,?,?,?)",
            (conversation_id, role, content, now(), latency_ms, employee))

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
                 verified: bool = False, memory_type: str = "semantic", scope: str = "shared",
                 owner: str | None = None, expires_at: float | None = None, origin: str | None = None) -> int:
        content, source = content.strip(), source.strip()
        if not content:
            raise ValueError("Bilgi boş olamaz")
        if not source:
            raise ValueError("Her bilginin bir kaynağı olmalı")
        if memory_type not in MEMORY_TYPES:
            raise ValueError(f"Bilinmeyen hafıza türü: {memory_type}")
        if scope not in SCOPES:
            raise ValueError(f"Bilinmeyen hafıza kapsamı: {scope}")
        if scope == "employee" and not owner:
            raise ValueError("Uzman hafızası için sahip (owner) gerekli")
        existing = self.one("SELECT id FROM facts WHERE active=1 AND superseded_by IS NULL AND lower(content)=lower(?) "
                            "AND scope=? AND coalesce(owner,'')=coalesce(?, '')", (content, scope, owner))
        if existing:
            return existing["id"]
        t = now()
        fact_id = self.execute(
            "INSERT INTO facts(content, source, source_type, confidence, verified, created_at, updated_at, memory_type, "
            "scope, owner, expires_at, origin) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            (content[:4000], source[:500], source_type, max(0.0, min(1.0, confidence)), int(verified), t, t,
             memory_type, scope, owner, expires_at, origin))
        if memory_type != "short":
            self.detect_conflicts(fact_id)
        return fact_id

    def fact(self, fact_id: int) -> dict | None:
        return self.one("SELECT * FROM facts WHERE id=?", (fact_id,))

    def deactivate_fact(self, fact_id: int) -> bool:
        with self.transaction() as db:
            return db.execute("UPDATE facts SET active=0, updated_at=? WHERE id=? AND active=1",
                              (now(), fact_id)).rowcount > 0

    def update_fact(self, fact_id: int, content: str, source: str) -> int:
        """Bilgiyi düzeltir: yeni sürüm oluşturulur, eski sürüm 'superseded' olarak saklanır."""
        old = self.fact(fact_id)
        if not old or not old["active"] or old["superseded_by"]:
            raise KeyError("Etkin bilgi bulunamadı")
        new_id = self.add_fact(content, source, old["source_type"], old["confidence"], True, old["memory_type"],
                               old["scope"], old["owner"], old["expires_at"], f"düzeltme #{fact_id}")
        if new_id == fact_id:
            return fact_id
        with self.transaction() as db:
            db.execute("UPDATE facts SET superseded_by=?, active=0, updated_at=? WHERE id=?", (new_id, now(), fact_id))
            db.execute("UPDATE fact_conflicts SET status='resolved', resolution=?, resolved_at=? "
                       "WHERE status='open' AND (fact_a=? OR fact_b=?)",
                       (f"#{fact_id} düzeltildi -> #{new_id}", now(), fact_id, fact_id))
        return new_id

    def facts(self, limit: int = 100, scope: str | None = None, owner: str | None = None,
              memory_type: str | None = None) -> list[dict]:
        sql = "SELECT * FROM facts WHERE active=1 AND superseded_by IS NULL AND (expires_at IS NULL OR expires_at>?)"
        params: list = [now()]
        for column, value in (("scope", scope), ("owner", owner), ("memory_type", memory_type)):
            if value:
                sql += f" AND {column}=?"
                params.append(value)
        return self.query(sql + " ORDER BY id DESC LIMIT ?", params + [limit])

    def fact_history(self, fact_id: int) -> list[dict]:
        """Bir bilginin önceki sürümleri (düzeltme zinciri)."""
        chain, current = [], self.fact(fact_id)
        while current:
            chain.append(current)
            current = self.one("SELECT * FROM facts WHERE superseded_by=?", (current["id"],))
        return chain

    @staticmethod
    def keywords(text: str) -> list[str]:
        words = [w.lower() for w in WORD.findall(text)]
        return [w for w in dict.fromkeys(words) if len(w) > 1 and w not in STOPWORDS][:12]

    @staticmethod
    def visibility_sql(employee: str | None) -> tuple[str, list]:
        """Yetki kontrolü: ortak hafıza herkese; uzman hafızası sahibine ve yöneticilere; özel hafıza yöneticilere."""
        if employee is None:  # kullanıcı/panel: her şeyi görür
            return "1=1", []
        if employee in MANAGERS:
            return "1=1", []
        return "(f.scope='shared' OR (f.scope='employee' AND f.owner=?))", [employee]

    def recall(self, text: str, employee: str, limit: int) -> list[dict]:
        """Sadece istemler için, uzman ve sorgu kapsamlı sınırlı önbellek."""
        key = (employee, limit, tuple(self.keywords(text)))
        if not key[2]:
            return []
        with self._lock:
            revision = (self._db.execute("SELECT n FROM fact_revision").fetchone()[0],
                        self._db.execute("PRAGMA data_version").fetchone()[0])
            if self._revision != revision:
                self._search_cache.clear()
                self._revision = revision
            rows = self._search_cache.get(key)
            if rows is not None and all(r["expires_at"] is None or r["expires_at"] > now() for r in rows):
                self.cache_hits += 1
                self._search_cache.move_to_end(key)
                return [r.copy() for r in rows]
            self.cache_misses += 1
            rows = self.search(text, limit=limit, employee=employee)
            self._search_cache[key] = [r.copy() for r in rows]
            if len(self._search_cache) > 96:
                self._search_cache.popitem(last=False)
            return rows

    def search(self, text: str, limit: int = 5, employee: str | None = None) -> list[dict]:
        words = self.keywords(text)
        if not words:
            return []
        vis, vis_params = self.visibility_sql(employee)
        base = f"f.active=1 AND f.superseded_by IS NULL AND (f.expires_at IS NULL OR f.expires_at>?) AND {vis}"
        params = [now()] + vis_params
        if self.fts:
            match = " OR ".join('"' + w.replace('"', '') + '"*' for w in words)
            try:
                return self.query(
                    "SELECT f.* FROM facts_fts JOIN facts f ON f.id=facts_fts.rowid "
                    f"WHERE facts_fts MATCH ? AND {base} ORDER BY bm25(facts_fts) - f.confidence LIMIT ?",
                    [match] + params + [limit])
            except sqlite3.OperationalError:
                pass
        clauses = " OR ".join("lower(f.content) LIKE ?" for _ in words)
        return self.query(f"SELECT f.* FROM facts f WHERE {base} AND ({clauses}) ORDER BY f.confidence DESC, f.id DESC "
                          "LIMIT ?", params + [f"%{w}%" for w in words] + [limit])

    # -- çelişki tespiti -------------------------------------------------------------
    @classmethod
    def conflict_reason(cls, a: str, b: str) -> str | None:
        """Sezgisel çelişki: aynı konu (anahtar kelime örtüşmesi) ama farklı sayı veya olumsuzluk."""
        ka = {w for w in cls.keywords(a) if not w.isdigit() and w not in ("değil", "yok", "hayır")}
        kb = {w for w in cls.keywords(b) if not w.isdigit() and w not in ("değil", "yok", "hayır")}
        if not ka or not kb:
            return None
        overlap = len(ka & kb) / len(ka | kb)
        if overlap < 0.5:
            return None
        na, nb = set(NUMBER.findall(a)), set(NUMBER.findall(b))
        if na and nb and na != nb:
            return f"aynı konuda farklı sayılar ({', '.join(sorted(na))} / {', '.join(sorted(nb))})"
        if bool(NEGATION.search(a)) != bool(NEGATION.search(b)):
            return "aynı konuda biri olumlu, biri olumsuz"
        return None

    def detect_conflicts(self, fact_id: int) -> list[int]:
        fact = self.fact(fact_id)
        found = []
        for other in self.search(fact["content"], limit=10):
            if other["id"] == fact_id:
                continue
            if fact["scope"] == "employee" and other["scope"] == "employee" and other["owner"] != fact["owner"]:
                continue
            reason = self.conflict_reason(other["content"], fact["content"])
            if reason:
                a, b = sorted((other["id"], fact_id))
                with self.transaction() as db:
                    db.execute("INSERT OR IGNORE INTO fact_conflicts(fact_a, fact_b, reason, created_at) VALUES (?,?,?,?)",
                               (a, b, reason, now()))
                found.append(other["id"])
        return found

    def conflicts(self, status: str = "open") -> list[dict]:
        rows = self.query("SELECT * FROM fact_conflicts WHERE status=? ORDER BY id DESC LIMIT 100", (status,))
        for row in rows:
            row["a"], row["b"] = self.fact(row["fact_a"]), self.fact(row["fact_b"])
        return rows

    def resolve_conflict(self, conflict_id: int, keep: int | None) -> dict:
        """keep: korunacak bilgi; diğeri pasifleştirilir. keep=None: ikisi de doğru (çelişki yok sayılır)."""
        row = self.one("SELECT * FROM fact_conflicts WHERE id=?", (conflict_id,))
        if not row:
            raise KeyError("Çelişki kaydı bulunamadı")
        if row["status"] != "open":
            raise ValueError("Çelişki zaten kapatılmış")
        if keep is not None and keep not in (row["fact_a"], row["fact_b"]):
            raise ValueError("Korunacak bilgi bu çelişkiye ait değil")
        with self.transaction() as db:
            if keep is None:
                db.execute("UPDATE fact_conflicts SET status='dismissed', resolution='ikisi de geçerli', resolved_at=? "
                           "WHERE id=?", (now(), conflict_id))
            else:
                drop = row["fact_b"] if keep == row["fact_a"] else row["fact_a"]
                db.execute("UPDATE facts SET active=0, updated_at=? WHERE id=?", (now(), drop))
                db.execute("UPDATE fact_conflicts SET status='resolved', resolution=?, resolved_at=? WHERE id=?",
                           (f"#{keep} korundu, #{drop} pasifleştirildi", now(), conflict_id))
        return self.one("SELECT * FROM fact_conflicts WHERE id=?", (conflict_id,))

    def expire_short_term(self) -> int:
        with self.transaction() as db:
            return db.execute("UPDATE facts SET active=0 WHERE active=1 AND expires_at IS NOT NULL AND expires_at<=?",
                              (now(),)).rowcount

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
    def add_lesson(self, kind: str, task: str, lesson: str, message_id: int | None = None,
                   employee: str | None = None) -> int:
        return self.execute("INSERT INTO lessons(kind, task, lesson, message_id, created_at, employee) "
                            "VALUES (?,?,?,?,?,?)", (kind, task[:500], lesson[:1000], message_id, now(), employee))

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

    # -- karakter durumu -----------------------------------------------------------
    def set_state(self, employee: str, state: str, room: str | None = None, detail: str = "",
                  job_id: int | None = None):
        self.execute("INSERT INTO agent_state(employee, state, room, detail, job_id, updated_at) VALUES (?,?,?,?,?,?) "
                     "ON CONFLICT(employee) DO UPDATE SET state=excluded.state, room=excluded.room, "
                     "detail=excluded.detail, job_id=excluded.job_id, updated_at=excluded.updated_at",
                     (employee, state, room, detail[:300], job_id, now()))

    def states(self) -> dict[str, dict]:
        return {r["employee"]: r for r in self.query("SELECT * FROM agent_state")}

    def counts(self) -> dict[str, int]:
        tables = ("conversations", "messages", "facts", "preferences", "lessons", "skills",
                  "research_items", "tasks", "approvals", "learning_events", "evaluations", "reports", "datasets",
                  "jobs", "errors", "meetings")
        return {t: self.one(f"SELECT count(*) AS n FROM {t}")["n"] for t in tables}
