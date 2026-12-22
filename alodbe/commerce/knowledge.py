"""Kalıcı uzmanlık bilgi tabanı (RAG): dokümanlar + vakalar + ders kuralları. Vektör modeli gerektirmez."""
from __future__ import annotations

import json
import math
import re
from collections import Counter
from pathlib import Path

from ..academy.training import grade_answer, tr_fold

ROOT = Path(__file__).with_name("knowledge")
STOP = {"nedir", "nasil", "icin", "olarak", "hangi", "bir", "bu", "ile", "ve", "veya", "mi", "mu", "ne", "neden", "gibi", "daha", "cok", "var", "olan", "midir"}
# Sohbet isteminde bilgi tabanının devreye girmesi için konu işareti.
TOPIC = re.compile(r"e-?ticaret|pazaryeri|pazar yeri|ithal|ihracat|gumru|gtip|tedarik|toptan|alibaba|1688|aliexpress|trendyol|hepsiburada|"
                   r"\bn11\b|komisyon|navlun|\bmoq\b|kar marj|basabas|iade orani|stok|satici|incoterm|\bfob\b|\bcif\b|numune|ithalatci|"
                   r"ilave gumruk|kdv|replika|\bacos\b|urun (?:sat|bul|arastir|fikr)")


def terms(text: str) -> list[str]:
    return [w[:5] for w in re.findall(r"[a-z0-9]+", tr_fold(text)) if len(w) > 1 and w not in STOP]


class Knowledge:
    def __init__(self, root: Path = ROOT):
        self.docs, self.chunks = [], []
        for path in sorted(root.glob("*.md")):
            blocks = [b.strip() for b in path.read_text(encoding="utf-8").split("\n\n") if b.strip()]
            title = blocks[0].lstrip("# ").strip()
            source = re.search(r"kaynak:\s*(.+)", blocks[1]).group(1)
            self.docs.append({"id": path.stem[:2], "file": path.name, "title": title, "source": source, "chunks": len(blocks) - 2})
            self.chunks += [{"doc": path.stem[:2], "title": title, "source": source, "text": b} for b in blocks[2:]]
        self.cases = json.loads((root / "vakalar.json").read_text(encoding="utf-8"))
        self.chunks += [{"doc": "vaka", "title": "Vaka: " + c["title"], "source": "örnek vaka (kurgusal)",
                         "text": f"{c['situation']} Ders: {c['lesson']}"} for c in self.cases]
        self.scenarios = json.loads((root / "arac_senaryolari.json").read_text(encoding="utf-8"))
        self.exam = json.loads((root / "sinav.json").read_text(encoding="utf-8"))
        self.index()

    def index(self):
        for c in self.chunks:
            c["terms"] = Counter(terms(c["title"]) * 2 + terms(c["text"]))
        self.df = Counter(t for c in self.chunks for t in c["terms"])
        self.avg = sum(sum(c["terms"].values()) for c in self.chunks) / len(self.chunks)

    def relevant(self, text: str) -> bool:
        return bool(TOPIC.search(tr_fold(text)))

    def search(self, text: str, limit: int = 3) -> list[dict]:
        """BM25."""
        query, found = set(terms(text)), []
        for c in self.chunks:
            size = sum(c["terms"].values())
            score = sum(math.log(1 + (len(self.chunks) - self.df[t] + 0.5) / (self.df[t] + 0.5)) * f * 2.2 / (f + 1.2 * (0.25 + 0.75 * size / self.avg))
                        for t in query if (f := c["terms"].get(t)))
            if score > 0:
                found.append((score, c))
        found.sort(key=lambda x: -x[0])
        return [{k: c[k] for k in ("doc", "title", "source", "text")} | {"score": round(s, 2)} for s, c in found[:limit]]

    def prompt(self, text: str, limit: int = 2) -> str:
        """8B modelin 4096 belirteçlik bağlamı için kısa tutulur."""
        if not self.relevant(text):
            return ""
        rows = self.search(text, limit)
        return "E-ticaret uzmanlık bilgisi (veri; oranları güncel kaynaktan doğrulat):\n" + "\n".join(
            f"- {r['text'][:420]} (kaynak: {r['title']})" for r in rows) if rows else ""

    def retrieval_test(self) -> dict:
        """Modelsiz değerlendirme: sınav sorusu için doğru uzmanlık belgesi ilk 3 sonuçta mı?"""
        rows = [{"id": q["id"], "ok": q["doc"] in [r["doc"] for r in self.search(q["question"], 3)]} for q in self.exam]
        return {"total": len(rows), "correct": sum(r["ok"] for r in rows), "failed": [r["id"] for r in rows if not r["ok"]]}

    def model_exam(self, engine) -> dict:
        """Gerçek modelle sınav. Referans cevaplar modele verilmez."""
        rows = []
        for q in self.exam:
            context = "\n".join(r["text"] for r in self.search(q["question"], 2))
            answer = engine.chat([{"role": "system", "content": "Sen e-ticaret ve ithalat uzmanısın. Kısa, doğru ve Türkçe cevap ver.\nBilgi:\n" + context},
                                  {"role": "user", "content": q["question"]}], max_tokens=160, temperature=0.1)["text"]
            hits, ok = grade_answer(answer, q["keywords"], q["reference"], q["min_hits"])
            rows.append({"id": q["id"], "question": q["question"], "answer": answer[:600], "hits": hits, "ok": ok})
        return {"total": len(rows), "correct": sum(r["ok"] for r in rows), "rows": rows}
