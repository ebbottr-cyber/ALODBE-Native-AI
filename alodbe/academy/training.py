"""ALODBE Akademi V2: toplu eğitim paketleri, eğitim onay merkezi ve seviye sınavları.

Bu bir model eğitimi (fine-tuning) değildir. Model ağırlıkları değişmez. Eğitim paketindeki
kayıtlar, kullanıcı onaylarsa ilgili uzmanın hafızasına (SQLite) yazılır. Ajan cevap verirken bu
hafızayı arar ve kullanır.

Kurallar:
- İçe aktarılan her kayıt 'pending' (onay bekliyor) durumundadır ve etkin hafızaya eklenmez.
- Paket yalnızca kullanıcı onaylarsa hafızaya geçer. Reddedilen kayıt hiçbir zaman hafızaya eklenmez.
- İçe aktarma tekrarsızdır: aynı kayıt kimliği ikinci kez eklenmez, aynı paket özeti yeniden işlenmez.
- Sınav soruları eğitim kayıtlarından ayrı tutulur ve hafızaya hiç yazılmaz.
- Sınav puanı yalnızca gerçekten çalıştırılmış sınavdan, gerçek model cevaplarından hesaplanır.
- Sınavlar sırayla çalışır (tek iş parçacığı + Guardian tek çıkarım kilidi). Sistem RAM %85'i aşarsa
  yeni sınav başlamaz ve çalışan sınav bekler.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import logging
import math
import queue
import re
import threading
import time
from pathlib import Path

log = logging.getLogger("alodbe.training")

KINDS = ("fact", "qa", "scenario", "error", "decision")
LEVELS = {1: "Temel eğitim", 2: "Orta seviye", 3: "İleri seviye", 4: "Profesyonel uzmanlık",
          5: "Uygulamalı uzmanlık değerlendirmesi"}
DIFFICULTY = {1: "temel", 2: "orta", 3: "ileri", 4: "profesyonel", 5: "uygulamalı"}
MEMORY_TYPE = {"fact": "semantic", "qa": "semantic", "scenario": "procedural", "decision": "procedural",
               "error": "experience"}
KIND_LABEL = {"fact": "Bilgi", "qa": "Soru-cevap", "scenario": "Görev senaryosu", "error": "Hata ve çözüm",
              "decision": "Karar senaryosu"}
COMMON_AGENT = "ortak"
DEFAULT_THRESHOLD = 0.85
PACK_CONFIDENCE = 0.7  # yapay zekâ tarafından hazırlanmış, kullanıcı onaylı içerik
ID_RE = re.compile(r"^[a-z0-9][a-z0-9_.-]{2,80}$")
WORD = re.compile(r"\w+", re.UNICODE)


def tr_fold(text: str) -> str:
    """Türkçe büyük/küçük harf ve aksanları sadeleştirir (anahtar kelime eşlemesi için)."""
    text = (text or "").replace("I", "ı").replace("İ", "i").lower()
    return text.translate(str.maketrans("çğıöşüâîû", "cgiosuaiu"))


def keyword_hits(answer: str, keywords: list[str]) -> int:
    """Anahtar kelime gövdesi cevapta geçiyorsa sayılır. '|' ile eş anlamlılar verilebilir (ör. 'sql|sorgu')."""
    folded = " ".join(WORD.findall(tr_fold(answer)))
    hits = 0
    for kw in keywords:
        options = [tr_fold(o).strip() for o in kw.split("|") if o.strip()]
        if any(re.search(r"(?<!\w)" + re.escape(o), folded) for o in options):
            hits += 1
    return hits


# Kısa Türkçe yanıtlar için sınırlı olumsuzluk denetimi.
_NEGATION = re.compile(
    r"\b(?:degil(?:dir|im)?|yok(?:tur)?|hayir|asla|"
    r"\w{2,}(?:mam|mem|maz|mez|miyorum|miyor|madim|medim|mamali|memeli))\b"
)
_CLAUSE = re.compile(r"[,.;!?\n]+|\b(?:ve|ama|fakat|ancak)\b")


def exam_hits(answer: str, keywords: list[str], reference: str) -> int:
    """Aynı ölçütte referansla ters düşen veya çelişkili ifadeyi sayma."""
    def evidence(text):
        clauses = []
        for part in _CLAUSE.split(tr_fold(text)):
            words = " ".join(WORD.findall(part))
            if words:
                clauses.append((words, bool(_NEGATION.search(words))))
        return clauses

    expected, actual = evidence(reference), evidence(answer)
    hits = 0
    for kw in keywords:
        def signs(clauses):
            return {negative for words, negative in clauses if keyword_hits(words, [kw])}

        found = signs(actual)
        required = signs(expected)
        if found and (found == required or (len(found) == 1 and (not required or found <= required))):
            hits += 1
    return hits


def grade_answer(answer: str, keywords: list[str], reference: str, minimum: int) -> tuple[int, bool]:
    """Tam referans yanıtı kabul et, ölçülen anahtar kelime sayısını koru."""
    hits = exam_hits(answer, keywords, reference)
    exact = bool(reference.strip()) and answer.strip() == reference.strip()
    return hits, exact or hits >= minimum


def item_text(kind: str, item: dict) -> str:
    """Hafızaya yazılacak metin (ajanın sistem isteminde görünür)."""
    topic = item.get("topic", "")
    if kind == "fact":
        return f"[{topic}] {item['text']}"
    if kind == "qa":
        return f"[{topic}] Soru: {item['question']} Cevap: {item['answer']}"
    if kind == "scenario":
        return f"[{topic}] Görev senaryosu: {item['situation']} Doğru yaklaşım: {item['approach']}"
    if kind == "error":
        return f"[{topic}] Sık hata: {item['error']} Çözüm: {item['solution']}"
    if kind == "decision":
        return f"[{topic}] Karar durumu: {item['situation']} Karar ve gerekçe: {item['decision']}"
    raise ValueError(f"Bilinmeyen kayıt türü: {kind}")


def validate_pack(pack: dict, office) -> list[str]:
    problems = []
    for key in ("id", "agent", "title", "version", "items"):
        if key not in pack:
            problems.append(f"eksik alan: {key}")
    if problems:
        return problems
    if not ID_RE.match(pack["id"]):
        problems.append(f"geçersiz paket kimliği: {pack['id']}")
    if pack["agent"] != COMMON_AGENT:
        try:
            office.resolve(pack["agent"])
        except KeyError:
            problems.append(f"bilinmeyen ajan: {pack['agent']}")
    seen = set()
    for item in pack["items"]:
        iid, kind = item.get("id", ""), item.get("kind")
        if not ID_RE.match(iid) or iid in seen:
            problems.append(f"geçersiz veya tekrarlı kayıt kimliği: {iid}")
        seen.add(iid)
        if kind not in KINDS:
            problems.append(f"{iid}: bilinmeyen tür {kind}")
            continue
        if item.get("level") not in LEVELS:
            problems.append(f"{iid}: seviye 1-5 olmalı")
        for field in ("topic", "source", "verification"):
            if not str(item.get(field, "")).strip():
                problems.append(f"{iid}: {field} boş")
        try:
            if len(item_text(kind, item)) > 3900:
                problems.append(f"{iid}: metin çok uzun")
        except KeyError as exc:
            problems.append(f"{iid}: eksik alan {exc}")
    return problems


def validate_exam(exam: dict, office) -> list[str]:
    problems = []
    if exam.get("agent") != COMMON_AGENT:
        try:
            office.resolve(exam.get("agent", ""))
        except KeyError:
            problems.append(f"bilinmeyen ajan: {exam.get('agent')}")
    seen = set()
    for q in exam.get("questions", []):
        qid = q.get("id", "")
        if not ID_RE.match(qid) or qid in seen:
            problems.append(f"geçersiz veya tekrarlı soru kimliği: {qid}")
        seen.add(qid)
        if q.get("level") not in LEVELS:
            problems.append(f"{qid}: seviye 1-5 olmalı")
        kws = q.get("keywords") or []
        if len(kws) < 2 or not 1 <= int(q.get("min_hits", 0)) <= len(kws):
            problems.append(f"{qid}: en az 2 anahtar kelime ve geçerli min_hits gerekir")
        if not str(q.get("question", "")).strip() or not str(q.get("reference", "")).strip():
            problems.append(f"{qid}: soru/cevap boş")
    return problems


class Training:
    def __init__(self, memory, engine, guardian, office, agent, academy, threshold: float = DEFAULT_THRESHOLD):
        self.memory = memory
        self.engine = engine
        self.guardian = guardian
        self.office = office
        self.agent = agent
        self.academy = academy
        self.threshold = threshold
        self._queue: queue.Queue[int] = queue.Queue()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._control = threading.Condition()

    # -- içe aktarma ------------------------------------------------------------------
    def import_pack(self, pack: dict) -> dict:
        problems = validate_pack(pack, self.office)
        if problems:
            raise ValueError("Paket geçersiz: " + "; ".join(problems[:10]))
        agent = pack["agent"] if pack["agent"] == COMMON_AGENT else self.office.resolve(pack["agent"])
        body = json.dumps(pack["items"], ensure_ascii=False, sort_keys=True).encode("utf-8")
        sha = hashlib.sha256(body).hexdigest()
        existing = self.memory.one("SELECT * FROM training_packs WHERE id=?", (pack["id"],))
        if existing and existing["sha256"] == sha:
            if existing["status"] not in ("rolled_back", "rejected"):
                return {"pack": pack["id"], "added": 0, "skipped": len(pack["items"]), "status": existing["status"],
                        "unchanged": True}
            # Geri alınmış/reddedilmiş paket yeniden kuruluyor: kayıtlar yeniden onaya düşer (otomatik onay yok).
            with self.memory.transaction() as db:
                reopened = db.execute("UPDATE training_items SET status='pending', fact_id=NULL, decided_at=NULL "
                                      "WHERE pack_id=? AND status IN ('rolled_back','rejected')",
                                      (pack["id"],)).rowcount
                db.execute("UPDATE training_packs SET status='pending', decided_at=NULL WHERE id=?", (pack["id"],))
            self._refresh_conflicts(pack["id"])
            return {"pack": pack["id"], "added": reopened, "skipped": len(pack["items"]) - reopened,
                    "status": "pending", "unchanged": False, "reopened": True}
        t = time.time()
        sources = sorted({i["source"] for i in pack["items"]})
        added = conflicts = 0
        with self.memory.transaction() as db:
            if existing:
                # Yeni sürüm: yeni kayıtlar onay bekler; onaylanmış eski kayıtlara dokunulmaz.
                db.execute("UPDATE training_packs SET sha256=?, version=?, title=?, sources=?, item_count=?, "
                           "status='pending', decided_at=NULL WHERE id=?",
                           (sha, pack["version"], pack["title"], json.dumps(sources, ensure_ascii=False),
                            len(pack["items"]), pack["id"]))
            else:
                db.execute("INSERT INTO training_packs(id, agent, title, version, sha256, sources, item_count, status, "
                           "imported_at) VALUES (?,?,?,?,?,?,?,?,?)",
                           (pack["id"], agent, pack["title"], pack["version"], sha,
                            json.dumps(sources, ensure_ascii=False), len(pack["items"]), "pending", t))
            for item in pack["items"]:
                text = item_text(item["kind"], item)
                conflict = self._conflict_preview(text, agent)
                cur = db.execute(
                    "INSERT OR IGNORE INTO training_items(id, pack_id, agent, kind, level, topic, content, source, "
                    "difficulty, verification, status, conflict, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (item["id"], pack["id"], agent, item["kind"], item["level"], item["topic"], text, item["source"],
                     item.get("difficulty") or DIFFICULTY[item["level"]], item["verification"], "pending", conflict, t))
                if cur.rowcount:
                    added += 1
                    conflicts += bool(conflict)
            total_conflicts = db.execute("SELECT count(*) FROM training_items WHERE pack_id=? AND conflict IS NOT NULL "
                                         "AND status='pending'", (pack["id"],)).fetchone()[0]
            db.execute("UPDATE training_packs SET conflicts=? WHERE id=?", (total_conflicts, pack["id"]))
        self.memory.event("akademi_v2", f"paket içe aktarıldı: {pack['id']}",
                          {"eklenen": added, "celiski": conflicts, "durum": "onay bekliyor"})
        return {"pack": pack["id"], "added": added, "skipped": len(pack["items"]) - added, "conflicts": conflicts,
                "status": "pending", "unchanged": False}

    def import_exam(self, exam: dict) -> dict:
        problems = validate_exam(exam, self.office)
        if problems:
            raise ValueError("Sınav dosyası geçersiz: " + "; ".join(problems[:10]))
        agent = exam["agent"] if exam["agent"] == COMMON_AGENT else self.office.resolve(exam["agent"])
        added = 0
        t = time.time()
        with self.memory.transaction() as db:
            for q in exam["questions"]:
                cur = db.execute(
                    "INSERT OR IGNORE INTO exam_questions(id, agent, level, topic, question, reference, keywords, "
                    "min_hits, source, created_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
                    (q["id"], agent, q["level"], q["topic"], q["question"], q["reference"],
                     json.dumps(q["keywords"], ensure_ascii=False), int(q["min_hits"]), q.get("source", ""), t))
                added += cur.rowcount
        return {"agent": agent, "added": added, "skipped": len(exam["questions"]) - added}

    def import_dir(self, folder: Path) -> dict:
        folder = Path(folder)
        packs = [self.import_pack(json.loads(p.read_text(encoding="utf-8")))
                 for p in sorted((folder / "packs").glob("*.json"))]
        exams = [self.import_exam(json.loads(p.read_text(encoding="utf-8")))
                 for p in sorted((folder / "exams").glob("*.json"))]
        return {"packs": packs, "exams": exams,
                "added_items": sum(p["added"] for p in packs), "added_questions": sum(e["added"] for e in exams)}

    def _conflict_preview(self, text: str, agent: str) -> str | None:
        """Etkin hafızadaki bilgilerle çelişki önizlemesi (hafızaya hiçbir şey yazmaz)."""
        employee = None if agent == COMMON_AGENT else agent
        for fact in self.memory.search(text, limit=5, employee=employee or "emre"):
            reason = self.memory.conflict_reason(text, fact["content"])
            if reason:
                return f"#{fact['id']}: {reason}"
        return None

    # -- onay merkezi -------------------------------------------------------------------
    def packs(self) -> list[dict]:
        rows = self.memory.query("SELECT * FROM training_packs ORDER BY agent='ortak' DESC, agent, id")
        counts = self.memory.query("SELECT pack_id, kind, status, count(*) AS n FROM training_items "
                                   "GROUP BY pack_id, kind, status")
        exams = {r["agent"]: r for r in self.exam_summary()}
        for row in rows:
            row["sources"] = json.loads(row["sources"])
            row["by_kind"] = {k: 0 for k in KINDS}
            row["by_status"] = {}
            for c in counts:
                if c["pack_id"] == row["id"]:
                    row["by_status"][c["status"]] = row["by_status"].get(c["status"], 0) + c["n"]
                    if c["status"] != "rejected":
                        row["by_kind"][c["kind"]] += c["n"]
            row["new_items"] = row["by_status"].get("pending", 0)
            row["agent_name"] = "Ortak eğitim" if row["agent"] == COMMON_AGENT else self.office.get(row["agent"]).name
            row["exam"] = exams.get(row["agent"])
        return rows

    def items(self, pack_id: str, status: str | None = None, limit: int = 1000) -> list[dict]:
        sql, params = "SELECT * FROM training_items WHERE pack_id=?", [pack_id]
        if status:
            sql, params = sql + " AND status=?", params + [status]
        return self.memory.query(sql + " ORDER BY level, kind, id LIMIT ?", params + [limit])

    def reject_item(self, item_id: str) -> dict:
        row = self.memory.one("SELECT * FROM training_items WHERE id=?", (item_id,))
        if not row:
            raise KeyError("Eğitim kaydı bulunamadı")
        if row["status"] != "pending":
            raise ValueError("Yalnızca onay bekleyen kayıt reddedilebilir")
        self.memory.execute("UPDATE training_items SET status='rejected', decided_at=? WHERE id=?", (time.time(), item_id))
        self._refresh_conflicts(row["pack_id"])
        return self.memory.one("SELECT * FROM training_items WHERE id=?", (item_id,))

    def approve(self, pack_ids: list[str]) -> dict:
        """Seçilen paketlerin onay bekleyen kayıtlarını ilgili uzman hafızasına yazar (tekrarsız)."""
        result = {}
        for pack_id in pack_ids:
            pack = self.memory.one("SELECT * FROM training_packs WHERE id=?", (pack_id,))
            if not pack:
                raise KeyError(f"Paket bulunamadı: {pack_id}")
            if pack["status"] in ("rejected", "rolled_back"):
                raise ValueError(f"{pack_id} reddedilmiş/geri alınmış; yeniden içe aktarın")
            written = 0
            for item in self.items(pack_id, "pending"):
                scope, owner = ("shared", None) if item["agent"] == COMMON_AGENT else ("employee", item["agent"])
                fact_id = self.memory.add_fact(
                    item["content"], f"Akademi V2 · {pack_id} · {item['source']}", source_type="academy",
                    confidence=PACK_CONFIDENCE, verified=True, memory_type=MEMORY_TYPE[item["kind"]], scope=scope,
                    owner=owner, origin=f"training:{item['id']}")
                self.memory.execute("UPDATE training_items SET status='approved', fact_id=?, decided_at=? WHERE id=?",
                                    (fact_id, time.time(), item["id"]))
                written += 1
            self.memory.execute("UPDATE training_packs SET status='approved', decided_at=? WHERE id=?",
                                (time.time(), pack_id))
            self._refresh_conflicts(pack_id)
            self.memory.event("akademi_v2", f"paket onaylandı: {pack_id}", {"hafizaya_yazilan": written})
            result[pack_id] = written
        return {"approved": result, "facts_written": sum(result.values())}

    def reject(self, pack_ids: list[str]) -> dict:
        for pack_id in pack_ids:
            if not self.memory.one("SELECT id FROM training_packs WHERE id=?", (pack_id,)):
                raise KeyError(f"Paket bulunamadı: {pack_id}")
            t = time.time()
            self.memory.execute("UPDATE training_items SET status='rejected', decided_at=? WHERE pack_id=? AND "
                                "status='pending'", (t, pack_id))
            self.memory.execute("UPDATE training_packs SET status=CASE WHEN EXISTS(SELECT 1 FROM training_items WHERE "
                                "pack_id=? AND status='approved') THEN 'approved' ELSE 'rejected' END, decided_at=? "
                                "WHERE id=?", (pack_id, t, pack_id))
            self._refresh_conflicts(pack_id)
            self.memory.event("akademi_v2", f"paket reddedildi: {pack_id}", "")
        return {"rejected": pack_ids}

    def rollback(self, pack_ids: list[str] | None = None) -> dict:
        """Paketlerden yazılan bilgileri pasifleştirir (silmez); kayıtlar 'rolled_back' olur."""
        rows = self.memory.query("SELECT id FROM training_packs") if not pack_ids else \
            [{"id": p} for p in pack_ids]
        deactivated = 0
        for row in rows:
            for item in self.memory.query("SELECT id, fact_id FROM training_items WHERE pack_id=? AND status IN "
                                          "('approved','pending')", (row["id"],)):
                # Yalnızca bu eğitim kaydının yazdığı bilgi pasifleşir; kullanıcının önceden var olan
                # aynı içerikli bilgisine dokunulmaz.
                fact = self.memory.fact(item["fact_id"]) if item["fact_id"] else None
                if fact and fact["origin"] == f"training:{item['id']}" and self.memory.deactivate_fact(fact["id"]):
                    deactivated += 1
            t = time.time()
            self.memory.execute("UPDATE training_items SET status='rolled_back', decided_at=? WHERE pack_id=? AND "
                                "status IN ('approved','pending')", (t, row["id"]))
            self.memory.execute("UPDATE training_packs SET status='rolled_back', decided_at=? WHERE id=?", (t, row["id"]))
        self.memory.event("akademi_v2", "geri alma", {"paket": len(rows), "pasif_bilgi": deactivated})
        return {"packs": len(rows), "facts_deactivated": deactivated}

    def _refresh_conflicts(self, pack_id: str):
        n = self.memory.one("SELECT count(*) AS n FROM training_items WHERE pack_id=? AND conflict IS NOT NULL AND "
                            "status='pending'", (pack_id,))["n"]
        self.memory.execute("UPDATE training_packs SET conflicts=? WHERE id=?", (n, pack_id))

    # -- sınavlar -----------------------------------------------------------------------
    def start(self):
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        # Yarıda kalan sınavlar dürüstçe 'failed' olur; puan verilmez.
        self.memory.execute("UPDATE exam_runs SET status='failed', error='Servis yeniden başladı; sınav yarıda kaldı', "
                            "finished_at=? WHERE status IN ('queued','running')", (time.time(),))
        self._thread = threading.Thread(target=self._worker, name="alodbe-exams", daemon=True)
        self._thread.start()

    def stop(self):
        with self._control:
            self._stop.set()
            self._control.notify_all()
        self._queue.put(0)
        if self._thread:
            self._thread.join(5)

    def schedule_exam(self, agent: str, level: int, *, review=False, night=None, course=None) -> dict:
        with self._control:
            return self._schedule(agent, level, review, night, course)

    def _schedule(self, agent, level, review, night, course):
        agent = agent if agent == COMMON_AGENT else self.office.resolve(agent)
        if level not in LEVELS:
            raise ValueError("Seviye 1-5 olmalı")
        total = self.memory.one("SELECT count(*) AS n FROM exam_questions WHERE agent=? AND level=?",
                                (agent, level))["n"]
        if not total:
            raise ValueError("Bu ajan ve seviye için sınav sorusu yok; önce Akademi V2 paketini kurun")
        if self.memory.one("SELECT id FROM exam_runs WHERE status IN ('queued','running') AND agent=? AND level=?",
                           (agent, level)):
            raise ValueError("Bu sınav zaten sırada veya çalışıyor")
        if not self.engine.runtime_available() or not self.engine.default_model():
            raise ValueError("Sınav için kurulu bir dil modeli gerekir (Modeller ekranı); puan uydurulmaz")
        self.guardian.check_new_task()  # %85 sistem RAM veya bütçe aşımı: yeni sınav başlamaz
        with self.memory.transaction() as db:
            run_id = db.execute(
                "INSERT INTO exam_runs(agent, level, status, total, threshold, created_at) VALUES (?,?,?,?,?,?)",
                (agent, level, "queued", total, self.threshold, time.time())).lastrowid
            if course:
                db.execute("INSERT INTO maintenance(key,value) VALUES (?,?)",
                           (f"course:{run_id}", json.dumps(course)))
            if review:
                db.execute("INSERT INTO maintenance(key,value) VALUES (?,?)",
                           (f"review:{run_id}", night or "manual"))
            if night:
                db.executemany("INSERT OR REPLACE INTO maintenance(key,value) VALUES (?,?)",
                               [("night_day", night), ("night_id", str(run_id))])
        self._queue.put(run_id)
        return self.run(run_id)

    def schedule_all(self, agent: str) -> list[dict]:
        return [self.schedule_exam(agent, level) for level in LEVELS
                if self.memory.one("SELECT 1 AS x FROM exam_questions WHERE agent=? AND level=?",
                                   (agent if agent == COMMON_AGENT else self.office.resolve(agent), level))]

    def cancel(self, run_id: int) -> dict:
        with self._control:
            if self.run(run_id)["status"] not in ("queued", "running"):
                raise ValueError("Yalnızca sıradaki veya çalışan sınav iptal edilir")
            self.memory.execute("UPDATE exam_runs SET status='cancelled', finished_at=? WHERE id=?",
                                (time.time(), run_id))
            self._control.notify_all()
            return self.run(run_id)

    def _interrupted(self, run_id: int) -> bool:
        if self.run(run_id)["status"] == "cancelled":
            return True
        if self._stop.is_set():
            self.cancel(run_id)
            return True
        return False

    def run(self, run_id: int) -> dict:
        row = self.memory.one("SELECT * FROM exam_runs WHERE id=?", (run_id,))
        if not row:
            raise KeyError("Sınav bulunamadı")
        return row

    def runs(self, limit: int = 100) -> list[dict]:
        return self.memory.query("SELECT * FROM exam_runs ORDER BY id DESC LIMIT ?", (limit,))

    def answers(self, run_id: int) -> list[dict]:
        return self.memory.query("SELECT a.*, q.question, q.reference, q.keywords, q.min_hits, q.topic FROM exam_answers a "
                                 "JOIN exam_questions q ON q.id=a.question_id WHERE a.run_id=? ORDER BY a.id", (run_id,))

    def _worker(self):
        while not self._stop.is_set():
            run_id = self._queue.get()
            if not run_id or self._stop.is_set():
                continue
            try:
                self.execute_run(run_id)
            except Exception as exc:  # sınav hatası servisi durdurmamalı
                log.exception("Sınav #%s başarısız", run_id)
                self.memory.execute("UPDATE exam_runs SET status='failed', error=?, finished_at=? WHERE id=? AND status IN ('queued','running')",
                                    (str(exc)[:500], time.time(), run_id))

    def wait_idle(self, timeout: float = 60.0) -> bool:
        end = time.time() + timeout
        while time.time() < end:
            if not self.memory.one("SELECT id FROM exam_runs WHERE status IN ('queued','running')"):
                return True
            time.sleep(0.05)
        return False

    def answer(self, agent: str, question: str, *, studied=None) -> str:
        """Ajanın normal cevap yolu (rol istemi + uzman hafızası + dersler), araçsız ve kayıt tutmadan."""
        persona = "emre" if agent == COMMON_AGENT else agent
        prompt, facts = self.agent.system_prompt(persona, question, with_tools=False, errors=[], study=studied is not None)
        reply = self.engine.chat([{"role": "system", "content": prompt}, {"role": "user", "content": question}])
        if studied is not None:
            studied.update(f["topic"] for f in facts if f.get("topic"))
        return reply["text"] or ""

    def execute_run(self, run_id: int):
        from ..guardian.guardian import Busy
        with self._control:
            run = self.run(run_id)
            if run["status"] != "queued":
                return
            questions = self.memory.query("SELECT * FROM exam_questions WHERE agent=? AND level=? ORDER BY id",
                                          (run["agent"], run["level"]))
            self.memory.execute("UPDATE exam_runs SET status='running', started_at=?, model=? WHERE id=?",
                                (time.time(), self.engine.model_file or self.engine.default_model(), run_id))
        review = self.memory.get_maintenance(f"review:{run_id}")
        course = self.memory.get_maintenance(f"course:{run_id}")
        studied = set()
        correct = answered = 0
        failed_topics: dict[str, list[str]] = {}
        for q in questions:
            # RAM %85 üstündeyse bekle (yeni soru başlatılmaz); trading servislerini sıkıştırmamak için.
            for _ in range(120):
                with self._control:
                    if self._interrupted(run_id):
                        return
                    if review and review != "manual":
                        now = dt.datetime.now()
                        if now.date().isoformat() != review or not 1 <= now.hour < 5:
                            self.cancel(run_id)
                            return
                try:
                    self.guardian.check_new_task()
                    break
                except Busy:
                    with self._control:
                        if self._control.wait_for(lambda: self._interrupted(run_id), timeout=5):
                            return
            else:
                raise RuntimeError("Sistem RAM uzun süre %85 üstünde kaldı; sınav durduruldu")
            with self._control:
                if self._interrupted(run_id):
                    return
            if course:
                from . import month
                plan = json.loads(course)
                month.work(self, run, plan)
                studied.add(plan["topic"])
                course = None
                with self._control:
                    if self._interrupted(run_id):
                        return
                    if dt.datetime.now().hour >= 5:
                        self.cancel(run_id)
                        return
                self.guardian.check_new_task()
            started = time.monotonic()
            text = (self.answer(run["agent"], q["question"], studied=studied) if review
                    else self.answer(run["agent"], q["question"]))
            with self._control:
                if self._interrupted(run_id):
                    return
                if review and studied:
                    self.memory.set_maintenance(f"studied:{run_id}", json.dumps(sorted(studied), ensure_ascii=False))
                keywords = json.loads(q["keywords"])
                hits, ok = grade_answer(text, keywords, q["reference"], q["min_hits"])
                answered += 1
                correct += ok
                if not ok:
                    failed_topics.setdefault(q["topic"], []).append(q["id"])
                self.memory.execute("INSERT INTO exam_answers(run_id, question_id, answer, hits, correct, latency_ms, "
                                    "created_at) VALUES (?,?,?,?,?,?,?)",
                                    (run_id, q["id"], text[:4000], hits, int(ok),
                                     int((time.monotonic() - started) * 1000), time.time()))
                self.memory.execute("UPDATE exam_runs SET answered=?, correct=? WHERE id=?", (answered, correct, run_id))
        with self._control:
            if self._interrupted(run_id):
                return
            score = correct / answered if answered else 0.0
            passed = answered == len(questions) and score >= run["threshold"]
            with self.memory.transaction() as db:
                for topic in {q["topic"] for q in questions} - failed_topics.keys():
                    db.execute("UPDATE retraining_plans SET status='done' WHERE status='open' "
                               "AND agent=? AND level=? AND topic=? AND run_id<?",
                               (run["agent"], run["level"], topic, run_id))
                db.execute("UPDATE exam_runs SET status='done', score=?, passed=?, finished_at=? WHERE id=?",
                           (score, int(passed), time.time(), run_id))
        for topic, qids in failed_topics.items():
            self._plan_retraining(run["agent"], run["level"], topic, run_id, qids)
        if review and review != "manual":
            try:
                self.academy.daily_report()
            except OSError:
                log.exception("Gece raporu diske yazılamadı")
        self.memory.event("akademi_v2", f"sınav bitti: {run['agent']} seviye {run['level']}",
                          {"puan": round(score * 100), "gecti": passed})

    def _plan_retraining(self, agent: str, level: int, topic: str, run_id: int, qids: list[str]):
        items = [r["id"] for r in self.memory.query(
            "SELECT id FROM training_items WHERE agent=? AND topic=? ORDER BY level, id LIMIT 30", (agent, topic))]
        self.memory.execute("INSERT OR IGNORE INTO retraining_plans(agent, level, topic, run_id, items, created_at) "
                            "VALUES (?,?,?,?,?,?)", (agent, level, topic, run_id,
                                                     json.dumps({"sorular": qids, "egitim_kayitlari": items}), time.time()))
        if agent != COMMON_AGENT and not self.memory.one(
                "SELECT id FROM learning_programs WHERE employee=? AND topic=? AND status='active'",
                (agent, f"Tekrar: {topic}")):
            self.academy.create_program(agent, f"Tekrar: {topic}",
                                        f"Seviye {level} sınavında başarısız olunan konu; ilgili eğitim kayıtlarını "
                                        "gözden geçir, kullanıcı düzeltmeleriyle pekiştir, sonra sınavı tekrarla.")

    def retraining(self, status: str = "open") -> list[dict]:
        rows = self.memory.query("SELECT * FROM retraining_plans WHERE status=? ORDER BY id DESC", (status,))
        for r in rows:
            r["items"] = json.loads(r["items"])
        return rows

    def exam_summary(self) -> list[dict]:
        """Ajan başına seviye durumu: yalnızca gerçekten bitmiş sınavlardan."""
        agents = [COMMON_AGENT] + [e.id for e in self.office.employees.values()]
        out = []
        for agent in agents:
            levels = {}
            for level in LEVELS:
                q = self.memory.one("SELECT count(*) AS n FROM exam_questions WHERE agent=? AND level=?",
                                    (agent, level))["n"]
                last = self.memory.one("SELECT * FROM exam_runs WHERE agent=? AND level=? AND status='done' "
                                       "ORDER BY id DESC LIMIT 1", (agent, level))
                levels[level] = {"questions": q, "score": last["score"] if last else None,
                                 "passed": bool(last["passed"]) if last else None, "run_id": last["id"] if last else None}
            reached = 0
            for level in LEVELS:
                if levels[level]["passed"]:
                    reached = level
                else:
                    break
            if any(v["questions"] for v in levels.values()):
                out.append({"agent": agent, "levels": levels, "reached_level": reached,
                            "name": "Ortak eğitim" if agent == COMMON_AGENT else self.office.get(agent).name})
        return out

    # -- raporlar ---------------------------------------------------------------------------
    def status(self) -> dict:
        def group(sql):
            return {r["k"]: r["n"] for r in self.memory.query(sql)}
        return {
            "fine_tuning": "yok — hafıza/akademi tabanlı öğrenme (model ağırlıkları değişmez)",
            "threshold": self.threshold, "levels": LEVELS,
            "packs": group("SELECT status AS k, count(*) AS n FROM training_packs GROUP BY status"),
            "items": group("SELECT status AS k, count(*) AS n FROM training_items GROUP BY status"),
            "questions": self.memory.one("SELECT count(*) AS n FROM exam_questions")["n"],
            "runs": group("SELECT status AS k, count(*) AS n FROM exam_runs GROUP BY status"),
            "open_retraining": self.memory.one("SELECT count(*) AS n FROM retraining_plans WHERE status='open'")["n"],
            # Onaylanmamış bir eğitim kaydı etkin hafızada olmamalı (doğrulama betiği 0 bekler).
            "unapproved_active": self.memory.one(
                "SELECT count(*) AS n FROM facts f JOIN training_items t ON f.origin='training:'||t.id "
                "WHERE f.active=1 AND t.status!='approved'")["n"],
        }

    def weekly_report(self, end: dt.date | None = None) -> dict:
        end = end or dt.date.today()
        start_day = end - dt.timedelta(days=6)
        start = dt.datetime.combine(start_day, dt.time.min).timestamp()
        stop = dt.datetime.combine(end, dt.time.min).timestamp() + 86400

        def n(sql, *params):
            return self.memory.one(sql, (start, stop) + params)["n"]

        lines = [f"# ALODBE haftalık gelişim raporu — {start_day.isoformat()} / {end.isoformat()}", "",
                 "Not: Öğrenme hafıza ve akademi tabanlıdır; model ağırlıkları değişmez (fine-tuning yok).", "",
                 "## Genel",
                 f"- Kullanıcı mesajı: {n('SELECT count(*) AS n FROM messages WHERE created_at>=? AND created_at<? AND role=?', 'user')}",
                 f"- Yeni bilgi: {n('SELECT count(*) AS n FROM facts WHERE created_at>=? AND created_at<?')}",
                 f"- Kullanıcı düzeltmesi: {n('SELECT count(*) AS n FROM errors WHERE created_at>=? AND created_at<?')}",
                 f"- Biten görev: {n('SELECT count(*) AS n FROM jobs WHERE finished_at>=? AND finished_at<? AND status=?', 'done')}",
                 f"- Açık çelişki: {self.memory.one('SELECT count(*) AS n FROM fact_conflicts WHERE status=?', ('open',))['n']}",
                 "", "## Akademi V2",
                 f"- Onaylanan eğitim kaydı: {n('SELECT count(*) AS n FROM training_items WHERE decided_at>=? AND decided_at<? AND status=?', 'approved')}",
                 f"- Onay bekleyen eğitim kaydı: {self.memory.one('SELECT count(*) AS n FROM training_items WHERE status=?', ('pending',))['n']}",
                 f"- Biten sınav: {n('SELECT count(*) AS n FROM exam_runs WHERE finished_at>=? AND finished_at<? AND status=?', 'done')}"]
        for row in self.memory.query("SELECT agent, level, score, passed FROM exam_runs WHERE status='done' AND "
                                     "finished_at>=? AND finished_at<? ORDER BY agent, level", (start, stop)):
            lines.append(f"  - {row['agent']} seviye {row['level']}: %{row['score'] * 100:.0f} "
                         f"{'GEÇTİ' if row['passed'] else 'kaldı'}")
        plans = self.retraining()
        if plans:
            lines += ["", "## Tekrar eğitim planı"] + [f"- {p['agent']} · seviye {p['level']} · {p['topic']}" for p in plans[:20]]
        content = "\n".join(lines)
        reports = Path(self.academy.reports_dir)
        reports.mkdir(parents=True, exist_ok=True)
        (reports / f"haftalik-{end.isoformat()}.md").write_text(content + "\n", encoding="utf-8")
        return {"start": start_day.isoformat(), "end": end.isoformat(), "content": content}


def min_hits_for(keywords: list[str]) -> int:
    """Varsayılan doğru cevap ölçütü: anahtar kelimelerin en az %60'ı (en az 2)."""
    return max(2, math.ceil(len(keywords) * 0.6)) if len(keywords) >= 2 else len(keywords)
