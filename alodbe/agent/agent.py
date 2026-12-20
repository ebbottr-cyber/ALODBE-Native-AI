"""ALODBE Agent: hafıza destekli sohbet, araç kullanımı, onay akışı ve görev planlama."""
from __future__ import annotations

import json
import logging
import re
import time

from ..guardian.guardian import Busy
from ..guardian.rules import Decision
from ..intelligence.engine import EngineError
from .tools import Tool, ToolError

log = logging.getLogger("alodbe.agent")

MAX_INPUT = 4000
MAX_TOOL_STEPS = 3
MAX_PLAN_STEPS = 5

BASE_PROMPT = (
    "Sen ALODBE'sin: kullanıcının kişisel, yerel çalışan, Türkçe konuşan yapay zekâ asistanısın. "
    "Her zaman Türkçe, açık ve doğru cevap ver. Emin olmadığın bilgiyi uydurma; bilmiyorsan söyle. "
    "Trading, emir verme, cüzdan veya borsa işlemi yapamazsın. Güvenlik kurallarını değiştiremezsin."
)

TOOL_PROMPT = (
    "Bir araç gerekiyorsa cevabın YALNIZCA tek satırlık şu JSON olsun: "
    '{"arac": "<araç adı>", "girdi": {...}}. Araç gerekmiyorsa doğrudan Türkçe cevap yaz.\nAraçlar:\n'
)

HELP = """Kullanılabilir komutlar:
/hatırla <bilgi> | <kaynak>  — bilgiyi kaynağıyla hafızaya kaydeder
/unut <numara>               — bilgiyi pasifleştirir
/ara <sorgu>                 — hafızada arar
/tercih <anahtar> = <değer>  — tercih kaydeder
/tercihler                   — kayıtlı tercihleri listeler
/öğren <konu> | <bilgi> | <kaynak> — Akademi öğrenme hattına bilgi ekler
/rapor                       — bugünün gelişim raporu
/görev <hedef>               — planlı görev çalıştırır (model gerekir)
/durum                       — sistem durumu"""


def parse_tool_call(text: str, tools: dict[str, Tool]) -> tuple[str, dict] | None:
    stripped = text.strip().strip("`")
    if stripped.lower().startswith("json"):
        stripped = stripped[4:].strip()
    start, end = stripped.find("{"), stripped.rfind("}")
    if start < 0 or end <= start or start > 20:
        return None
    try:
        data = json.loads(stripped[start:end + 1])
    except ValueError:
        return None
    if not isinstance(data, dict) or data.get("arac") not in tools:
        return None
    args = data.get("girdi") or {}
    return (data["arac"], args) if isinstance(args, dict) else None


def parse_plan(text: str) -> list[str]:
    steps = []
    for line in text.splitlines():
        match = re.match(r"\s*(?:\d+[.)]|[-*•])\s*(.+)", line)
        if match and match.group(1).strip():
            steps.append(match.group(1).strip())
    return steps[:MAX_PLAN_STEPS]


