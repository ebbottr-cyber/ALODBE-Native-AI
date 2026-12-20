"""ALODBE görev sistemi: kuyruk, planlama, uzmanlara dağıtım, yeniden deneme, duraklatma ve iptal.

Akış: Kullanıcı (veya zamanlanmış görev) hedef verir -> ALODBE-EMRE hedefi en fazla 5 alt göreve ayırır ve
her birini uygun uzmana atar -> uzmanlar alt görevleri sırayla yürütür (ortak tek model) -> BERFİN takip
eder ve sonucu raporlar. Riskli araçlar Guardian onayına takılırsa görev 'waiting_approval' durumunda bekler.
Geçici hatalarda (meşgul, zaman aşımı) görev güvenli şekilde yeniden kuyruğa alınır.
"""
from __future__ import annotations

import json
import logging
import re
import threading
import time

from ..guardian.guardian import Busy
from ..intelligence.engine import EngineError

log = logging.getLogger("alodbe.tasks")

MAX_SUBTASKS = 5
FINAL = ("done", "failed", "cancelled")
PLAN_LINE = re.compile(r"^\s*\d+[.)]\s*\[\s*([^\]]+?)\s*\]\s*[:\-–]?\s*(.+)$")


class TaskManager:
    def __init__(self, memory, guardian, engine, office, agent, academy, states, config):
        self.memory = memory
        self.guardian = guardian
        self.engine = engine
        self.office = office
        self.agent = agent
        self.academy = academy
        self.states = states
        self.config = config
        settings = (config.raw or {}).get("tasks", {}) if config is not None else {}
        self.max_attempts = int(settings.get("max_attempts", 2))
        self.retry_delay = int(settings.get("retry_delay_seconds", 60))
        self._stop = threading.Event()
        self._wake = threading.Event()
        self._thread: threading.Thread | None = None
        self.current: int | None = None
        self.last_block: str = ""

    # -- kayıt işlemleri --------------------------------------------------------------------
    def job(self, job_id: int) -> dict:
        row = self.memory.one("SELECT * FROM jobs WHERE id=?", (job_id,))
        if not row:
            raise KeyError("Görev bulunamadı")
        row["plan"] = json.loads(row["plan"]) if row["plan"] else None
        row["subtasks"] = self.memory.query("SELECT * FROM jobs WHERE parent_id=? ORDER BY id", (job_id,))
        return row

    def jobs(self, status: str | None = None, limit: int = 100) -> list[dict]:
        sql, params = "SELECT * FROM jobs WHERE parent_id IS NULL", []
        if status:
            sql += " AND status=?"
            params.append(status)
        rows = self.memory.query(sql + " ORDER BY id DESC LIMIT ?", params + [limit])
        for row in rows:
            row["subtasks"] = self.memory.query("SELECT id, title, status, assignee, result, error FROM jobs "
                                                "WHERE parent_id=? ORDER BY id", (row["id"],))
        return rows

    def submit(self, goal: str, priority: int = 3, assignee: str | None = None, scheduled_at: float | None = None,
               repeat_seconds: int | None = None, created_by: str = "user") -> dict:
        goal = (goal or "").strip()
        if not goal:
            raise ValueError("Görev hedefi boş olamaz")
        if len(goal) > 2000:
            raise ValueError("Görev en fazla 2000 karakter olabilir")
        if not 1 <= int(priority) <= 5:
            raise ValueError("Öncelik 1 (en yüksek) ile 5 arasında olmalı")
        if assignee:
            assignee = self.office.resolve(assignee)
        if repeat_seconds is not None and int(repeat_seconds) < 3600:
            raise ValueError("Tekrarlanan görev aralığı en az 1 saat olmalı")
        t = time.time()
        job_id = self.memory.execute(
            "INSERT INTO jobs(title, input, status, priority, assignee, created_by, max_attempts, scheduled_at, "
            "repeat_seconds, created_at, updated_at) VALUES (?,?, 'queued', ?,?,?,?,?,?,?,?)",
            (goal[:120], goal, int(priority), assignee, created_by, self.max_attempts, scheduled_at,
             int(repeat_seconds) if repeat_seconds else None, t, t))
        self.memory.event("gorev", "yeni görev", {"gorev": job_id, "oncelik": priority, "kaynak": created_by})
        self._wake.set()
        return self.job(job_id)

    def _update(self, job_id: int, **fields):
        fields["updated_at"] = time.time()
        cols = ", ".join(f"{k}=?" for k in fields)
        self.memory.execute(f"UPDATE jobs SET {cols} WHERE id=?", list(fields.values()) + [job_id])

    def pause(self, job_id: int) -> dict:
        job = self.job(job_id)
        if job["status"] not in ("queued", "running", "waiting_approval"):
            raise ValueError(f"'{job['status']}' durumundaki görev duraklatılamaz")
        self._update(job_id, status="paused")
        return self.job(job_id)

    def resume(self, job_id: int) -> dict:
        job = self.job(job_id)
        if job["status"] != "paused":
            raise ValueError("Yalnızca duraklatılmış görev devam ettirilebilir")
        self._update(job_id, status="queued", scheduled_at=None)
        self._wake.set()
        return self.job(job_id)

    def cancel(self, job_id: int) -> dict:
        job = self.job(job_id)
        if job["status"] in FINAL:
            raise ValueError("Görev zaten bitmiş")
        with self.memory.transaction() as db:
            db.execute("UPDATE jobs SET status='cancelled', finished_at=?, updated_at=? WHERE id=?",
                       (time.time(), time.time(), job_id))
            db.execute("UPDATE jobs SET status='cancelled', updated_at=? WHERE parent_id=? AND status NOT IN "
                       "('done','failed','cancelled')", (time.time(), job_id))
        return self.job(job_id)

    def retry(self, job_id: int) -> dict:
        job = self.job(job_id)
        if job["status"] not in ("failed", "cancelled"):
            raise ValueError("Yalnızca başarısız veya iptal edilmiş görev yeniden denenebilir")
        with self.memory.transaction() as db:
            db.execute("UPDATE jobs SET status='queued', attempts=0, error=NULL, finished_at=NULL, scheduled_at=NULL, "
                       "updated_at=? WHERE id=?", (time.time(), job_id))
            db.execute("UPDATE jobs SET status='queued', error=NULL, updated_at=? WHERE parent_id=? AND status IN "
                       "('failed','cancelled','waiting_approval')", (time.time(), job_id))
        self._wake.set()
        return self.job(job_id)

    def approval_finished(self, approval_id: int, ok: bool, output: str):
        """Onaylanan/reddedilen araç sonucu bekleyen alt göreve işlenir; ana görev kaldığı yerden devam eder."""
        child = self.memory.one("SELECT * FROM jobs WHERE approval_id=? AND status='waiting_approval'", (approval_id,))
        if not child:
            return None
        self._update(child["id"], status="done" if ok else "failed", result=output[:4000] if ok else None,
                     error=None if ok else output[:1000], finished_at=time.time())
        parent = self.memory.one("SELECT * FROM jobs WHERE id=?", (child["parent_id"],))
        if parent and parent["status"] == "waiting_approval":
            self._update(parent["id"], status="queued", scheduled_at=None)
            self._wake.set()
        return child["id"]

    def recover(self):
        """Başlangıçta yarım kalan ('running') görevler güvenli şekilde yeniden kuyruğa alınır."""
        for row in self.memory.query("SELECT * FROM jobs WHERE status='running'"):
            if row["parent_id"]:
                self._update(row["id"], status="queued")
            elif row["attempts"] < row["max_attempts"]:
                self._update(row["id"], status="queued", error="yeniden başlatma sonrası devam")
            else:
                self._update(row["id"], status="failed", error="yeniden başlatmada yarım kaldı", finished_at=time.time())

    # -- yürütme ------------------------------------------------------------------------------
    def next_job(self) -> dict | None:
        autonomous = bool(self.config and self.config.autonomous_enabled)
        sql = ("SELECT * FROM jobs WHERE parent_id IS NULL AND status='queued' AND (scheduled_at IS NULL OR scheduled_at<=?)"
               + ("" if autonomous else " AND created_by!='self'") + " ORDER BY priority, id LIMIT 1")
        return self.memory.one(sql, (time.time(),))

    def run_next(self) -> int | None:
        job = self.next_job()
        if not job:
            return None
        try:
            self.guardian.check_new_task()  # %85 sistem RAM / bütçe: yeni ağır görev başlatılmaz
        except Busy as exc:
            if str(exc) != self.last_block:
                self.memory.event("gorev", "görev bekletildi", {"gorev": job["id"], "neden": str(exc)})
            self.last_block = str(exc)
            return None
        self.last_block = ""
        self.run(job["id"])
        return job["id"]

    def _status(self, job_id: int) -> str:
        return self.memory.one("SELECT status FROM jobs WHERE id=?", (job_id,))["status"]

    def plan(self, goal: str, assignee: str | None) -> list[tuple[str, str]]:
        if assignee:
            return [(assignee, goal)]
        roster = "\n".join(f"- {e.id}: {e.title} ({', '.join(e.expertise[:4])})" for e in self.office.specialists())
        with self.states.activity("emre", "thinking", f"Planlama: {goal[:60]}"):
            text = self.engine.chat([
                {"role": "system", "content": self.office.prompt("emre")},
                {"role": "user", "content": f"Hedef: {goal}\nUzmanlar:\n{roster}\nBu hedefi en fazla {MAX_SUBTASKS} alt "
                                            "göreve ayır ve her birini en uygun uzmana ata. Her satır tam olarak şu biçimde "
                                            "olsun: 1. [uzman_kimliği] alt görev. Başka bir şey yazma."}],
                max_tokens=300, temperature=0.2)["text"]
        steps = []
        for line in text.splitlines():
            match = PLAN_LINE.match(line)
            if match:
                who, what = match.group(1).strip().lower(), match.group(2).strip()
                try:
                    who = self.office.resolve(who)
                    if who in ("emre", "berfin"):
                        who = self.office.route(what)
                except KeyError:
                    who = self.office.route(what)
                steps.append((who, what))
        if not steps:
            from ..agent.agent import parse_plan
            steps = [(self.office.route(s), s) for s in parse_plan(text)]
        return steps[:MAX_SUBTASKS] or [(self.office.route(goal), goal)]

    def run(self, job_id: int):
        job = self.job(job_id)
        self.current = job_id
        self._update(job_id, status="running", started_at=job["started_at"] or time.time(), attempts=job["attempts"] + 1)
        self.states.set("berfin", "working", f"Görev #{job_id} takibi", job_id)
        try:
            if not (self.engine.runtime_available() and self.engine.default_model()):
                raise RuntimeError("Görevler için kurulu bir dil modeli gerekir (Modeller ekranı)")
            if not job["subtasks"]:
                steps = self.plan(job["input"], job["assignee"])
                t = time.time()
                for who, what in steps:
                    self.memory.execute(
                        "INSERT INTO jobs(title, input, status, priority, assignee, parent_id, created_by, max_attempts, "
                        "created_at, updated_at) VALUES (?,?, 'queued', ?,?,?, 'plan', 1, ?, ?)",
                        (what[:120], what, job["priority"], who, job_id, t, t))
                self._update(job_id, plan=json.dumps([{"uzman": w, "gorev": s} for w, s in steps], ensure_ascii=False))
                self.memory.event("gorev", "plan", {"gorev": job_id, "alt_gorev": len(steps)})
            while True:
                status = self._status(job_id)
                if status in ("paused", "cancelled"):
                    self.memory.event("gorev", f"görev {status}", {"gorev": job_id})
                    return
                child = self.memory.one("SELECT * FROM jobs WHERE parent_id=? AND status='queued' ORDER BY id LIMIT 1",
                                        (job_id,))
                if not child:
                    break
                done = self.memory.query("SELECT assignee, title, result FROM jobs WHERE parent_id=? AND status='done' "
                                         "ORDER BY id", (job_id,))
                context = "\n".join(f"{d['assignee']}: {d['title']} -> {(d['result'] or '')[:400]}" for d in done)[-3000:]
                self._update(child["id"], status="running", started_at=time.time(), attempts=child["attempts"] + 1)
                with self.states.activity(child["assignee"], "working", child["title"][:80], job_id):
                    outcome = self.agent.execute_step(child["assignee"], job["input"], child["input"], context)
                if outcome.get("blocked"):
                    self._update(child["id"], status="waiting_approval", approval_id=outcome.get("approval_id"),
                                 result=outcome["text"][:2000])
                    self._update(job_id, status="waiting_approval")
                    self.states.set(child["assignee"], "waiting", f"Onay bekleniyor: {child['title'][:60]}", job_id)
                    return
                self._update(child["id"], status="done", result=outcome["text"][:4000], finished_at=time.time())
                self.academy.record_task_outcome(child["input"], True, outcome["text"][:300], child["assignee"])
            self._finish(job_id)
        except (EngineError, Busy, TimeoutError) as exc:
            job = self.job(job_id)
            self.memory.execute("UPDATE jobs SET status='queued' WHERE parent_id=? AND status='running'", (job_id,))
            if job["attempts"] < job["max_attempts"] and self._status(job_id) == "running":
                self._update(job_id, status="queued", error=f"geçici hata, yeniden denenecek: {exc}",
                             scheduled_at=time.time() + self.retry_delay)
                self.memory.event("gorev", "yeniden deneme", {"gorev": job_id, "hata": str(exc)[:200]})
            elif self._status(job_id) == "running":
                self._fail(job_id, str(exc))
        except Exception as exc:  # Kalıcı hata: görev başarısız; ana süreç etkilenmez.
            log.exception("Görev #%s başarısız", job_id)
            self.memory.execute("UPDATE jobs SET status='failed', error=? WHERE parent_id=? AND status='running'",
                                (str(exc)[:500], job_id))
            self._fail(job_id, str(exc))
        finally:
            self.current = None
            self.states.set("berfin", "idle")

    def _fail(self, job_id: int, error: str):
        self._update(job_id, status="failed", error=error[:1000], finished_at=time.time())
        self.academy.record_task_outcome(self.job(job_id)["input"], False, error)

    def _finish(self, job_id: int):
        job = self.job(job_id)
        subtasks = job["subtasks"]
        failed = [s for s in subtasks if s["status"] != "done"]
        lines = [f"{i}. [{s['assignee']}] {s['title']}: {s['status']}\n   → {(s['result'] or s['error'] or '')[:600]}"
                 for i, s in enumerate(subtasks, 1)]
        summary = "\n".join(lines)
        try:
            with self.states.activity("berfin", "thinking", f"Görev #{job_id} raporu"):
                report = self.engine.chat([
                    {"role": "system", "content": self.office.prompt("berfin")},
                    {"role": "user", "content": f"Görev: {job['input']}\nUzman sonuçları:\n{summary}\nKullanıcıya kısa bir "
                                                "sonuç raporu yaz: ne yapıldı, sonuç, varsa eksikler."}],
                    max_tokens=350, temperature=0.3)["text"]
        except (EngineError, Busy):
            report = ""
        result = (f"BERFİN raporu:\n{report}\n\nAyrıntı:\n{summary}" if report else summary)[:8000]
        status = "failed" if failed and len(failed) == len(subtasks) else "done"
        self._update(job_id, status=status, result=result, finished_at=time.time(),
                     error=None if status == "done" else "alt görevler tamamlanamadı")
        self.academy.record_task_outcome(job["input"], status == "done", summary[:300], job["assignee"])
        if status == "done":
            for who in {s["assignee"] for s in subtasks} | {"emre", "berfin"}:
                self.states.set(who, "celebrating", f"Görev #{job_id} tamamlandı", job_id)
        if job["repeat_seconds"]:
            self.submit(job["input"], job["priority"], job["assignee"], time.time() + job["repeat_seconds"],
                        job["repeat_seconds"], "schedule")

    # -- arka plan işçisi ----------------------------------------------------------------------
    def start(self):
        self.recover()
        self._thread = threading.Thread(target=self._loop, name="alodbe-tasks", daemon=True)
        self._thread.start()

    def stop(self):
        self._stop.set()
        self._wake.set()

    def _loop(self):
        while not self._stop.is_set():
            try:
                ran = self.run_next()
            except Exception:  # İşçi döngüsü hiçbir koşulda ana süreci düşürmez.
                log.exception("Görev işçisi hatası")
                ran = None
            if ran is None:
                self._wake.wait(5)
                self._wake.clear()

    def status(self) -> dict:
        counts = {r["status"]: r["n"] for r in self.memory.query(
            "SELECT status, count(*) AS n FROM jobs WHERE parent_id IS NULL GROUP BY status")}
        return {"current": self.current, "counts": counts, "blocked_reason": self.last_block or None,
                "worker_alive": bool(self._thread and self._thread.is_alive()),
                "self_tasks_enabled": bool(self.config and self.config.autonomous_enabled)}
