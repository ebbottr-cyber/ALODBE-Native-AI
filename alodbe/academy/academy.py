"""ALODBE Academy: öğrenme hattı.

Araştırma → Bilgi toplama → Kaynak doğrulama → Hafızaya kaydetme → Beceri geliştirme →
İzole test → Değerlendirme → Onay → Kullanıma alma.

Öğrenme model ağırlıklarını değiştirmez: bilgi, tercih, ders ve beceri (metin prosedürü)
olarak SQLite hafızasına yazılır. Beceriler kod değildir ve çalıştırılmaz; yalnızca izole
testten geçip kullanıcı onayı aldıktan sonra sistem istemine eklenir.
"""
from __future__ import annotations

import datetime as dt
import json
import re
import time
from pathlib import Path

STAGES = ("arastirma", "toplama", "dogrulama", "hafiza", "beceri", "test", "degerlendirme", "onay", "kullanim")
URL = re.compile(r"^https?://", re.IGNORECASE)
NAME = re.compile(r"^(?:[Bb]enim\s+)?(?:[Aa]d[ıi]m|[İi]smim)\s+([A-ZÇĞİÖŞÜ][\wçğıöşüÇĞİÖŞÜ'-]{1,40})", re.UNICODE)
ADDRESS = re.compile(r"bana\s+[\"']?([\wçğıöşüÇĞİÖŞÜ ]{2,40}?)[\"']?\s+diye\s+hitap\s+et", re.IGNORECASE)
SHORT = re.compile(r"\b(daha\s+)?k[ıi]sa\s+(cevap|yan[ıi]t)", re.IGNORECASE)
LONG = re.compile(r"\b(daha\s+)?(detayl[ıi]|ayr[ıi]nt[ıi]l[ıi])\s+(cevap|yan[ıi]t|anlat)", re.IGNORECASE)


def tr_lower(text: str) -> str:
    return text.replace("I", "ı").replace("İ", "i").lower()


