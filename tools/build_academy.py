"""Akademi V2 içerik derleyicisi: academy_src/*.txt -> eğitim paketleri (JSON) + ayrı sınav dosyaları + manifest.

Kaynak biçimi (satır tabanlı, UTF-8):
  @agent arin                 paket sahibi ajan (ortak = herkes)
  @title ...                  paket başlığı
  @version 2.0.0
  @source ...                 sonraki kayıtların kaynağı/referansı
  @level 1..5                 sonraki kayıtların seviyesi
  @topic ...                  sonraki kayıtların konusu
  F: bilgi
  Q: soru || cevap
  S: görev senaryosu || doğru yaklaşım
  E: sık hata || çözüm
  D: karar durumu || karar ve gerekçe
  X: sınav sorusu || örnek doğru cevap || anahtar1; anahtar2|eşanlamlı; anahtar3

Denetimler: tekrarlı kayıt yok, sınav soruları eğitim sorularından ayrı (benzerlik denetimi),
her seviyede sınav sorusu var, her kayıtta kaynak/konu/seviye/zorluk/doğrulama durumu bulunur.
Kullanım: python tools/build_academy.py academy_src ÇIKTI_KLASÖRÜ
"""
from __future__ import annotations

import hashlib
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from alodbe.academy.training import (DIFFICULTY, KINDS, LEVELS, min_hits_for, tr_fold,  # noqa: E402
                                     validate_exam, validate_pack)
from alodbe.office.registry import Office  # noqa: E402

TARGETS = {"fact": 300, "qa": 150, "scenario": 100, "error": 50, "decision": 50, "exam": 100}
PREFIX = {"F": "fact", "Q": "qa", "S": "scenario", "E": "error", "D": "decision", "X": "exam"}
FIELDS = {"fact": ("text",), "qa": ("question", "answer"), "scenario": ("situation", "approach"),
          "error": ("error", "solution"), "decision": ("situation", "decision")}
VERIFICATION = "onay_bekliyor"
AUTHOR = "hazırlayan: Claude (yapay zekâ, genel bilgi); kaynaktan birebir doğrulanmadı"
WORDS = re.compile(r"\w+", re.UNICODE)


def short_hash(text: str) -> str:
    return hashlib.sha256(tr_fold(text).encode("utf-8")).hexdigest()[:10]


def words(text: str) -> set[str]:
    return {w for w in WORDS.findall(tr_fold(text)) if len(w) > 2}


def similar(a: str, b: str) -> float:
    wa, wb = words(a), words(b)
    return len(wa & wb) / max(1, len(wa | wb))


def parse(path: Path) -> tuple[dict, dict]:
    meta = {"agent": None, "title": None, "version": "2.0.0"}
    source, level, topic = None, None, None
    items, questions = [], []
    for no, raw in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        where = f"{path.name}:{no}"
        if line.startswith("@"):
            key, _, value = line[1:].partition(" ")
            value = value.strip()
            if key in ("agent", "title", "version"):
                meta[key] = value
            elif key == "source":
                source = value
            elif key == "level":
                level = int(value)
            elif key == "topic":
                topic = value
            else:
                raise SystemExit(f"{where}: bilinmeyen yönerge @{key}")
            continue
        tag, sep, body = line.partition(":")
        if not sep or tag not in PREFIX:
            raise SystemExit(f"{where}: satır F:/Q:/S:/E:/D:/X: ile başlamalı")
        if not (meta["agent"] and source and level in LEVELS and topic):
            raise SystemExit(f"{where}: @agent/@source/@level/@topic önce verilmeli")
        kind = PREFIX[tag]
        parts = [p.strip() for p in body.split("||")]
        ref = f"{source} · {AUTHOR}"
        if kind == "exam":
            if len(parts) != 3:
                raise SystemExit(f"{where}: X: soru || cevap || anahtarlar")
            kws = [k.strip() for k in parts[2].split(";") if k.strip()]
            questions.append({"id": f"{meta['agent']}.x{level}.{short_hash(parts[0])}", "level": level, "topic": topic,
                              "question": parts[0], "reference": parts[1], "keywords": kws,
                              "min_hits": min_hits_for(kws), "source": ref})
            continue
        fields = FIELDS[kind]
        if len(parts) != len(fields) or not all(parts):
            raise SystemExit(f"{where}: {tag}: {len(fields)} parça bekleniyor")
        item = {"id": f"{meta['agent']}.{kind[0]}{level}.{short_hash(' '.join(parts))}", "kind": kind, "level": level,
                "topic": topic, "source": ref, "difficulty": DIFFICULTY[level], "verification": VERIFICATION}
        item.update(dict(zip(fields, parts)))
        items.append(item)
    pack = {"id": f"academy-v2.{meta['agent']}", "agent": meta["agent"], "title": meta["title"],
            "version": meta["version"], "items": items}
    exam = {"agent": meta["agent"], "version": meta["version"], "questions": questions}
    return pack, exam


