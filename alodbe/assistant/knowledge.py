"""Günlük yaşam ve Türkçe bilgi bankası. Her belgede bir çalışma, bir de ayrı tutulan sınav sorusu vardır."""
from __future__ import annotations

import re
from pathlib import Path

from ..academy.training import tr_fold
from ..commerce.knowledge import Knowledge, terms

ROOT = Path(__file__).with_name("knowledge")
LANGUAGE_FROM = 30  # 31 ve sonrası: Türkçe
MIN_SCORE = 4.6
# Tek başına konu göstermeyen sık sözcükler (5 harflik gövde)
WEAK = set(terms("yapmak yapayım yapmalıyım istiyorum önerirsin olur bana benim sen senin gerek lazım iyi kötü bugün yarın yeni önce sonra zaman söyle anlat merhaba "
                 "teşekkür nasılsın hikâye yaz bilgi soru cevap doğru yanlış çok güzel kadar neler hakkında ben beni kullan başla büyük küçük bütün ilgili"))


class DailyKnowledge(Knowledge):
    def __init__(self, root: Path = ROOT):
        self.docs, self.chunks, self.practice, self.exam = [], [], [], []
        for path in sorted(root.glob("*.md")):
            blocks = [b.strip() for b in path.read_text(encoding="utf-8").split("\n\n") if b.strip()]
            doc, title = path.stem[:2], blocks[0].lstrip("# ").strip()
            source, _, hints = blocks[1].removeprefix("kaynak:").partition("arama:")
            source = source.strip()
            area = "turkce" if int(doc) > LANGUAGE_FROM else "gunluk"
            questions = [line[2:].split("||") for line in blocks[-1].splitlines()]
            self.docs.append({"id": doc, "file": path.name, "title": title, "source": source, "area": area, "chunks": len(blocks) - 3})
            self.chunks += [{"doc": doc, "title": title, "source": source, "text": b, "area": area, "hints": hints} for b in blocks[2:-1]]
            for bucket, kind, (question, reference, keywords, minimum) in zip((self.practice, self.exam), ("calisma", "sinav"), questions, strict=True):
                bucket.append({"id": f"{area}.{doc}.{kind}", "area": area, "doc": doc, "question": question.strip(), "reference": reference.strip(),
                               "keywords": [k.strip() for k in keywords.split(";")], "min_hits": int(minimum)})
        self.cases, self.scenarios = [], []
        self.index()

    def index(self):
        """'arama:' satırı, gündelik söyleyişi belgeye bağlayan eş anlamlıları taşır; modele gösterilmez."""
        for c in self.chunks:
            c["body"], c["text"] = c["text"], c["text"] + " " + c["hints"]
        super().index()
        for c in self.chunks:
            c["text"] = c.pop("body")

    def relevant(self, text: str) -> bool:
        if not set(terms(text)) - WEAK:
            return False
        rows = self.search(text, 1)
        return bool(rows) and rows[0]["score"] >= MIN_SCORE

    def search(self, text: str, limit: int = 3) -> list[dict]:
        words = [w for w in re.findall(r"\w+", tr_fold(text)) if w[:5] not in WEAK]
        return super().search(" ".join(words) or text, limit)
