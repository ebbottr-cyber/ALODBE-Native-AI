"""Modelsiz denetimler ve isteğe bağlı gerçek model sınavı."""
from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

from ..guardian.guardian import Busy
from ..intelligence.engine import EngineError
from . import daily, turkish

SCENARIOS = json.loads(Path(__file__).with_name("senaryolar.json").read_text(encoding="utf-8"))


def scenario_test() -> dict:
    now = dt.datetime.fromisoformat(SCENARIOS["now"])
    failed = []
    for s in SCENARIOS["daily"]:
        found = daily.parse(s["text"], now)
        args = {k: str(v) if isinstance(v, dt.date) else v for k, v in found[1].items()} if found else {}
        if (found and found[0]) != s["intent"] or any(args.get(k) != v for k, v in s.get("args", {}).items()):
            failed.append({"text": s["text"], "expected": s["intent"], "found": found and [found[0], str(args)]})
    for s in SCENARIOS["turkish"]:
        if (got := turkish.correct(s["in"])[0]) != s["out"]:
            failed.append({"text": s["in"], "expected": s["out"], "found": got})
    total = len(SCENARIOS["daily"]) + len(SCENARIOS["turkish"])
    return {"total": total, "correct": total - len(failed), "failed": failed}


def retrieval_test(knowledge) -> dict:
    rows = [(q["id"], q["doc"] in [r["doc"] for r in knowledge.search(q["question"], 3)]) for q in knowledge.practice + knowledge.exam]
    return {"total": len(rows), "correct": sum(ok for _, ok in rows), "failed": [i for i, ok in rows if not ok]}


def self_check(a) -> dict:
    checks = {"veritabani": a.memory.integrity() == "ok", "bilgi_bankasi": len(a.knowledge.docs) == 33, "senaryolar": not scenario_test()["failed"]}
    return {"ok": all(checks.values()), "checks": checks}


def train(a, with_model: bool, count: int, report_dir) -> dict:
    result = {"day": dt.date.today().isoformat(), "retrieval": retrieval_test(a.knowledge), "scenarios": scenario_test(), "model_exam": {"status": "calistirilmadi"}, "studied": []}
    if with_model and not (a.engine.runtime_available() and a.engine.default_model()):
        result["model_exam"] = {"status": "model_yok"}
    elif with_model:
        try:
            seen = set()
            for _ in range(count):
                if not (q := a.study.next(0, False, seen)):
                    break
                seen.add(q["id"])
                result["studied"].append(a.study.study(q, "betik"))
            result["model_exam"] = {"status": "tamam"} | a.study.exam()
        except (EngineError, Busy, TimeoutError) as exc:
            result["model_exam"] = {"status": "hata", "detail": str(exc)}
    r, s = result["retrieval"], result["scenarios"]
    result["ok"] = r["correct"] / r["total"] >= .9 and s["correct"] == s["total"] and result["model_exam"]["status"] != "hata"
    report_dir.mkdir(parents=True, exist_ok=True)
    path = report_dir / f"asistan-egitim-{result['day']}.json"
    path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    return {"ok": result["ok"], "retrieval": r, "scenarios": s, "studied": len(result["studied"]),
            "model_exam": {k: v for k, v in result["model_exam"].items() if k != "rows"}, "report": str(path)}
