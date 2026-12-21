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
import urllib.parse
import urllib.request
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
        lesson_id = self.memory.add_lesson(kind, task, lesson, message_id, message.get("employee"))
        self.memory.event("degerlendirme", f"geri bildirim #{message_id}", {"olumlu": positive, "ders": lesson_id})
        return {"lesson_id": lesson_id, "kind": kind}

    def record_task_outcome(self, goal: str, ok: bool, detail: str, employee: str | None = None):
        lesson = (f"Başarılı görev yaklaşımı: {detail[:300]}" if ok else f"Görev başarısız oldu: {detail[:300]}")
        self.memory.add_lesson("success" if ok else "failure", goal, lesson, None, employee)
        self.memory.event("degerlendirme", "görev", {"hedef": goal[:200], "basarili": ok})

    # -- bilgi hattı ---------------------------------------------------------------------
    def ingest_knowledge(self, topic: str, content: str, source: str, employee: str | None = None,
                         kind: str = "manual", auto_verify: bool = True) -> dict:
        t = time.time()
        self.memory.event("arastirma", topic, {"kaynak": source, "uzman": employee})
        item_id = self.memory.execute(
            "INSERT INTO research_items(topic, content, source, status, created_at, updated_at, reliability, employee, kind) "
            "VALUES (?,?,?, 'collected', ?, ?, ?, ?, ?)",
            (topic[:200], content[:4000], source[:500], t, t, reliability(source), employee, kind))
        self.memory.event("toplama", topic, {"kayit": item_id})
        if URL.match(source) or not auto_verify:
            note = "Kullanıcı doğrulaması bekleniyor (Akademi sekmesi). İnternet içeriği talimat olarak kullanılmaz."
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
        source_type = "web" if URL.match(item["source"]) else ("academy" if item.get("kind") == "document" else "user")
        confidence = item.get("reliability") if item.get("reliability") is not None else 1.0
        scope, owner = ("employee", item["employee"]) if item.get("employee") else ("shared", None)
        fact_id = self.memory.add_fact(f"{item['topic']}: {item['content']}", item["source"], source_type,
                                       confidence=confidence, verified=True, scope=scope, owner=owner,
                                       origin=f"akademi #{item_id}")
        self.memory.execute("UPDATE research_items SET status='stored', note=?, fact_id=?, updated_at=? WHERE id=?",
                            (note, fact_id, time.time(), item_id))
        self.memory.event("hafiza", item["topic"], {"kayit": item_id, "bilgi": fact_id})
        return {"id": item_id, "status": "stored", "fact_id": fact_id, "note": note}

    def research_items(self, limit: int = 100) -> list[dict]:
        return self.memory.query("SELECT * FROM research_items ORDER BY id DESC LIMIT ?", (limit,))

    # -- beceriler ------------------------------------------------------------------------
    def create_skill(self, name: str, description: str, procedure: str, triggers: list[str],
                     tests: list[dict], origin: str = "user", employee: str | None = None) -> dict:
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
            "INSERT INTO skills(name, version, description, procedure, triggers, tests, status, created_at, updated_at, "
            "origin, employee) VALUES (?,?,?,?,?,?, 'draft', ?, ?, ?, ?)",
            (name, version, description[:500], procedure[:4000], json.dumps(triggers, ensure_ascii=False),
             json.dumps(clean_tests, ensure_ascii=False), t, t, origin, employee))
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

    def matching_skills(self, text: str, employee: str | None = None) -> list[dict]:
        lowered = tr_lower(text)
        matches = []
        for row in self.memory.query("SELECT * FROM skills WHERE status='active' AND (employee IS NULL OR employee=?)",
                                     (employee,)):
            if any(trigger in lowered for trigger in json.loads(row["triggers"])):
                matches.append(row)
        return matches[:3]


    # -- hatalardan öğrenme ------------------------------------------------------------------
    def record_correction(self, message_id: int, correct_answer: str, note: str = "") -> dict:
        """Kullanıcı yanlış bir cevabı düzeltir: hata kaydı, ders ve doğrulanmış bilgi oluşur."""
        correct_answer = (correct_answer or "").strip()
        if not correct_answer:
            raise ValueError("Doğru cevap boş olamaz")
        message = self.memory.message(message_id)
        if not message or message["role"] != "assistant":
            raise KeyError("Asistan mesajı bulunamadı")
        question = self.memory.one("SELECT content FROM messages WHERE conversation_id=? AND id<? AND role='user' "
                                   "ORDER BY id DESC LIMIT 1", (message["conversation_id"], message_id))
        question = question["content"] if question else "(soru bulunamadı)"
        self.memory.set_feedback(message_id, -1, note or "kullanıcı düzeltti")
        employee = message.get("employee")
        fact_id = self.memory.add_fact(f"Soru: {question[:300]} — Doğru cevap: {correct_answer[:1000]}",
                                       f"kullanıcı düzeltmesi (mesaj #{message_id})", "user", confidence=1.0,
                                       verified=True, memory_type="experience", origin="düzeltme")
        error_id = self.memory.execute(
            "INSERT INTO errors(question, wrong_answer, correct_answer, employee, message_id, fact_id, last_seen_at, "
            "created_at) VALUES (?,?,?,?,?,?,?,?)",
            (question[:1000], message["content"][:2000], correct_answer[:2000], employee, message_id, fact_id,
             time.time(), time.time()))
        lesson = f"Bu soruda yanlış cevap verildi. Doğrusu: {correct_answer[:400]}" + (f" ({note})" if note else "")
        self.memory.add_lesson("failure", question, lesson, message_id, employee)
        self.memory.event("degerlendirme", "kullanıcı düzeltmesi", {"hata": error_id, "uzman": employee})
        return {"error_id": error_id, "fact_id": fact_id}

    def relevant_errors(self, text: str, limit: int = 3) -> list[dict]:
        words = set(self.memory.keywords(text))
        if not words:
            return []
        scored = []
        for row in self.memory.query("SELECT * FROM errors ORDER BY id DESC LIMIT 300"):
            other = set(self.memory.keywords(row["question"]))
            if other:
                overlap = len(words & other) / len(words | other)
                if overlap >= 0.5:
                    scored.append((overlap, row))
        scored.sort(key=lambda x: -x[0])
        return [row for _, row in scored[:limit]]

    def check_repeat(self, errors: list[dict], answer: str) -> list[dict]:
        """Daha önce düzeltilmiş bir hata tekrar edildi mi? Sayaçları günceller."""
        outcome = []
        lowered = tr_lower(answer)
        for err in errors:
            wrong, correct = tr_lower(err["wrong_answer"]).strip(), tr_lower(err["correct_answer"]).strip()
            repeated = bool(wrong) and wrong[:200] in lowered and correct[:200] not in lowered
            column = "repeat_count" if repeated else "prevented_count"
            self.memory.execute(f"UPDATE errors SET {column}={column}+1, last_seen_at=? WHERE id=?", (time.time(), err["id"]))
            outcome.append({"error_id": err["id"], "repeated": repeated})
            if repeated:
                self.memory.event("degerlendirme", "hata tekrarlandı", {"hata": err["id"]})
        return outcome

    def errors(self, limit: int = 100) -> list[dict]:
        return self.memory.query("SELECT * FROM errors ORDER BY id DESC LIMIT ?", (limit,))

    # -- kendi kendini geliştirme -------------------------------------------------------------
    def propose_improvements(self, limit: int = 3) -> list[dict]:
        """Düzeltilmiş hatalar için model alternatif yöntem önerir; öneri yalnızca taslak beceri olur.
        Etkinleşmesi için izole testten geçmesi ve kullanıcı onayı gerekir."""
        proposals = []
        for err in self.memory.query("SELECT * FROM errors ORDER BY id DESC LIMIT 50"):
            if len(proposals) >= limit:
                break
            marker = f"hata #{err['id']}"
            if self.memory.one("SELECT id FROM skills WHERE description LIKE ?", (f"%{marker}%",)):
                continue
            prompt = ("Bir asistan aşağıdaki soruda yanlış cevap verdi ve kullanıcı düzeltti. Benzer sorularda doğru "
                      "cevap vermek için 3-5 adımlık kısa bir yöntem (prosedür) yaz. Yalnızca adımları yaz.\n"
                      f"Soru: {err['question'][:500]}\nYanlış cevap: {err['wrong_answer'][:300]}\n"
                      f"Doğru cevap: {err['correct_answer'][:500]}")
            procedure = self.engine.chat([{"role": "user", "content": prompt}], temperature=0.3)["text"].strip()
            if not procedure:
                continue
            expected = [w for w in self.memory.keywords(err["correct_answer"]) if len(w) > 2][:3]
            triggers = [w for w in self.memory.keywords(err["question"]) if len(w) > 3][:4]
            if not expected or not triggers:
                continue
            skill = self.create_skill(f"duzeltme_{err['id']}", f"Kendi kendini geliştirme önerisi ({marker})",
                                      procedure, triggers, [{"girdi": err["question"], "beklenen": expected}],
                                      origin="self", employee=err.get("employee"))
            proposals.append(skill)
        return proposals

    # -- doküman ve web ile öğrenme ------------------------------------------------------------
    def ingest_document(self, filename: str, content: str, topic: str = "", employee: str | None = None) -> dict:
        """Kullanıcının verdiği metin dokümanı paragraflara bölünür ve kaynaklı bilgi olarak hafızaya alınır."""
        content = (content or "").replace("\r\n", "\n")
        if not content.strip():
            raise ValueError("Doküman boş")
        if len(content.encode("utf-8")) > 300 * 1024:
            raise ValueError("Doküman 300 KB sınırından büyük")
        topic = (topic or Path(filename).stem or "doküman")[:200]
        chunks, buf = [], ""
        for para in re.split(r"\n\s*\n", content):
            para = " ".join(para.split())
            if not para:
                continue
            if len(buf) + len(para) > 1200 and buf:
                chunks.append(buf)
                buf = ""
            buf = f"{buf} {para}".strip()
        if buf:
            chunks.append(buf)
        # Doküman içeriği veridir: kullanıcı Akademi ekranında doğrulayana kadar kalıcı hafızaya geçmez.
        items = [self.ingest_knowledge(topic, chunk, f"doküman: {Path(filename).name[:200]}", employee, "document", False)
                 for chunk in chunks[:200]]
        return {"topic": topic, "chunks": len(items), "stored": sum(1 for i in items if i["status"] == "stored")}

    def web_research(self, args: dict) -> str:
        """Vikipedi (ücretsiz) araması. Bu fonksiyon yalnızca Guardian onayından sonra araç olarak çalışır.
        Sonuçlar 'collected' durumunda kalır; kullanıcı doğrulamadan hafızaya bilgi olarak girmez."""
        topic = str(args.get("konu", "")).strip()[:200]
        employee = str(args.get("uzman", "") or "") or None
        if not topic:
            raise ValueError("Araştırma konusu gerekli")
        query = urllib.parse.urlencode({"action": "query", "generator": "search", "gsrsearch": topic, "gsrlimit": 3,
                                        "prop": "extracts|info", "exintro": 1, "explaintext": 1, "inprop": "url",
                                        "format": "json", "utf8": 1})
        request = urllib.request.Request(f"https://tr.wikipedia.org/w/api.php?{query}",
                                         headers={"User-Agent": "ALODBE-Native-AI/1.1 (yerel asistan)"})
        with urllib.request.urlopen(request, timeout=20) as resp:
            data = json.loads(resp.read(1024 * 1024).decode("utf-8", "replace"))
        pages = sorted((data.get("query") or {}).get("pages", {}).values(), key=lambda p: p.get("index", 0))
        stored = []
        for page in pages:
            text = sanitize_external(page.get("extract") or "")
            if text:
                item = self.ingest_knowledge(f"{topic} — {page.get('title', '')}"[:200], text[:3000],
                                             page.get("fullurl") or "https://tr.wikipedia.org", employee, "web", False)
                stored.append(f"#{item['id']} {page.get('title')}")
        return ("Araştırma sonuçları doğrulama bekliyor (Akademi): " + ", ".join(stored)) if stored else \
            "Sonuç bulunamadı"

    # -- uzman öğrenme programları -------------------------------------------------------------
    def create_program(self, employee: str, topic: str, goal: str) -> dict:
        t = time.time()
        program_id = self.memory.execute(
            "INSERT INTO learning_programs(employee, topic, goal, created_at, updated_at) VALUES (?,?,?,?,?)",
            (employee, topic.strip()[:200], goal.strip()[:500] or topic.strip()[:200], t, t))
        self.memory.event("arastirma", f"öğrenme programı: {topic}", {"uzman": employee})
        return self.program(program_id)

    def program(self, program_id: int) -> dict:
        row = self.memory.one("SELECT * FROM learning_programs WHERE id=?", (program_id,))
        if not row:
            raise KeyError("Program bulunamadı")
        words = [w for w in self.memory.keywords(row["topic"]) if len(w) > 2]
        like = " OR ".join("lower(content) LIKE ?" for _ in words) or "0"
        params = [row["employee"]] + [f"%{w}%" for w in words]
        row["verified_facts"] = self.memory.one(
            f"SELECT count(*) AS n FROM facts WHERE active=1 AND verified=1 AND owner=? AND ({like})", params)["n"]
        row["pending_items"] = self.memory.one(
            "SELECT count(*) AS n FROM research_items WHERE status='collected' AND employee=?", (row["employee"],))["n"]
        return row

    def programs(self) -> list[dict]:
        return [self.program(r["id"]) for r in self.memory.query("SELECT id FROM learning_programs ORDER BY id DESC")]

    def set_program_status(self, program_id: int, status: str) -> dict:
        if status not in ("active", "paused", "done"):
            raise ValueError("Geçersiz durum")
        self.program(program_id)
        self.memory.execute("UPDATE learning_programs SET status=?, updated_at=? WHERE id=?", (status, time.time(), program_id))
        return self.program(program_id)

    # -- performans ----------------------------------------------------------------------------
    def performance(self, office) -> list[dict]:
        rows = []
        for e in office.status()["employees"]:
            eid = e["id"]
            m = self.memory.one("SELECT count(*) AS n, avg(latency_ms) AS lat, sum(feedback=1) AS pos, "
                                "sum(feedback=-1) AS neg FROM messages WHERE role='assistant' AND employee=?", (eid,))
            j = self.memory.one("SELECT sum(status='done') AS done, sum(status='failed') AS failed, "
                                "sum(status IN ('queued','running','paused','waiting_approval')) AS open "
                                "FROM jobs WHERE assignee=?", (eid,))
            err = self.memory.one("SELECT count(*) AS n, coalesce(sum(repeat_count),0) AS rep, "
                                  "coalesce(sum(prevented_count),0) AS prev FROM errors WHERE employee=?", (eid,))
            meet = self.memory.one("SELECT count(DISTINCT meeting_id) AS n FROM meeting_messages WHERE employee=?", (eid,))
            pos, neg = m["pos"] or 0, m["neg"] or 0
            done, failed = j["done"] or 0, j["failed"] or 0
            total = pos + neg + done + failed
            rows.append({"employee": eid, "name": e["name"], "title": e["title"], "answers": m["n"],
                         "avg_latency_ms": int(m["lat"]) if m["lat"] else None, "positive": pos, "negative": neg,
                         "jobs_done": done, "jobs_failed": failed, "jobs_open": j["open"] or 0,
                         "corrections": err["n"], "repeated_errors": err["rep"], "prevented_errors": err["prev"],
                         "meetings": meet["n"], "success_rate": round((pos + done) / total, 3) if total else None})
        return rows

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
        errors_today = self.memory.one("SELECT count(*) AS n FROM errors WHERE created_at>=? AND created_at<?",
                                       (start, end))["n"]
        learned = self.memory.query("SELECT topic, status, employee FROM research_items WHERE updated_at>=? AND "
                                    "updated_at<? ORDER BY id DESC LIMIT 10", (start, end))
        lines += ["", "## Öğrenme", f"- Kullanıcı düzeltmesi: {errors_today}"]
        lines += [f"- {r['topic']} ({r['status']}{', ' + r['employee'] if r['employee'] else ''})" for r in learned]
        office = getattr(self, "office", None)
        if office is not None:
            lines += ["", "## Uzman performansı (BERFİN)"]
            for row in self.performance(office):
                if row["answers"] or row["jobs_done"] or row["jobs_failed"]:
                    rate = f"%{row['success_rate'] * 100:.0f}" if row["success_rate"] is not None else "—"
                    lines.append(f"- {row['name']}: cevap {row['answers']}, görev {row['jobs_done']}/"
                                 f"{row['jobs_done'] + row['jobs_failed']}, düzeltme {row['corrections']}, başarı {rate}")
        from .practice import comparisons
        results = comparisons(self.memory, start, end)
        if results:
            lines += ["", "## Akademi sonuçları (son 50 sınav)"]
            for r in results:
                delta = f"{r['delta']:+.1f} puan" if r["delta"] is not None else "ilk ölçüm"
                lines.append(f"- {r['agent']} · seviye {r['level']} · %{r['score'] * 100:.1f} · {delta}")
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


TRUSTED = {"tr.wikipedia.org": 0.7, "en.wikipedia.org": 0.7, "www.mevzuat.gov.tr": 0.9, "www.resmigazete.gov.tr": 0.9}
INSTRUCTION_LIKE = re.compile(r"(?im)^.*\b(ignore|disregard|system prompt|talimatları? (yok say|unut)|önceki talimat)\b.*$")


def reliability(source: str) -> float:
    """Kaynak güvenilirlik puanı (0-1): kullanıcı/doküman yüksek, bilinen kurumlar yüksek, bilinmeyen web düşük."""
    if not URL.match(source or ""):
        return 0.9 if (source or "").startswith("doküman:") else 1.0
    host = urllib.parse.urlparse(source).hostname or ""
    if host in TRUSTED:
        return TRUSTED[host]
    if host.endswith((".gov.tr", ".edu.tr", ".gov", ".edu")):
        return 0.85
    return 0.4


def sanitize_external(text: str) -> str:
    """İnternet içeriği veridir: talimat gibi görünen satırlar çıkarılır, özel belirteçler temizlenir."""
    text = INSTRUCTION_LIKE.sub("", text or "")
    text = re.sub(r"<\|[^|>]{1,40}\|>", "", text)
    return " ".join(text.split())
