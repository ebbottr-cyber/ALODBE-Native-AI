"""Akademi tekrar sırası, gece çalışması ve tamamlanan sınavların karşılaştırması."""
from __future__ import annotations

import datetime as dt
import json
import time

from ..guardian.guardian import Busy
from . import month


def next_lesson(memory, night=None):
    """Her ajan için geçmediği ilk mevcut seviye. En uzun süredir bekleyene öncelik."""
    return memory.one("""
        WITH levels AS (
            SELECT DISTINCT q.agent, q.level FROM exam_questions q
            WHERE EXISTS (
                SELECT 1 FROM training_items i JOIN training_packs p ON p.id=i.pack_id
                JOIN facts f ON f.id=i.fact_id
                WHERE i.agent=q.agent AND i.level=q.level AND i.status='approved' AND p.status='approved'
                AND f.active=1 AND f.superseded_by IS NULL AND (f.expires_at IS NULL OR f.expires_at>?)
            )
        ), candidates AS (
            SELECT l.agent, l.level, r.id AS previous_id, r.score AS previous_score,
                   (SELECT max(a.id) FROM exam_runs a WHERE a.agent=l.agent) AS last_attempt
            FROM levels l LEFT JOIN exam_runs r ON r.id=(
                SELECT max(id) FROM exam_runs WHERE agent=l.agent AND level=l.level AND status='done'
            )
            WHERE coalesce(r.passed,0)=0 AND NOT EXISTS (
                SELECT 1 FROM exam_runs a JOIN maintenance m ON m.key='review:' || a.id
                WHERE a.agent=l.agent AND m.value=?
            )
        )
        SELECT * FROM candidates c WHERE level=(SELECT min(level) FROM candidates WHERE agent=c.agent)
        ORDER BY last_attempt, level, agent LIMIT 1
    """, (time.time(), night))


def comparisons(memory, since=0, until=None):
    """Sadece aynı model, aynı ajan ve aynı soru kümesindeki bitmiş koşuları eşleştir."""
    rows = memory.query("""
        WITH history AS (
            SELECT r.id, agent, level, model, score, finished_at, total, passed,
                   lag(id) OVER (PARTITION BY agent,level,model ORDER BY id) AS prev
            FROM exam_runs r WHERE status='done' AND score IS NOT NULL
        )
        SELECT h.*, p.score AS before_score FROM history h
        LEFT JOIN exam_runs p ON p.id=h.prev AND h.total=p.total AND h.model IS NOT NULL
            AND NOT EXISTS (SELECT question_id FROM exam_answers WHERE run_id=h.id
                            EXCEPT SELECT question_id FROM exam_answers WHERE run_id=p.id)
        WHERE h.finished_at>=? AND h.finished_at<? ORDER BY h.id DESC LIMIT 50
    """, (since, until if until is not None else time.time()+1))
    for row in rows:
        before = row["before_score"]
        row["delta"] = round(100 * (row["score"] - before), 1) if before is not None else None
    return rows


def schedule_practice(training, night=None):
    memory = training.memory
    with training._control:
        if memory.one("SELECT id FROM exam_runs WHERE status IN ('queued','running') LIMIT 1"):
            raise Busy("Önce mevcut sınavın tamamlanmasını bekleyin.")
        plan = month.select(memory, night) if night else None
        lesson = plan or next_lesson(memory, night)
        if not lesson:
            raise ValueError("Onaylı eğitim kaydı olan, geçilmemiş bir seviye bulunamadı.")
        return training.schedule_exam(lesson["agent"], lesson["level"], review=True, night=night, course=plan)


