"""Yerel konu araması. Vektörler yalnızca etkin, onaylanmış derslerden türetilir."""
from __future__ import annotations

import math
import re
from collections import Counter, defaultdict

from .training import tr_fold
from ..memory.store import now, STOPWORDS

# Aynı kavramın sık kullanılan karşılıklarını tek boyutta birleştir.
_GROUPS = (
    ("butce", "gider", "harcama", "masraf"),
    ("gelir", "kazanc"), ("guvenlik", "koruma"), ("sifre", "parola"),
    ("yapay zeka", "ai"), ("gizlilik", "mahremiyet"), ("yanlis", "hata"),
    ("yedek", "backup"), ("bellek", "hafiza", "ram"), ("egitim", "ogrenme"),
    ("mail", "eposta"), ("verim", "performans"), ("hiz", "surat"),
)
_ALIASES = {word: group[0] for group in _GROUPS for word in group}
_STOP = {tr_fold(x) for x in STOPWORDS} | {"hangi", "olarak", "gore", "olan", "gerekir", "yapilir"}


def terms(text):
    words = re.findall(r"[a-z0-9]+", tr_fold(text).replace("yapay zeka", "ai"))
    return {_ALIASES.get(w, w[:6]) for w in words if len(w) >= 2 and w not in _STOP}


def study_facts(memory, employee: str, text: str, limit: int = 4) -> list[dict]:
    """Terim sıklığına göre konu seç, o konudaki ilgili örnekleri getir.
    Yanlış yapılmış konulara küçük öncelik ver. Sınav sorularına erişim yok.
    """
    query = terms(text)
    if not query:
        return []
    rows = memory.query(
        "SELECT f.*, i.topic, i.agent, i.level FROM training_items i JOIN facts f ON f.id=i.fact_id "
        "JOIN training_packs p ON p.id=i.pack_id "
        "WHERE p.status='approved' AND i.status='approved' AND f.active=1 AND f.superseded_by IS NULL "
        "AND (f.expires_at IS NULL OR f.expires_at>?) AND ((i.agent=? AND f.scope='employee' AND f.owner=?) "
        "OR (i.agent='ortak' AND f.scope='shared')) ORDER BY i.id LIMIT 1500", (now(), employee, employee))
    weak = {(r["agent"], r["topic"]) for r in memory.query(
        "SELECT DISTINCT agent, topic FROM retraining_plans WHERE status='open' AND agent IN (?, 'ortak')",
        (employee,))}
    topics = defaultdict(set)
    docs = []
    for row in rows:
        key = (row["agent"], row["topic"])
        tokens = terms(row["content"])
        topics[key].update(tokens | terms(row["topic"]))
        docs.append((key, tokens, row))
    df = Counter(t for vocab in topics.values() for t in vocab & query)
    weights = {t: math.log((1 + len(topics)) / freq) + 0.2 for t, freq in df.items()}
    def overlap(vocab):
        return sum(weights[t] for t in sorted(query & vocab))
    scores = {k: (overlap(vocab) + 2 * overlap(terms(k[1]))) * (1.3 if k in weak else 1)
              for k, vocab in topics.items()}
    ranked = [(scores[k] + 2 * overlap(tokens), row) for k, tokens, row in docs if scores[k] > 0]
    ranked.sort(key=lambda pair: (-pair[0], pair[1]["id"]))
    return [row for _, row in ranked[:limit]]
