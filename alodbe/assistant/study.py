"""Kendi kendine eğitim döngüsü: sor, ölç, ders bul, dersi sına, ancak işe yararsa kullan.

Model ağırlığı, kaynak kod ve güvenlik kuralları değişmez. Ders metni modelin ürettiği bir şey değil, bilgi bankasındaki
bir bölümdür; ders yalnızca benzer soruda o bölümün öne alınmasını sağlar. Her adımın kanıtı saklanır ve ders kapatılabilir."""
from __future__ import annotations

import datetime as dt
import json
import logging
import threading
import time

from ..academy.training import grade_answer
from ..commerce.knowledge import terms
from ..guardian.guardian import Busy
from ..intelligence.engine import EngineError
from . import turkish

log = logging.getLogger("alodbe.assistant")
AREAS = {"gunluk": "Günlük yaşam", "turkce": "Türkçe", "eticaret": "E-ticaret", "duzeltme": "Sizin düzeltmeleriniz"}
SPACING = [3, 7, 21, 45]  # art arda doğru sayısına göre tekrar aralığı (gün)
NIGHT_LIMIT = 12
SYSTEM = "Sen ALODBE'nin kişisel asistanısın. Soruyu iki üç cümleyle, doğru ve anlaşılır biçimde Türkçe yanıtla. Emin olmadığını söyle, uydurma.\n" + turkish.STYLE