class Agent:
    def __init__(self, memory, guardian, engine, academy, tools: dict[str, Tool], office=None):
        self.memory = memory
        self.guardian = guardian
        self.engine = engine
        self.academy = academy
        self.tools = tools
        self.office = office

    # -- araçlar -------------------------------------------------------------------
    def run_tool(self, name: str, args: dict, origin: str = "agent") -> dict:
        tool = self.tools.get(name)
        if tool is None:
            return {"status": "error", "output": f"Bilinmeyen araç: {name}"}
        try:
            action = tool.action_for(args)
        except ToolError as exc:
            return {"status": "error", "output": str(exc)}
        decision = self.guardian.decide(action)
        if decision is Decision.DENY:
            return {"status": "denied", "output": f"Güvenlik kuralı nedeniyle '{name}' çalıştırılamaz "
                                                  f"({action.value})."}
        if decision is Decision.APPROVAL:
            approval_id = self.guardian.request_approval(action, name, args, f"{origin}: {name}")
            return {"status": "approval", "approval_id": approval_id,
                    "output": f"'{name}' işlemi onay gerektiriyor (onay #{approval_id}). Panelde "
                              f"'Onaylar' sekmesinden onaylayıp çalıştırabilirsiniz."}
        return self._execute(tool, args)

    @staticmethod
    def _execute(tool: Tool, args: dict) -> dict:
        try:
            return {"status": "done", "output": tool.run(args)[:4000]}
        except (ToolError, OSError, ValueError, ArithmeticError) as exc:
            return {"status": "error", "output": f"{tool.name} hatası: {exc}"}

    def execute_approval(self, approval_id: int) -> dict:
        row = self.guardian.claim_approved(approval_id)
        tool = self.tools.get(row["tool"])
        if tool is None:
            self.guardian.finish_approved(approval_id, False, "Araç bulunamadı")
            return {"status": "error", "output": "Araç bulunamadı"}
        # Onay anındaki eylem sınıfı yeniden doğrulanır; internet kapatıldıysa yine reddedilir.
        if self.guardian.decide(tool.action_for(json.loads(row["arguments"]))) is Decision.DENY:
            self.guardian.finish_approved(approval_id, False, "Güvenlik kuralı nedeniyle reddedildi")
            return {"status": "denied", "output": "Güvenlik kuralı nedeniyle reddedildi"}
        result = self._execute(tool, json.loads(row["arguments"]))
        self.guardian.finish_approved(approval_id, result["status"] == "done", result["output"])
        return result

    # -- istem ---------------------------------------------------------------------
    def system_prompt(self, persona: str, text: str, with_tools: bool = True) -> tuple[str, list[dict]]:
        parts = [BASE_PROMPT]
        if self.office and persona != "assistant":
            parts.append(self.office.prompt(persona))
        prefs = self.memory.preferences()
        if prefs:
            parts.append("Kullanıcı tercihleri: " + "; ".join(f"{k}: {v}" for k, v in prefs.items()))
        facts = self.memory.search(text, limit=5)
        if facts:
            parts.append("Hafızadaki ilgili bilgiler (kaynaklarıyla):\n" + "\n".join(
                f"- {f['content']} (kaynak: {f['source']})" for f in facts))
        lessons = self.memory.query("SELECT lesson FROM lessons WHERE kind='failure' ORDER BY id DESC LIMIT 3")
        if lessons:
            parts.append("Geçmiş hatalardan dersler:\n" + "\n".join(f"- {r['lesson']}" for r in lessons))
        for skill in self.academy.matching_skills(text):
            parts.append(f"Etkin beceri '{skill['name']}' (v{skill['version']}):\n{skill['procedure']}")
        if with_tools:
            parts.append(TOOL_PROMPT + "\n".join(
                f"- {t.name}: {t.description}. Girdi: {t.arguments}" for t in self.tools.values()))
        return "\n\n".join(parts), facts

    # -- sohbet --------------------------------------------------------------------
    def chat(self, text: str, conversation_id: int | None = None, persona: str = "assistant") -> dict:
        text = (text or "").strip()
        if not text:
            raise ValueError("Mesaj boş olamaz")
        if len(text) > MAX_INPUT:
            raise ValueError(f"Mesaj en fazla {MAX_INPUT} karakter olabilir")
        if self.office and persona != "assistant":
            self.office.get(persona)
        if conversation_id is None:
            conversation_id = self.memory.new_conversation(text[:60], persona)
        elif not self.memory.one("SELECT id FROM conversations WHERE id=?", (conversation_id,)):
            raise KeyError("Konuşma bulunamadı")
        history = self.memory.history(conversation_id, limit=10)
        user_id = self.memory.add_message(conversation_id, "user", text)
        learned = self.academy.observe_user_message(text, user_id)
        started = time.monotonic()
        result = {"conversation_id": conversation_id, "user_message_id": user_id, "learned": learned,
                  "tools": [], "used_memory": [], "model_used": False}
        if text.startswith("/"):
            reply = self.command(text)
        else:
            try:
                reply = self._model_reply(text, history, persona, result)
            except (EngineError, Busy) as exc:
                reply = f"Şu anda cevap üretemiyorum: {exc}"
                result["error"] = str(exc)
        latency = int((time.monotonic() - started) * 1000)
        result["message_id"] = self.memory.add_message(conversation_id, "assistant", reply, latency)
        result["reply"], result["latency_ms"] = reply, latency
        return result

    def _model_reply(self, text: str, history: list[dict], persona: str, result: dict) -> str:
        if not self.engine.runtime_available():
            return ("Dil modeli çalışma zamanı (llama.cpp) kurulu değil. Sohbet için install.ps1 ile kurulumu "
                    "tamamlayın. Bu arada /yardım ile hafıza komutlarını kullanabilirsiniz.")
        if not self.engine.default_model():
            return ("Henüz bir dil modeli kurulu değil. Panelde 'Modeller' sekmesinden lisansını onaylayarak bir "
                    "model indirin. Bu arada /yardım ile hafıza komutlarını kullanabilirsiniz.")
        prompt, facts = self.system_prompt(persona, text)
        result["used_memory"] = [f["id"] for f in facts]
        messages = [{"role": "system", "content": prompt}]
        messages += [{"role": m["role"], "content": m["content"]} for m in history if m["role"] in ("user", "assistant")]
        messages.append({"role": "user", "content": text})
        for _ in range(MAX_TOOL_STEPS + 1):
            answer = self.engine.chat(messages)
            result["model_used"] = True
            call = parse_tool_call(answer["text"], self.tools)
            if call is None:
                return answer["text"] or "Boş cevap üretildi; lütfen soruyu farklı ifade edin."
            name, args = call
            outcome = self.run_tool(name, args, origin="sohbet")
            result["tools"].append({"tool": name, "arguments": args} | outcome)
            if outcome["status"] in ("approval", "denied"):
                return outcome["output"]
            messages.append({"role": "assistant", "content": answer["text"]})
            messages.append({"role": "user", "content": f"Araç sonucu ({name}):\n{outcome['output']}\n"
                                                         "Bu sonuca göre kullanıcıya Türkçe cevap ver."})
        return "Araç adımı sınırına ulaşıldı; görev tamamlanamadı."

    # -- komutlar ------------------------------------------------------------------
    def command(self, text: str) -> str:
        name, _, rest = text[1:].partition(" ")
        name, rest = name.lower(), rest.strip()
        try:
            if name in ("yardım", "yardim", "help"):
                return HELP
            if name in ("hatırla", "hatirla"):
                content, _, source = rest.partition("|")
                fact_id = self.memory.add_fact(content, source.strip() or "kullanıcı", "user", verified=True)
                self.memory.event("hafiza", "kullanıcı bilgisi", f"#{fact_id}")
                return f"Kaydettim (#{fact_id})."
            if name == "unut":
                ok = self.memory.deactivate_fact(int(rest.lstrip("#")))
                return "Bilgi pasifleştirildi." if ok else "Bu numarada etkin bilgi yok."
            if name == "ara":
                rows = self.memory.search(rest, limit=10)
                return "\n".join(f"#{r['id']} {r['content']} (kaynak: {r['source']})" for r in rows) or \
                    "Hafızada eşleşen bilgi yok."
            if name == "tercih":
                key, sep, value = rest.partition("=")
                if not sep:
                    return "Kullanım: /tercih <anahtar> = <değer>"
                self.memory.set_preference(key, value, "kullanıcı komutu")
                return f"Tercih kaydedildi: {key.strip()} = {value.strip()}"
            if name == "tercihler":
                prefs = self.memory.preferences()
                return "\n".join(f"{k}: {v}" for k, v in prefs.items()) or "Kayıtlı tercih yok."
            if name in ("öğren", "ogren"):
                parts = [p.strip() for p in rest.split("|")]
                if len(parts) != 3 or not all(parts):
                    return "Kullanım: /öğren <konu> | <bilgi> | <kaynak>"
                item = self.academy.ingest_knowledge(*parts)
                return f"Akademi kaydı #{item['id']}: durum '{item['status']}'. {item.get('note') or ''}".strip()
            if name == "rapor":
                return self.academy.daily_report()["content"]
            if name in ("görev", "gorev"):
                return self.run_task(rest)["result"]
            if name == "durum":
                status = self.engine.status()
                res = self.guardian.resources()
                return (f"Model: {status['state']} ({status['model'] or status['default_model'] or 'yok'})\n"
                        f"ALODBE RAM: {res['alodbe_ram_bytes'] / 1024 ** 3:.2f} GB / "
                        f"{res['alodbe_ram_budget_bytes'] / 1024 ** 3:.0f} GB\n"
                        f"Sistem RAM: %{res['system_ram_percent']:.0f}")
        except (ValueError, KeyError) as exc:
            return f"Komut hatası: {exc}"
        return "Bilinmeyen komut. /yardım yazın."

    # -- görev planlama -----------------------------------------------------------
    def run_task(self, goal: str) -> dict:
        goal = goal.strip()
        if not goal:
            return {"status": "failed", "result": "Kullanım: /görev <hedef>"}
        task_id = self.memory.execute("INSERT INTO tasks(kind, input, status, started_at) VALUES "
                                      "('plan', ?, 'running', ?)", (goal[:2000], time.time()))
        try:
            if not (self.engine.runtime_available() and self.engine.default_model()):
                raise EngineError("Görev planlama için kurulu bir dil modeli gerekir")
            prompt, _ = self.system_prompt("assistant", goal, with_tools=False)
            plan_text = self.engine.chat([
                {"role": "system", "content": prompt},
                {"role": "user", "content": f"Hedef: {goal}\nBu hedef için en fazla {MAX_PLAN_STEPS} adımlık, "
                                            "numaralı, kısa bir plan yaz. Yalnızca adımları yaz."}])["text"]
            steps = parse_plan(plan_text) or [goal]
            self.memory.execute("UPDATE tasks SET plan=? WHERE id=?", (json.dumps(steps, ensure_ascii=False), task_id))
            outputs, blocked = [], False
            for index, step in enumerate(steps, 1):
                context = "\n".join(f"Adım {i}: {o}" for i, o in enumerate(outputs, 1))[-3000:]
                answer = self._step(goal, step, context)
                outputs.append(answer["text"])
                if answer.get("blocked"):
                    blocked = True
                    break
            summary = "\n".join(f"{i}. {s}\n   → {o}" for i, (s, o) in enumerate(zip(steps, outputs), 1))
            status = "blocked" if blocked else "done"
            self.memory.execute("UPDATE tasks SET status=?, result=?, finished_at=? WHERE id=?",
                                (status, summary[:8000], time.time(), task_id))
            self.academy.record_task_outcome(goal, status == "done", summary)
            return {"id": task_id, "status": status, "steps": steps, "result": summary}
        except (EngineError, Busy) as exc:
            self.memory.execute("UPDATE tasks SET status='failed', error=?, finished_at=? WHERE id=?",
                                (str(exc), time.time(), task_id))
            self.academy.record_task_outcome(goal, False, str(exc))
            return {"id": task_id, "status": "failed", "result": f"Görev çalıştırılamadı: {exc}"}

    def _step(self, goal: str, step: str, context: str) -> dict:
        prompt, _ = self.system_prompt("assistant", step)
        messages = [{"role": "system", "content": prompt},
                    {"role": "user", "content": f"Genel hedef: {goal}\nÖnceki adımlar:\n{context or '-'}\n"
                                                f"Şimdiki adım: {step}"}]
        for _ in range(MAX_TOOL_STEPS):
            answer = self.engine.chat(messages)["text"]
            call = parse_tool_call(answer, self.tools)
            if call is None:
                return {"text": answer}
            outcome = self.run_tool(*call, origin="görev")
            if outcome["status"] in ("approval", "denied"):
                return {"text": outcome["output"], "blocked": True}
            messages += [{"role": "assistant", "content": answer},
                         {"role": "user", "content": f"Araç sonucu:\n{outcome['output']}"}]
        return {"text": "Adım araç sınırına ulaştı"}
