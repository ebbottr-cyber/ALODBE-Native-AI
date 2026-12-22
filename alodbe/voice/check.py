"""Yerel ses öz denetimi: ALODBE kendi sesiyle komut söyler, aynı motor dinler. Mikrofon gerekmez.

Bu denetim kurulumun çalıştığını ve hızını gösterir; gerçek oda ve mikrofon başarısını ölçmez.
"""
from __future__ import annotations

import io
import wave

from . import engine as eng

CASES = [("Alodbe, saat kaç?", "command", "saat kaç"), ("Alodbe, bugün neyim var?", "command", "bugün neyim var"),
         ("Alodbe, alışveriş listesine süt, ekmek ve zeytin ekle.", "command", "zeytin"),
         ("Alodbe, markete dört yüz elli lira harcadım.", "command", "450 lira"),
         ("Alodbe, yirmi dokuz ekime kaç gün var?", "command", "29 ekim"),
         ("Alodbe, yarın dokuzda faturayı ödememi hatırlat.", "command", "hatırlat"),
         ("Alodbe, mutfakta gaz kokusu var, ne yapmalıyım?", "command", "gaz kokusu"),
         ("Alodbe, bana kısa bir özür mesajı yaz.", "command", "özür mesajı"),
         ("Bugün hava çok güzel, değil mi?", "ignored", "")]


def pcm16k(wav: bytes) -> bytes:
    import numpy as np
    with wave.open(io.BytesIO(wav)) as handle:
        rate, data = handle.getframerate(), np.frombuffer(handle.readframes(handle.getnframes()), dtype="<i2")
    size = int(len(data) * eng.RATE / rate)
    data = np.interp(np.arange(size) * rate / eng.RATE, np.arange(len(data)), data)
    return np.concatenate([np.zeros(3200), data, np.zeros(6400)]).astype("<i2").tobytes()


def self_check(voice, cases=CASES) -> dict:
    voice.warm()
    rows = []
    for text, kind, part in cases:
        out = voice.hear(pcm16k(voice.say(text)))
        ok = out["kind"] == kind and part in out["text"].replace("İ", "i").lower()
        rows.append({"said": text, "heard": out["text"], "kind": out["kind"], "engine": out["engine"], "ms": out["ms"], "ok": ok})
    passed = sum(r["ok"] for r in rows)
    return {"ok": passed >= len(rows) - 2 and rows[0]["ok"], "passed": passed, "total": len(rows), "rows": rows}
