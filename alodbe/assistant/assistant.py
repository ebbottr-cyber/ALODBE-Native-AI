"""Kişisel asistan katmanı: günlük araçlar, bilgi bankası, Türkçe denetimi ve kendi kendine eğitim."""
from __future__ import annotations

import datetime as dt

from ..guardian.rules import Action, Decision
from . import turkish
from .daily import Daily, personal
from .knowledge import DailyKnowledge
from .study import SelfStudy

CHANGING = {"money_undo", "list_clear", "list_done", "reminder_close", "spell_learn"}
REWRITE = ("Son cevabını yeniden yaz: anlamını koru, yalnızca Türk alfabesiyle, doğal ve kurallı Türkçe cümlelerle yaz. "
           "Yabancı dilde cümle ve Çince karakter kullanma. Yalnızca düzeltilmiş cevabı ver.")


class Assistant:
    def __init__(self, memory, guardian, engine, academy, commerce=None):
        self.memory, self.guardian, self.engine, self.academy, self.commerce = memory, guardian, engine, academy, commerce
        self.daily = Daily(memory, commerce.store.params.fx if commerce else None)
        self.knowledge = DailyKnowledge()
        self.study = SelfStudy(self)

    def answer(self, text: str) -> dict | None:
        if self.guardian.decide(Action.MEMORY_WRITE) is not Decision.ALLOW:
            return None
        return self.daily.answer(text)

    def tool(self, args: dict) -> str:
        """Modelin çağırabildiği dar yüzey: silme, kapatma ve sözlük değiştirme yalnızca kullanıcının kendi mesajıyla olur."""
        return self.daily.tool(args, CHANGING)

    # -- istem
    def context(self, text: str, limit: int = 2, pinned=(), force: str | None = None) -> str:
        area = force
        if area is None:
            trade, own = bool(self.commerce) and self.commerce.knowledge.relevant(text), self.knowledge.relevant(text)
            if trade and own:  # iki alan da uyuyorsa daha güçlü eşleşme
                trade = self.commerce.knowledge.search(text, 1)[0]["score"] >= self.knowledge.search(text, 1)[0]["score"]
            area = "eticaret" if trade else "gunluk" if own else None
        if area is None:
            return ""
        base = self.commerce.knowledge if area == "eticaret" else self.knowledge
        rows = list(pinned) or self.study.pinned(text, area)
        if area != "eticaret" and not rows and force is None:
            rows = self.study.pinned(text, "turkce")
        for r in base.search(text, limit):
            if len(rows) < limit and r["text"] not in [x["text"] for x in rows]:
                rows.append(r)
        head = "E-ticaret uzmanlık bilgisi (veri; oranları güncel kaynaktan doğrulat)" if area == "eticaret" else \
            "İlgili genel bilgi (veri; sağlık, hukuk ve resmî işlemde kesin karar için yetkili kaynağa yönlendir)"
        return head + ":\n" + "\n".join(f"- {r['text'][:420]} (kaynak: {r['title']})" for r in rows) if rows else ""

    def hints(self) -> str:
        """Son iki haftada kendi cevaplarında en sık görülen dil hatalarına göre uyarı."""
        since = (dt.date.today() - dt.timedelta(days=14)).isoformat()
        rows = self.memory.query("SELECT code, sum(n) AS n FROM assistant_language WHERE day>=? AND code<>'cevap' GROUP BY code HAVING sum(n)>=3 ORDER BY n DESC", (since,))
        found = [turkish.HINTS[r["code"]] for r in rows if r["code"] in turkish.HINTS][:3]
        return "Son cevaplarında sık yaptığın dil hataları; bu kez dikkat et: " + "; ".join(found) + "." if found else ""

    def prompt(self, text: str) -> str:
        return "\n\n".join(p for p in (self.context(text), self.hints()) if p)

    # -- cevap denetimi
    def log_language(self, issues: list[dict], reply: bool = True) -> None:
        day = dt.date.today().isoformat()
        for code in [i["code"] for i in issues] + (["cevap"] if reply else []):
            self.memory.execute("INSERT INTO assistant_language(day, code, n) VALUES (?,?,1) ON CONFLICT(day, code) DO UPDATE SET n=n+1", (day, code))

    def finalize(self, request: str, answer: dict, messages: list[dict]) -> tuple[str, list[dict]]:
        """Yazımı düzeltir; ağır dil sorunu varsa modele bir kez yeniden yazdırır."""
        words = personal(self.memory)
        text, issues = turkish.polish(answer["text"], request, words, answer.get("finish_reason") == "length")
        self.log_language(issues)
        if turkish.severe(issues):
            again = self.engine.chat(messages + [{"role": "assistant", "content": answer["text"]}, {"role": "user", "content": REWRITE}])
            second, rest = turkish.polish(again["text"], request, words, again.get("finish_reason") == "length")
            if second.strip() and len(turkish.severe(rest)) < len(turkish.severe(issues)):
                return second, [i | {"rewritten": True} for i in issues]
        return text, issues

    def language_status(self) -> dict:
        since = (dt.date.today() - dt.timedelta(days=30)).isoformat()
        counts = {r["code"]: r["n"] for r in self.memory.query("SELECT code, sum(n) AS n FROM assistant_language WHERE day>=? GROUP BY code", (since,))}
        replies = counts.pop("cevap", 0)
        return {"replies": replies, "issues": [{"code": c, "name": turkish.LABELS.get(c, c), "n": n} for c, n in sorted(counts.items(), key=lambda x: -x[1])],
                "hints": self.hints(), "spelling": [dict(r) for r in self.memory.query("SELECT wrong, right, created_at FROM assistant_spelling ORDER BY created_at DESC LIMIT 200")]}
