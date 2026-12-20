"""ALODBE Model Lab: gelecekteki ince ayar için doğrulanmış veri seti hazırlığı.

Yalnızca kullanıcının olumlu geri bildirim verdiği soru-cevap çiftleri alınır. Veri zamana
göre sıralanır; en yeni %20 ayrı 'holdout' dosyasına yazılır (eğitimde kullanılmaz).
Model ağırlığı eğitimi (fine-tuning) V1.0.001'de UYGULANMADI; bu modül yalnızca veri hazırlar.
"""
from __future__ import annotations

import hashlib
import json
import time
from pathlib import Path

FINE_TUNING_STATUS = "planned"  # Bu sürümde eğitim yapılmaz.


def verified_pairs(memory) -> list[dict]:
    rows = memory.query(
        "SELECT a.id AS answer_id, a.content AS answer, a.created_at, "
        "(SELECT u.content FROM messages u WHERE u.conversation_id=a.conversation_id AND u.id<a.id "
        " AND u.role='user' ORDER BY u.id DESC LIMIT 1) AS question "
        "FROM messages a WHERE a.role='assistant' AND a.feedback=1 ORDER BY a.created_at, a.id")
    return [r for r in rows if r["question"] and not r["question"].startswith("/")]


def export(memory, out_dir: Path, name: str | None = None, holdout_fraction: float = 0.2) -> dict:
    pairs = verified_pairs(memory)
    if len(pairs) < 5:
        raise ValueError(f"Veri seti için en az 5 doğrulanmış (olumlu geri bildirimli) cevap gerekir; şu an {len(pairs)}")
    name = name or time.strftime("dataset-%Y%m%d-%H%M%S")
    target = Path(out_dir) / name
    target.mkdir(parents=True, exist_ok=False)
    cut = max(1, int(round(len(pairs) * (1 - holdout_fraction))))
    cut = min(cut, len(pairs) - 1)
    parts = {"train.jsonl": pairs[:cut], "holdout.jsonl": pairs[cut:]}
    digest = hashlib.sha256()
    for filename, rows in parts.items():
        lines = [json.dumps({"messages": [{"role": "user", "content": r["question"]},
                                          {"role": "assistant", "content": r["answer"]}],
                             "source_message_id": r["answer_id"]}, ensure_ascii=False) for r in rows]
        data = ("\n".join(lines) + "\n").encode("utf-8")
        digest.update(data)
        (target / filename).write_bytes(data)
    manifest = {"name": name, "created_at": time.strftime("%Y-%m-%dT%H:%M:%S"), "train_rows": cut,
                "holdout_rows": len(pairs) - cut, "split": "zaman sıralı; en yeni kayıtlar holdout",
                "sha256": digest.hexdigest(), "fine_tuning": FINE_TUNING_STATUS}
    (target / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    memory.execute("INSERT INTO datasets(name, path, train_rows, holdout_rows, sha256, created_at) VALUES (?,?,?,?,?,?)",
                   (name, str(target), cut, len(pairs) - cut, manifest["sha256"], time.time()))
    memory.event("beceri", "veri seti", manifest)
    return manifest


def status(memory) -> dict:
    return {"verified_pairs": len(verified_pairs(memory)), "fine_tuning": FINE_TUNING_STATUS,
            "datasets": memory.query("SELECT * FROM datasets ORDER BY id DESC LIMIT 20")}