class SelfStudy:
    def __init__(self, assistant):
        self.a, self.memory = assistant, assistant.memory
        self._stop, self._thread, self._lock = threading.Event(), None, threading.Lock()
        self.running, self.last_error = None, ""

    # -- soru seçimi
    def questions(self) -> list[dict]:
        found = list(self.a.knowledge.practice)
        if self.a.commerce:
            found += [q | {"area": "eticaret"} for q in self.a.commerce.knowledge.exam]
        for e in self.memory.query("SELECT id, question, correct_answer FROM errors ORDER BY id DESC LIMIT 40"):
            words = list(dict.fromkeys(w for w in terms(e["correct_answer"]) if len(w) >= 3))[:12]
            if words:
                found.append({"id": f"duzeltme.{e['id']}", "area": "duzeltme", "doc": "", "question": e["question"], "reference": e["correct_answer"],
                              "keywords": words, "min_hits": max(1, round(len(words) * .6))})
        return found

    def _due(self, qid: str) -> float:
        rows = self.memory.query("SELECT at, first_ok FROM assistant_practice WHERE question_id=? ORDER BY id DESC LIMIT 5", (qid,))
        if not rows:
            return 0
        streak = next((i for i, r in enumerate(rows) if not r["first_ok"]), len(rows))
        return rows[0]["at"] + 86400 * (SPACING[min(streak, len(SPACING)) - 1] if streak else 1)

    def next(self, now: float, only_due: bool = True, skip=()) -> dict | None:
        """Sizin düzeltmeleriniz önce; sonra süresi en çok geçmiş soru, alanlar dönüşümlü."""
        last = {r["area"]: r["at"] for r in self.memory.query("SELECT area, max(at) AS at FROM assistant_practice GROUP BY area")}
        ready = [(self._due(q["id"]), q) for q in self.questions() if q["id"] not in skip]
        if only_due:
            ready = [x for x in ready if x[0] <= now]
        ready.sort(key=lambda x: (x[0] > now, x[1]["area"] != "duzeltme", last.get(x[1]["area"], 0), x[0], x[1]["id"]))
        return ready[0][1] if ready else None

    # -- tek soru
    def _ask(self, q: dict, pinned: list[dict] = ()) -> tuple[bool, str, list[dict]]:
        context = self.a.context(q["question"], pinned=pinned, force=q["area"] if q["area"] != "duzeltme" else None)
        if q["area"] == "duzeltme":
            context += "\n\nKullanıcının önceki düzeltmeleri:\n" + "\n".join(f"- {e['correct_answer'][:300]}" for e in self.a.academy.relevant_errors(q["question"]))
        text = self.a.engine.chat([{"role": "system", "content": SYSTEM + "\n\n" + context}, {"role": "user", "content": q["question"]}],
                                  max_tokens=220, temperature=.2)["text"]
        # Yazım yanlışı doğruluk puanını etkilemez, ayrıca sayılır.
        _, issues = turkish.polish(text, q["question"])
        return grade_answer(text, q["keywords"], q["reference"], q["min_hits"])[1], text, issues

    def _base(self, area: str):
        return self.a.commerce.knowledge if area == "eticaret" else self.a.knowledge

    def _control(self, q: dict) -> dict | None:
        """Dersin başka soruyu bozmadığını ölçen, çalışmada ders kaynağı olmayan soru."""
        if q["area"] != "eticaret":
            return next((x for x in self.a.knowledge.exam if x["doc"] == q["doc"]), None)
        rest = [x for x in self.a.commerce.knowledge.exam if x["id"] != q["id"]]
        words = set(terms(q["question"]))
        return max(rest, key=lambda x: len(words & set(terms(x["question"])))) | {"area": "eticaret"} if rest else None

    def study(self, q: dict, source: str = "elle") -> dict:
        ok, answer, issues = self._ask(q)
        first, final, lesson_id, detail = ok, ok, None, "Doğru yanıtladı."
        self.a.log_language(issues, reply=False)
        if not ok and q["area"] == "duzeltme":
            detail = "Düzeltmenizi hâlâ tam uygulayamadı; düzeltmeyi daha kısa ve net yazmak yardımcı olur."
        elif not ok:
            chunks = [c for c in self._base(q["area"]).chunks if c["doc"] == q["doc"]]
            goal = set(terms(q["question"] + " " + q["reference"]))
            chunk = max(chunks, key=lambda c: len(goal & set(c["terms"])))
            fixed, second, _ = self._ask(q, [chunk])
            if not fixed:
                detail = "Doğru bilgi önüne konunca da yanıtlayamadı; ders eklenmedi."
            else:
                answer, final = second, True
                control = self._control(q)
                after = self._ask(control, [chunk])[0] if control else True
                harm = not after and self._ask(control)[0]
                detail = "Ders denendi, başka bir soruyu bozduğu için reddedildi." if harm else "Ders bulundu, sınandı ve etkinleştirildi."
                lesson_id = self._save_lesson(q, chunk, "reddedildi" if harm else "etkin", {
                    "once": False, "sonra": True, "kontrol_sorusu": control and control["question"], "kontrol_sonucu": after})
        pid = self.memory.execute(
            "INSERT INTO assistant_practice(at, source, area, question_id, question, answer, first_ok, final_ok, language_issues, lesson_id, detail, model) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?)", (time.time(), source, q["area"], q["id"], q["question"], answer[:1500], int(first), int(final), len(issues),
                                                 lesson_id, detail, self.a.engine.default_model()))
        return {"id": pid, "question": q["question"], "first_ok": first, "final_ok": final, "detail": detail, "lesson_id": lesson_id}

    def _save_lesson(self, q, chunk, status, evidence) -> int:
        self.memory.execute("UPDATE assistant_lessons SET status='kapali' WHERE question_id=? AND status='etkin'", (q["id"],))
        return self.memory.execute("INSERT INTO assistant_lessons(area, question_id, title, chunk, triggers, status, evidence, created_at) VALUES (?,?,?,?,?,?,?,?)",
                                   (q["area"], q["id"], chunk["title"], chunk["text"], json.dumps(sorted(set(terms(q["question"])))), status,
                                    json.dumps(evidence, ensure_ascii=False), time.time()))

    def pinned(self, text: str, area: str) -> list[dict]:
        """Etkin derslerden bu soruya benzeyenler. Bilgi bankasından çıkarılmış metin kullanılmaz."""
        words, found = set(terms(text)), []
        for row in self.memory.query("SELECT chunk, triggers FROM assistant_lessons WHERE status='etkin' AND area=? ORDER BY id DESC LIMIT 300", (area,)):
            triggers = set(json.loads(row["triggers"]))
            share = len(words & triggers) / max(1, len(triggers))
            if share >= .6 and len(words & triggers) >= 2:
                found.append((share, row["chunk"]))
        texts = [t for _, t in sorted(found, key=lambda x: -x[0])]
        return [c for t in texts[:1] for c in self._base(area).chunks if c["text"] == t]

    def set_lesson(self, lesson_id: int, active: bool) -> None:
        row = self.memory.one("SELECT status FROM assistant_lessons WHERE id=?", (lesson_id,))
        if not row:
            raise KeyError("Ders bulunamadı")
        if active and row["status"] == "reddedildi":
            raise ValueError("Sınavı geçemeyen ders etkinleştirilemez")
        self.memory.execute("UPDATE assistant_lessons SET status=? WHERE id=? AND status<>'reddedildi'", ("etkin" if active else "kapali", lesson_id))

    # -- çalıştırma
    def enabled(self) -> bool:
        return self.memory.get_maintenance("self_study") != "0"

    def enable(self, on: bool) -> None:
        self.memory.set_maintenance("self_study", "1" if on else "0")
        if not on:
            self._stop.set()

    def start(self, count: int, source: str = "elle", only_due: bool = False) -> None:
        if not (self.a.engine.runtime_available() and self.a.engine.default_model()):
            raise ValueError("Kendi kendine eğitim için önce bir dil modeli kurun")
        with self._lock:
            if self._thread and self._thread.is_alive():
                raise Busy("Çalışma zaten sürüyor")
            self._stop.clear()
            self.last_error = ""
            self.running = {"source": source, "done": 0, "total": count, "question": ""}
            self._thread = threading.Thread(target=self._run, args=(count, source, only_due), name="alodbe-ozegitim", daemon=True)
            self._thread.start()

    def _run(self, count, source, only_due):
        seen = set()
        try:
            for _ in range(count):
                q = self.next(time.time(), only_due, seen)
                if self._stop.is_set() or not q:
                    break
                seen.add(q["id"])
                self.running["question"] = q["question"]
                self.a.guardian.check_new_task()
                self.study(q, source)
                self.running["done"] += 1
        except (Busy, EngineError, TimeoutError) as exc:
            self.last_error = str(exc)
        except Exception as exc:  # iş parçacığı sessizce ölmesin
            if not self._stop.is_set():
                self.last_error = f"Beklenmeyen hata: {exc}"
                log.exception("Kendi kendine eğitim durdu")
        finally:
            self.running = None

    def stop(self, wait: float = 0) -> None:
        self._stop.set()
        if wait and self._thread:
            self._thread.join(wait)

    def tick(self, now: dt.datetime | None = None) -> bool:
        """Gece 01.00-06.00: dakikada en çok bir soru. Kullanıcı işi, sınav, yüksek CPU veya RAM varsa bekler."""
        now = now or dt.datetime.now()
        if not 1 <= now.hour < 6 or not self.enabled() or self.running:
            return False
        if not (self.a.engine.runtime_available() and self.a.engine.default_model()):
            return False
        midnight = dt.datetime.combine(now.date(), dt.time()).timestamp()
        if self.memory.one("SELECT count(*) AS n FROM assistant_practice WHERE source='gece' AND at>=?", (midnight,))["n"] >= NIGHT_LIMIT:
            return False
        if self.memory.one("SELECT id FROM jobs WHERE status='running' OR (status='queued' AND (scheduled_at IS NULL OR scheduled_at<=?)) LIMIT 1", (now.timestamp(),)) or \
                self.memory.one("SELECT id FROM exam_runs WHERE status IN ('queued','running') LIMIT 1") or \
                self.memory.one("SELECT id FROM messages WHERE created_at>? LIMIT 1", (now.timestamp() - 900,)):
            return False
        guard = self.a.guardian
        if not guard.try_hold_inference():
            return False
        guard.release_inference()
        if guard.resources()["cpu_percent"] >= 70 or not self.next(now.timestamp()):
            return False
        self.start(1, "gece", True)
        return True

    # -- ölçüm
    def exam(self) -> dict:
        """Ayrı sınav soruları: ders üretmez, yalnızca ölçer (çalışma sırasında dersin zararını denetlemek için de sorulur)."""
        rows = []
        for q in self.a.knowledge.exam:
            ok, answer, issues = self._ask(q)
            rows.append({"id": q["id"], "area": q["area"], "question": q["question"], "answer": answer[:600], "ok": ok, "language_issues": [i["code"] for i in issues]})
        return {"total": len(rows), "correct": sum(r["ok"] for r in rows), "clean_language": sum(not r["language_issues"] for r in rows), "rows": rows}

    def status(self) -> dict:
        areas = []
        bank = self.questions()
        for area, label in AREAS.items():
            rows = self.memory.query("SELECT question_id, first_ok, id FROM assistant_practice WHERE area=? ORDER BY id", (area,))
            first, last = {}, {}
            for r in rows:
                first.setdefault(r["question_id"], r["first_ok"])
                last[r["question_id"]] = r["first_ok"]
            again = [k for k in first if sum(r["question_id"] == k for r in rows) > 1]
            areas.append({"id": area, "name": label, "questions": sum(q["area"] == area for q in bank), "practised": len(first), "attempts": len(rows),
                          "correct_now": sum(last.values()), "repeated": len(again), "repeated_first": sum(first[k] for k in again), "repeated_now": sum(last[k] for k in again)})
        lessons = [dict(r) | {"evidence": json.loads(r["evidence"]), "area_name": AREAS[r["area"]]} for r in self.memory.query(
            "SELECT id, area, question_id, title, chunk, status, evidence, created_at FROM assistant_lessons ORDER BY id DESC LIMIT 100")]
        recent = [dict(r) | {"area_name": AREAS[r["area"]]} for r in self.memory.query(
            "SELECT id, at, source, area, question, answer, first_ok, final_ok, language_issues, detail FROM assistant_practice ORDER BY id DESC LIMIT 30")]
        return {"enabled": self.enabled(), "running": self.running, "last_error": self.last_error, "night_limit": NIGHT_LIMIT,
                "model_ready": bool(self.a.engine.runtime_available() and self.a.engine.default_model()), "areas": areas, "lessons": lessons, "recent": recent}