def check(pack: dict, exam: dict, office: Office) -> list[str]:
    problems = validate_pack(pack, office) + validate_exam(exam, office)
    seen = {}
    for item in pack["items"]:
        key = " ".join(sorted(words(json.dumps({k: v for k, v in item.items() if k in sum(FIELDS.values(), ())},
                                               ensure_ascii=False))))
        if key in seen:
            problems.append(f"tekrarlı kayıt: {item['id']} ~ {seen[key]}")
        seen[key] = item["id"]
    train_texts = [i.get("question") or i.get("situation") or i.get("text") or i.get("error") for i in pack["items"]]
    for q in exam["questions"]:
        for t in train_texts:
            if similar(q["question"], t) >= 0.6:
                problems.append(f"sınav sorusu eğitim kaydına çok benziyor: {q['id']} ~ {t[:60]}")
    levels = {q["level"] for q in exam["questions"]}
    missing = [lv for lv in LEVELS if lv not in levels]
    if missing:
        problems.append(f"sınav sorusu olmayan seviyeler: {missing}")
    return problems


def main(argv: list[str]) -> int:
    src, out = Path(argv[0]), Path(argv[1])
    office = Office()
    (out / "packs").mkdir(parents=True, exist_ok=True)
    (out / "exams").mkdir(parents=True, exist_ok=True)
    manifest = {"name": "ALODBE-ACADEMY-V2", "version": "2.0.0", "requires_app": "1.2.2",
                "fine_tuning": False, "verification_default": VERIFICATION, "targets_per_agent": TARGETS,
                "agents": {}, "files": {}}
    all_problems = []
    for path in sorted(src.glob("*.txt")):
        pack, exam = parse(path)
        problems = check(pack, exam, office)
        all_problems += [f"{path.name}: {p}" for p in problems]
        counts = {k: sum(1 for i in pack["items"] if i["kind"] == k) for k in KINDS}
        counts["exam"] = len(exam["questions"])
        per_level = {lv: sum(1 for q in exam["questions"] if q["level"] == lv) for lv in LEVELS}
        manifest["agents"][pack["agent"]] = {"title": pack["title"], "counts": counts, "exam_per_level": per_level,
                                             "sources": sorted({i["source"].split(" · ")[0] for i in pack["items"]})}
        for kind, data in (("packs", pack), ("exams", exam)):
            target = out / kind / f"{pack['agent']}.json"
            target.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
            manifest["files"][f"{kind}/{target.name}"] = hashlib.sha256(target.read_bytes()).hexdigest()
    totals = {k: sum(a["counts"][k] for a in manifest["agents"].values()) for k in list(KINDS) + ["exam"]}
    manifest["totals"] = totals
    if all_problems:
        # Doğrulanmamış çıktı paket olarak kullanılmasın: manifest yazılmaz.
        (out / "manifest.json").unlink(missing_ok=True)
        print("\n".join(all_problems))
        return 1
    (out / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps({"agents": len(manifest["agents"]), "totals": totals}))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