class Academy:
    def __init__(self, memory, engine, reports_dir: Path):
        self.memory = memory
        self.engine = engine
        self.reports_dir = Path(reports_dir)

    # -- tercih ve deneyim ------------------------------------------------------------
    def observe_user_message(self, text: str, message_id: int) -> list[dict]:
        """Açık ifadelerden tercih öğrenir; tahmin yürütmez."""
        learned = []
        source = f"mesaj #{message_id}"
        if match := NAME.match(text.strip()):
            learned.append(("ad", match.group(1)))
        if match := ADDRESS.search(text):
            learned.append(("hitap", match.group(1).strip()))
        if SHORT.search(text):
            learned.append(("cevap_uzunlugu", "kısa"))
        elif LONG.search(text):
            learned.append(("cevap_uzunlugu", "ayrıntılı"))
        for key, value in learned:
            self.memory.set_preference(key, value, source)
            self.memory.event("hafiza", f"tercih: {key}", {"deger": value, "kaynak": source})
        return [{"key": k, "value": v} for k, v in learned]

    def record_feedback(self, message_id: int, positive: bool, note: str = "") -> dict:
        message = self.memory.message(message_id)
        if not message or message["role"] != "assistant":
            raise KeyError("Asistan mesajı bulunamadı")
        self.memory.set_feedback(message_id, 1 if positive else -1, note)
        question = self.memory.one("SELECT content FROM messages WHERE conversation_id=? AND id<? AND role='user' "
                                   "ORDER BY id DESC LIMIT 1", (message["conversation_id"], message_id))
        task = question["content"] if question else "(soru bulunamadı)"
        if positive:
            lesson = note or f"Beğenilen cevap yaklaşımı: {message['content'][:200]}"
            kind = "success"
        else:
            lesson = note or "Bu cevap beğenilmedi; benzer sorularda daha dikkatli ve doğrulanabilir cevap ver."
            kind = "failure"
        lesson_id = self.memory.add_lesson(kind, task, lesson, message_id)
        self.memory.event("degerlendirme", f"geri bildirim #{message_id}", {"olumlu": positive, "ders": lesson_id})
        return {"lesson_id": lesson_id, "kind": kind}

    def record_task_outcome(self, goal: str, ok: bool, detail: str):
        lesson = (f"Başarılı görev yaklaşımı: {detail[:300]}" if ok else f"Görev başarısız oldu: {detail[:300]}")
        self.memory.add_lesson("success" if ok else "failure", goal, lesson)
        self.memory.event("degerlendirme", "görev", {"hedef": goal[:200], "basarili": ok})

    # -- bilgi hattı ---------------------------------------------------------------------
    def ingest_knowledge(self, topic: str, content: str, source: str) -> dict:
        t = time.time()
        self.memory.event("arastirma", topic, {"kaynak": source})
        item_id = self.memory.execute(
            "INSERT INTO research_items(topic, content, source, status, created_at, updated_at) "
            "VALUES (?,?,?, 'collected', ?, ?)", (topic[:200], content[:4000], source[:500], t, t))
        self.memory.event("toplama", topic, {"kayit": item_id})
        if URL.match(source):
            note = "Web kaynağı: kullanıcı doğrulaması bekleniyor (Akademi sekmesi)."
            self.memory.execute("UPDATE research_items SET note=? WHERE id=?", (note, item_id))
            return {"id": item_id, "status": "collected", "note": note}
        return self.verify_research(item_id, True, "Kaynak kullanıcı tarafından verildi")

    def verify_research(self, item_id: int, verified: bool, note: str = "") -> dict:
        item = self.memory.one("SELECT * FROM research_items WHERE id=?", (item_id,))
        if not item:
            raise KeyError("Araştırma kaydı bulunamadı")
        if item["status"] != "collected":
            raise ValueError(f"Kayıt zaten '{item['status']}' durumunda")
        self.memory.event("dogrulama", item["topic"], {"kayit": item_id, "dogrulandi": verified, "not": note})
        if not verified:
            self.memory.execute("UPDATE research_items SET status='rejected', note=?, updated_at=? WHERE id=?",
                                (note or "Doğrulanmadı", time.time(), item_id))
            return {"id": item_id, "status": "rejected", "note": note}
        source_type = "web" if URL.match(item["source"]) else "user"
        fact_id = self.memory.add_fact(f"{item['topic']}: {item['content']}", item["source"], source_type,
                                       confidence=1.0, verified=True)
        self.memory.execute("UPDATE research_items SET status='stored', note=?, fact_id=?, updated_at=? WHERE id=?",
                            (note, fact_id, time.time(), item_id))
        self.memory.event("hafiza", item["topic"], {"kayit": item_id, "bilgi": fact_id})
        return {"id": item_id, "status": "stored", "fact_id": fact_id, "note": note}

    def research_items(self, limit: int = 100) -> list[dict]:
        return self.memory.query("SELECT * FROM research_items ORDER BY id DESC LIMIT ?", (limit,))

    # -- beceriler ------------------------------------------------------------------------
    def create_skill(self, name: str, description: str, procedure: str, triggers: list[str],
                     tests: list[dict]) -> dict:
        name = re.sub(r"[^\wçğıöşü-]", "_", tr_lower(name.strip()))[:60]
        if not name or not procedure.strip():
            raise ValueError("Beceri adı ve prosedürü gerekli")
        triggers = [tr_lower(t.strip()) for t in triggers if t.strip()]
        if not triggers:
            raise ValueError("En az bir tetikleyici kelime gerekli")
        clean_tests = []
        for test in tests:
            expected = [e for e in test.get("beklenen", []) if str(e).strip()]
            if not str(test.get("girdi", "")).strip() or not expected:
                raise ValueError("Her testte 'girdi' ve en az bir 'beklenen' kelime olmalı")
            clean_tests.append({"girdi": str(test["girdi"]), "beklenen": [str(e) for e in expected]})
        if not clean_tests:
            raise ValueError("Beceri en az bir izole test içermeli")
        version = (self.memory.one("SELECT max(version) AS v FROM skills WHERE name=?", (name,))["v"] or 0) + 1
        t = time.time()
        skill_id = self.memory.execute(
            "INSERT INTO skills(name, version, description, procedure, triggers, tests, status, created_at, updated_at) "
            "VALUES (?,?,?,?,?,?, 'draft', ?, ?)",
            (name, version, description[:500], procedure[:4000], json.dumps(triggers, ensure_ascii=False),
             json.dumps(clean_tests, ensure_ascii=False), t, t))
        self.memory.event("beceri", name, {"surum": version, "durum": "draft"})
        return self.skill(skill_id)

    def draft_skill_with_model(self, topic: str) -> dict:
        """Model bir beceri taslağı önerir; taslak test ve onay olmadan kullanılmaz."""
        prompt = ("Aşağıdaki konu için bir asistan becerisi tasarla. Yalnızca JSON döndür: "
                  '{"ad": "...", "aciklama": "...", "prosedur": "adım adım talimat", '
                  '"tetikleyiciler": ["kelime"], "testler": [{"girdi": "örnek soru", "beklenen": ["kelime"]}]}'
                  f"\nKonu: {topic}")
        text = self.engine.chat([{"role": "user", "content": prompt}], temperature=0.3)["text"]
        start, end = text.find("{"), text.rfind("}")
        try:
            data = json.loads(text[start:end + 1])
        except ValueError as exc:
            raise ValueError("Model geçerli bir beceri taslağı üretmedi") from exc
        return self.create_skill(str(data.get("ad") or topic), str(data.get("aciklama") or topic),
                                 str(data.get("prosedur") or ""), list(data.get("tetikleyiciler") or [topic]),
                                 list(data.get("testler") or []))

    def skill(self, skill_id: int) -> dict:
        row = self.memory.one("SELECT * FROM skills WHERE id=?", (skill_id,))
        if not row:
            raise KeyError("Beceri bulunamadı")
        row["triggers"] = json.loads(row["triggers"])
        row["tests"] = json.loads(row["tests"])
        row["evaluation"] = json.loads(row["evaluation"]) if row["evaluation"] else None
        return row

    def skills(self) -> list[dict]:
        return [self.skill(r["id"]) for r in self.memory.query("SELECT id FROM skills ORDER BY name, version DESC")]

    def _transition(self, skill_id: int, allowed: tuple[str, ...], status: str, stage: str, evaluation=None):
        skill = self.skill(skill_id)
        if skill["status"] not in allowed:
            raise ValueError(f"Beceri '{skill['status']}' durumunda; bu işlem için {allowed} gerekli")
        params = [status, time.time()]
        sql = "UPDATE skills SET status=?, updated_at=?"
        if evaluation is not None:
            sql += ", evaluation=?"
            params.append(json.dumps(evaluation, ensure_ascii=False))
        self.memory.execute(sql + " WHERE id=?", params + [skill_id])
        self.memory.event(stage, skill["name"], {"surum": skill["version"], "durum": status})
        return self.skill(skill_id)

    def test_skill(self, skill_id: int) -> dict:
        """İzole test: hafıza, tercih ve araç olmadan, yalnızca beceri prosedürüyle çalışır."""
        skill = self.skill(skill_id)
        if skill["status"] not in ("draft", "failed", "tested"):
            raise ValueError("Yalnızca taslak veya başarısız beceriler test edilir")
        results = []
        for test in skill["tests"]:
            answer = self.engine.chat([
                {"role": "system", "content": "Türkçe cevap ver. Şu prosedürü uygula:\n" + skill["procedure"]},
                {"role": "user", "content": test["girdi"]}], temperature=0.2)
            text = tr_lower(answer["text"])
            missing = [e for e in test["beklenen"] if tr_lower(e) not in text]
            results.append({"girdi": test["girdi"], "gecti": not missing, "eksik": missing,
                            "cevap": answer["text"][:500], "sure_ms": answer["latency_ms"]})
        passed = sum(r["gecti"] for r in results)
        evaluation = {"gecen": passed, "toplam": len(results), "sonuclar": results, "zaman": time.time()}
        self.memory.event("test", skill["name"], {"surum": skill["version"], "gecen": passed, "toplam": len(results)})
        status = "tested" if passed == len(results) else "failed"
        return self._transition(skill_id, ("draft", "failed", "tested"), status, "degerlendirme", evaluation)

    def approve_skill(self, skill_id: int) -> dict:
        return self._transition(skill_id, ("tested",), "approved", "onay")

    def activate_skill(self, skill_id: int) -> dict:
        skill = self.skill(skill_id)
        if skill["status"] != "approved":
            raise ValueError("Yalnızca onaylanmış beceri kullanıma alınabilir")
        with self.memory.transaction() as db:
            db.execute("UPDATE skills SET status='retired', updated_at=? WHERE name=? AND status='active'",
                       (time.time(), skill["name"]))
            db.execute("UPDATE skills SET status='active', updated_at=? WHERE id=?", (time.time(), skill_id))
        self.memory.event("kullanim", skill["name"], {"surum": skill["version"]})
        return self.skill(skill_id)

    def rollback_skill(self, name: str) -> dict:
        """Etkin sürümü emekliye ayırır, bir önceki etkin sürümü geri getirir (yoksa beceri kapanır)."""
        current = self.memory.one("SELECT * FROM skills WHERE name=? AND status='active'", (name,))
        if not current:
            raise ValueError("Bu adla etkin beceri yok")
        previous = self.memory.one("SELECT * FROM skills WHERE name=? AND status='retired' AND version<? "
                                   "ORDER BY version DESC LIMIT 1", (name, current["version"]))
        with self.memory.transaction() as db:
            db.execute("UPDATE skills SET status='retired', updated_at=? WHERE id=?", (time.time(), current["id"]))
            if previous:
                db.execute("UPDATE skills SET status='active', updated_at=? WHERE id=?", (time.time(), previous["id"]))
        self.memory.event("kullanim", name, {"geri_alinan": current["version"],
                                             "etkin": previous["version"] if previous else None})
        return {"retired": current["version"], "active": previous["version"] if previous else None}

    def matching_skills(self, text: str) -> list[dict]:
        lowered = tr_lower(text)
        matches = []
        for row in self.memory.query("SELECT * FROM skills WHERE status='active'"):
            if any(trigger in lowered for trigger in json.loads(row["triggers"])):
                matches.append(row)
        return matches[:3]

    # -- raporlar --------------------------------------------------------------------------
    def daily_report(self, day: dt.date | None = None) -> dict:
        day = day or dt.date.today()
        start = dt.datetime.combine(day, dt.time.min).timestamp()
        end = start + 86400

        def count(sql, *params):
            return self.memory.one(sql, (start, end) + params)["n"]

        stats = {
            "konusma": count("SELECT count(*) AS n FROM conversations WHERE created_at>=? AND created_at<?"),
            "mesaj": count("SELECT count(*) AS n FROM messages WHERE created_at>=? AND created_at<? AND role='user'"),
            "yeni_bilgi": count("SELECT count(*) AS n FROM facts WHERE created_at>=? AND created_at<?"),
            "olumlu": count("SELECT count(*) AS n FROM lessons WHERE created_at>=? AND created_at<? AND kind=?",
                            "success"),
            "olumsuz": count("SELECT count(*) AS n FROM lessons WHERE created_at>=? AND created_at<? AND kind=?",
                             "failure"),
            "ogrenme_olayi": count("SELECT count(*) AS n FROM learning_events WHERE created_at>=? AND created_at<?"),
            "gorev": count("SELECT count(*) AS n FROM tasks WHERE started_at>=? AND started_at<?"),
            "guvenlik_olayi": count("SELECT count(*) AS n FROM guardian_events WHERE created_at>=? AND created_at<?"),
        }
        latency = self.memory.one("SELECT avg(latency_ms) AS a FROM messages WHERE role='assistant' AND "
                                  "created_at>=? AND created_at<? AND latency_ms IS NOT NULL", (start, end))["a"]
        skills = self.memory.query("SELECT status, count(*) AS n FROM skills GROUP BY status")
        failures = self.memory.query("SELECT lesson FROM lessons WHERE created_at>=? AND created_at<? AND "
                                     "kind='failure' ORDER BY id DESC LIMIT 5", (start, end))
        lines = [f"# ALODBE günlük gelişim raporu — {day.isoformat()}", "",
                 f"- Konuşma: {stats['konusma']} · kullanıcı mesajı: {stats['mesaj']}",
                 f"- Yeni bilgi: {stats['yeni_bilgi']} · öğrenme olayı: {stats['ogrenme_olayi']}",
                 f"- Olumlu geri bildirim: {stats['olumlu']} · olumsuz: {stats['olumsuz']}",
                 f"- Görev: {stats['gorev']} · güvenlik olayı: {stats['guvenlik_olayi']}",
                 f"- Ortalama cevap süresi: {f'{latency / 1000:.1f} sn' if latency else 'veri yok'}",
                 "- Beceriler: " + (", ".join(f"{s['status']} {s['n']}" for s in skills) or "yok")]
        if failures:
            lines += ["", "## Hatalardan çıkarılan dersler"] + [f"- {f['lesson']}" for f in failures]
        content = "\n".join(lines)
        self.memory.execute("INSERT INTO reports(day, content, created_at) VALUES (?,?,?) ON CONFLICT(day) DO "
                            "UPDATE SET content=excluded.content, created_at=excluded.created_at",
                            (day.isoformat(), content, time.time()))
        self.reports_dir.mkdir(parents=True, exist_ok=True)
        (self.reports_dir / f"{day.isoformat()}.md").write_text(content + "\n", encoding="utf-8")
        return {"day": day.isoformat(), "stats": stats, "content": content}

    def status(self) -> dict:
        return {
            "stages": STAGES,
            "skills": self.memory.query("SELECT status, count(*) AS n FROM skills GROUP BY status"),
            "research": self.memory.query("SELECT status, count(*) AS n FROM research_items GROUP BY status"),
            "lessons": self.memory.query("SELECT kind, count(*) AS n FROM lessons GROUP BY kind"),
            "preferences": len(self.memory.preferences()),
        }
