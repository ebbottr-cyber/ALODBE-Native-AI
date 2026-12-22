"""Uzmanlık değerlendirmesi: bilgi bulma, komut anlama ve (istenirse) gerçek modelle sınav.

Model ağırlığı değiştirmez. Yeni dersler yalnızca taslak üretilir; etkinleştirme panelden kullanıcınındır."""
from __future__ import annotations

import datetime as dt
import json
import time

from ..guardian.guardian import Busy
from ..guardian.rules import Action, Decision, decide
from ..intelligence.engine import EngineError
from . import intents


def scenario_test(knowledge) -> dict:
    """Türkçe komut -> doğru araç ve değişken. Gündelik cümlelerin komut sanılmadığını da ölçer."""
    failed = []
    for s in knowledge.scenarios:
        found = intents.parse(s["text"])
        ok = (found is None) if s["intent"] is None else bool(found and found[0] == s["intent"] and all(
            found[1].get(k) == v for k, v in s["args"].items()))
        if not ok:
            failed.append({"text": s["text"], "expected": s["intent"], "found": found and found[0]})
    return {"total": len(knowledge.scenarios), "correct": len(knowledge.scenarios) - len(failed), "failed": failed}


def self_check(c) -> dict:
    """Kurulum sonrası sağlık denetimi (veri değiştirmez, ağ kullanmaz)."""
    calc = c.calculate({"unit_cost": 100.0, "currency": "TRY", "origin": "tr", "qty": 10, "sale_price": 400.0})
    checks = {
        "veritabani": c.memory.integrity() == "ok",
        "bilgi_tabani": len(c.knowledge.docs) == 23,
        "komutlar": not scenario_test(c.knowledge)["failed"],
        "kar_hesabi": calc["scenarios"]["normal"]["complete"],
        "satin_alma_kapali": decide(Action.COMMERCIAL_TRANSACTION, True) is Decision.DENY and decide(Action.SUPPLIER_MESSAGE, True) is Decision.DENY,
        "parametreler": len(c.store.params.current()) > 20,
    }
    return {"ok": all(checks.values()), "checks": checks}


def train(c, engine, report_dir) -> dict:
    result = {"day": dt.date.today().isoformat(), "retrieval": c.knowledge.retrieval_test(), "scenarios": scenario_test(c.knowledge)}
    learned = c.learning.learn()
    result["drafts"] = [d["name"] for d in learned["drafts"]]
    result["prediction_errors"] = {k: learned["errors"][k] for k in ("n", "mean_error", "mean_abs_error")}
    result["experiment"] = c.learning.experiment()
    result["model_exam"] = {"status": "calistirilmadi"}
    if engine is not None:
        if not (engine.runtime_available() and engine.default_model()):
            result["model_exam"] = {"status": "model_yok"}
        else:
            try:
                exam = c.knowledge.model_exam(engine)
                c.store.set_setting("exam", {"at": time.time(), "total": exam["total"], "correct": exam["correct"]})
                result["model_exam"] = {"status": "tamam"} | exam
            except (EngineError, Busy, TimeoutError) as exc:
                result["model_exam"] = {"status": "hata", "detail": str(exc)}
    r, s = result["retrieval"], result["scenarios"]
    result["ok"] = r["correct"] / r["total"] >= 0.8 and s["correct"] == s["total"] and result["model_exam"]["status"] != "hata"
    report_dir.mkdir(parents=True, exist_ok=True)
    path = report_dir / f"commerce-egitim-{result['day']}.json"
    path.write_text(json.dumps(result, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    return {k: v for k, v in result.items() if k != "model_exam"} | {
        "model_exam": {k: v for k, v in result["model_exam"].items() if k != "rows"}, "report": str(path)}
