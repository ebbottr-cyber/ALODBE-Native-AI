"""Model çıktısı için yardımcılar: düşünme metnini ayıklama ve Türkçe kalite ölçümü."""
from __future__ import annotations

import re

THINK_BLOCK = re.compile(r"<(think|thinking|reasoning)>.*?</\1>", re.IGNORECASE | re.DOTALL)
THINK_OPEN = re.compile(r"<(think|thinking|reasoning)>.*\Z", re.IGNORECASE | re.DOTALL)
THINK_CLOSE_ONLY = re.compile(r"\A.*?</(think|thinking|reasoning)>", re.IGNORECASE | re.DOTALL)
SPECIAL = re.compile(r"<\|[^|>]{1,40}\|>")

TURKISH_CHARS = set("çğıöşüÇĞİÖŞÜ")
TURKISH_WORDS = {
    "ve", "bir", "bu", "için", "ile", "da", "de", "çok", "daha", "olarak", "gibi", "ama", "veya", "en",
    "ne", "mi", "mı", "var", "yok", "olan", "her", "kadar", "sonra", "önce", "şu", "o", "ben", "sen",
    "biz", "siz", "nasıl", "neden", "evet", "hayır", "değil", "ise", "ki", "bunu", "şey", "size",
    "yardımcı", "olabilir", "olur", "edebilirim", "merhaba", "teşekkür", "lütfen", "tabii", "kısaca",
}
ENGLISH_WORDS = {"the", "and", "is", "are", "you", "to", "of", "in", "that", "it", "for", "with", "this",
                 "what", "can", "will", "be", "have", "not", "your", "here", "there", "which", "would"}
WORD = re.compile(r"[^\W\d_]+", re.UNICODE)


def strip_thinking(text: str) -> str:
    """Düşünme bloklarını ve özel belirteçleri kaldırır; kullanıcıya yalnızca cevap kalır."""
    text = THINK_BLOCK.sub("", text or "")
    text = THINK_CLOSE_ONLY.sub("", text)  # Açılışı şablonda kalmış, kapanışı çıktıda olan düşünce.
    text = THINK_OPEN.sub("", text)  # Kapanmamış düşünme bloğu: tamamı gizlenir.
    text = SPECIAL.sub("", text)
    return text.strip()


def has_thinking_leak(text: str) -> bool:
    lowered = (text or "").lower()
    return any(tag in lowered for tag in ("<think", "</think", "<reasoning", "<thinking"))


def turkish_score(text: str) -> dict:
    """Basit, açıklanabilir Türkçe ölçümü: Türkçe karakter ve sık kelime oranı, İngilizce sızıntısı."""
    words = [w.lower() for w in WORD.findall(text or "")]
    if not words:
        return {"score": 0.0, "words": 0, "turkish_ratio": 0.0, "english_ratio": 0.0, "turkish_chars": False}
    tr = sum(1 for w in words if w in TURKISH_WORDS)
    en = sum(1 for w in words if w in ENGLISH_WORDS)
    chars = any(c in TURKISH_CHARS for c in text)
    tr_ratio, en_ratio = tr / len(words), en / len(words)
    score = min(1.0, tr_ratio * 4) * 0.6 + (0.3 if chars else 0.0) + (0.1 if en_ratio < 0.05 else 0.0)
    score -= min(0.5, en_ratio * 3)
    return {"score": round(max(0.0, min(1.0, score)), 3), "words": len(words),
            "turkish_ratio": round(tr_ratio, 3), "english_ratio": round(en_ratio, 3), "turkish_chars": chars}
