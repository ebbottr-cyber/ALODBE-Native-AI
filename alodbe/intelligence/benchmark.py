"""Türkçe cevap kalitesi ölçümü.

Sabit Türkçe soru seti modele sorulur; her cevap için Türkçe dil oranı, beklenen anahtar
kelimeler, düşünme metni sızıntısı ve süre ölçülür. Sonuç 'evaluations' tablosuna yazılır.
Bu ölçüm basit ve açıklanabilir bir göstergedir; insan değerlendirmesinin yerini tutmaz.
"""
from __future__ import annotations

import json
import time

from .textutil import has_thinking_leak, turkish_score

PROMPTS: tuple[dict, ...] = (
    {"soru": "Kendini iki cümleyle tanıt.", "beklenen": []},
    {"soru": "Türkiye'nin başkenti neresidir?", "beklenen": ["ankara"]},
    {"soru": "Bir haftada kaç gün vardır? Kısaca cevap ver.", "beklenen": ["7", "yedi"], "herhangi": True},
    {"soru": "Sağlıklı uyku için üç öneri yaz.", "beklenen": []},
    {"soru": "'Merhaba, nasılsın?' cümlesini İngilizceye çevir.", "beklenen": ["hello"]},
    {"soru": "Su kaç derecede kaynar (deniz seviyesinde)?", "beklenen": ["100"]},
    {"soru": "Bir e-postada toplantıyı ertelemek için kibar bir cümle yaz.", "beklenen": []},
    {"soru": "Yapay zekâ nedir? Bir paragrafta açıkla.", "beklenen": []},
)


def score_answer(prompt: dict, text: str) -> dict:
    lang = turkish_score(text)
    expected = [e.lower() for e in prompt["beklenen"]]
    lowered = text.lower()
    hits = [e for e in expected if e in lowered]
    if not expected:
        content_ok = bool(text.strip())
    elif prompt.get("herhangi"):
        content_ok = bool(hits)
    else:
        content_ok = len(hits) == len(expected)
    leak = has_thinking_leak(text)
    # Çeviri sorusunda İngilizce beklenir; dil puanı bu soruda hesaba katılmaz.
    lang_weight = 0.0 if "İngilizce" in prompt["soru"] else 0.5
    score = (lang["score"] * lang_weight) + (0.5 if content_ok else 0.0) + (0.0 if lang_weight else 0.5)
    if leak:
        score = 0.0
    return {"turkish": lang, "content_ok": content_ok, "thinking_leak": leak, "score": round(min(score, 1.0), 3)}


def run(engine, memory) -> dict:
    results = []
    profile = getattr(engine, "profile", "balanced")
    model = None
    for prompt in PROMPTS:
        answer = engine.chat([{"role": "system", "content": "Türkçe cevap ver."},
                              {"role": "user", "content": prompt["soru"]}], temperature=0.2)
        if model is None:
            model = answer["model"]
        if model != answer["model"] or profile != getattr(engine, "profile", "balanced"):
            raise ValueError("Ölçüm sırasında model veya profil değişti. Ölçümü tekrarlayın.")
        results.append({"soru": prompt["soru"], "cevap": answer["text"][:600], "sure_ms": answer["latency_ms"]}
                       | score_answer(prompt, answer["text"]))
    summary = {
        "profile": profile, "model": model, "context": engine.settings["context"], "questions": len(results),
        "average_score": round(sum(r["score"] for r in results) / len(results), 3),
        "average_latency_ms": int(sum(r["sure_ms"] for r in results) / len(results)),
        "thinking_leaks": sum(r["thinking_leak"] for r in results), "results": results, "time": time.time(),
    }
    memory.execute("INSERT INTO evaluations(model, kind, summary, created_at) VALUES (?, 'turkish', ?, ?)",
                   (model or "?", json.dumps(summary, ensure_ascii=False), time.time()))
    return summary


def latest(memory) -> list[dict]:
    rows = memory.query("SELECT * FROM evaluations WHERE kind='turkish' ORDER BY id DESC LIMIT 10")
    for row in rows:
        row["summary"] = json.loads(row["summary"])
    return rows