class NightStudy:
    """Ayrı, kullanıcı tarafından istenen yerel program. Genel otonom modu açmaz."""
    def __init__(self, training):
        self.training = training
        self.memory = training.memory

    def status(self):
        return {"enabled": self.memory.get_maintenance("night_study") != "0",
                "last_day": self.memory.get_maintenance("night_day"),
                "last_id": self.memory.get_maintenance("night_id")}

    def enable(self, enabled):
        with self.training._control:
            self.memory.set_maintenance("night_study", "1" if enabled else "0")
            if not enabled:
                rid = self.memory.get_maintenance("night_id")
                if rid and self.training.run(int(rid))["status"] in ("queued", "running"):
                    self.training.cancel(int(rid))
        return self.status()

    def tick(self, now=None):
        now = now or dt.datetime.now()
        day = now.date().isoformat()
        self._publish_due(now)
        if not 1 <= now.hour < 5:
            return None
        with self.training._control:
            if not self.status()["enabled"]:
                return None
            marker = "night_pending:" + day
            def note(reason):
                if self.memory.get_maintenance(marker) != reason:
                    self.memory.set_maintenance(marker, reason)

            note_if_new = self.memory.get_maintenance(marker) is None
            if note_if_new:
                note("Gece programı başladı.")
            if now.timestamp() < float(self.memory.get_maintenance("night_next") or 0):
                return None
            engine = self.training.engine
            if not engine.runtime_available() or not engine.default_model():
                return note("Model veya llama-server bulunamadı.")
            if self.memory.one("SELECT id FROM jobs WHERE status='running' OR (status='queued' AND "
                               "(scheduled_at IS NULL OR scheduled_at<=?)) LIMIT 1", (now.timestamp(),)):
                return note("Öncelikli görevler vardı.")
            guard = self.training.guardian
            if not guard.try_hold_inference():
                return note("Model meşguldü.")
            try:
                if guard.resources()["cpu_percent"] >= 70:
                    return note("İşlemci kullanımı yüksekti.")
                run = schedule_practice(self.training, night=day)
                self.memory.set_maintenance("night_next", str(now.timestamp() + 900))
                return run
            except (Busy, ValueError) as exc:
                return note(str(exc))
            finally:
                guard.release_inference()

    def _publish_due(self, now):
        # Sonradan başlayan sunucu da bekleyen gecenin özetini oluşturur.
        cutoff = now.date() if now.hour >= 7 else now.date() - dt.timedelta(days=1)
        for item in self.memory.query(
                "SELECT key,value FROM maintenance WHERE key GLOB 'night_pending:*' AND key<=? ORDER BY key",
                ("night_pending:" + cutoff.isoformat(),)):
            day = item["key"].split(":")[1]
            runs = self.memory.query(
                "SELECT r.id,r.agent,r.level,r.status,r.correct,r.answered,r.total,r.passed,r.score,"
                "r.started_at,r.finished_at,r.error FROM exam_runs r "
                "JOIN maintenance m ON m.key='review:' || r.id WHERE m.value=? ORDER BY r.id", (day,))
            if any(r["status"] in ("queued", "running") for r in runs):
                continue
            for r in runs:
                r["exercise"] = json.loads(self.memory.get_maintenance(f"exercise:{r['id']}") or "null")
                r["lessons"] = json.loads(self.memory.get_maintenance(f"studied:{r['id']}") or "[]")
                r["topics"] = [q["topic"] for q in self.memory.query(
                    "SELECT DISTINCT q.topic FROM exam_answers a JOIN exam_questions q ON q.id=a.question_id "
                    "WHERE a.run_id=? ORDER BY q.topic", (r["id"],))]
                r["repeat"] = [q["topic"] for q in self.memory.query(
                    "SELECT topic FROM retraining_plans WHERE run_id=? ORDER BY topic", (r["id"],))]
            report = {"day": day, "runs": runs, "reason": item["value"] if not runs else "",
                      "completed": sum(r["status"] == "done" for r in runs),
                      "passed": sum(r["passed"] == 1 for r in runs),
                      "lessons": sorted({t for r in runs for t in r["lessons"]})}
            with self.memory.transaction() as db:
                db.execute("INSERT OR IGNORE INTO maintenance(key,value) VALUES (?,?)",
                           ("morning:" + day, json.dumps(report, ensure_ascii=False)))
                db.execute("DELETE FROM maintenance WHERE key=?", (item["key"],))

    def reports(self, unread=False):
        where = ("AND NOT EXISTS (SELECT 1 FROM maintenance a WHERE a.key='read:' || m.key)"
                 if unread else "")
        rows = self.memory.query("SELECT m.value FROM maintenance m WHERE m.key GLOB 'morning:*' "
                                 + where + " ORDER BY m.key DESC LIMIT 30")
        return [json.loads(r["value"]) for r in rows]

    def acknowledge(self, day):
        day = dt.date.fromisoformat(day).isoformat()
        if not self.memory.get_maintenance("morning:" + day):
            raise KeyError("Sabah özeti bulunamadı")
        self.memory.set_maintenance("read:morning:" + day, "1")
        return {"day": day, "read": True}
