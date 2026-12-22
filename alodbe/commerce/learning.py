"""Learning Engine: geri bildirim, gerçek satış sonucu, tahmin hatası, sürümlü ve test edilen kurallar.

Yeni kural 'taslak' başlar, ayrılmış sonuçlarda sınanır, kullanıcı etkinleştirirse kullanılır, geri alınabilir.
Kurallar yalnızca aşağıdaki kapalı biçimlerden oluşan veridir; kod veya güvenlik kuralı değiştiremez."""
from __future__ import annotations

import datetime as dt
import importlib.util
import json
import statistics
import time
from collections import defaultdict

from . import scoring
from .service import coverage, tokens

MIN_RULE_SALES = 6
MIN_MODEL_SALES = 50
SCALABLE = ("ad_rate", "return_rate", "commission", "domestic_cargo", "intl_freight")
FEATURES = (*scoring.WEIGHTS, "price", "reliability")


def validate_rule(rule: dict) -> dict:
    kind = rule.get("type")
    if kind == "keyword_adjust":
        points = float(rule["points"])
        if not -25 <= points <= 10 or not tokens(rule["match"]):
            raise ValueError("Puan düzeltmesi -25 ile +10 arasında olmalı")
        return {"type": kind, "match": str(rule["match"])[:80], "points": points}
    if kind == "param_scale":
        factor = float(rule["factor"])
        if rule.get("param") not in SCALABLE or not 0.5 <= factor <= 3:
            raise ValueError("Ölçek yalnızca işletme maliyetlerinde ve 0,5-3 aralığında olabilir")
        return {"type": kind, "param": rule["param"], "category": str(rule.get("category") or "")[:40], "factor": round(factor, 3)}
    if kind == "weights":
        weights = {k: float(rule["weights"][k]) for k in scoring.WEIGHTS}
        if abs(sum(weights.values()) - 100) > 0.5 or min(weights.values()) < 2 or max(weights.values()) > 45:
            raise ValueError("Ağırlıklar 2-45 arasında ve toplamı 100 olmalı")
        return {"type": kind, "weights": weights}
    raise ValueError("Desteklenmeyen kural türü")


class Learning:
    def __init__(self, store):
        self.store = store
        self.memory = store.memory

    # -- geri bildirim ve gerçek sonuç ---------------------------------------------------------
    def feedback(self, product_id: int, kind: str, reason: str = "") -> dict:
        status = {"favori": "favori", "reddet": "reddedildi", "aday": "aday", "basarili": "basarili", "basarisiz": "basarisiz"}.get(kind)
        if not status:
            raise ValueError("Geçersiz geri bildirim")
        self.store.product(product_id)
        self.memory.execute("INSERT INTO commerce_feedback(product_id, kind, reason, created_at) VALUES (?,?,?,?)",
                            (product_id, kind, reason.strip()[:300], time.time()))
        self.memory.execute("UPDATE commerce_products SET status=?, updated_at=? WHERE id=?", (status, time.time(), product_id))
        return self.store.product(product_id)

    def add_sale(self, product_id: int, period_start: str, period_end: str, units: int, net_revenue: float, net_profit: float,
                 returned_units: int = 0, note: str = "") -> dict:
        self.store.product(product_id)
        start, end = dt.date.fromisoformat(period_start), dt.date.fromisoformat(period_end)
        if end < start or units <= 0 or not 0 <= returned_units <= units or net_revenue <= 0:
            raise ValueError("Dönem, adet, iade ve KDV hariç net ciro değerlerini kontrol edin")
        begin = dt.datetime.combine(start, dt.time.max).timestamp()
        # Tahmin, satış dönemi başlamadan önceki son tahmindir; sonradan yapılan tahmin sonuçla eşleştirilmez.
        prediction = self.memory.one("SELECT id FROM commerce_predictions WHERE product_id=? AND created_at<=? ORDER BY id DESC LIMIT 1",
                                     (product_id, begin))
        self.memory.execute(
            "INSERT INTO commerce_sales(product_id, prediction_id, period_start, period_end, units, returned_units, net_revenue, "
            "net_profit, note, created_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
            (product_id, prediction and prediction["id"], period_start, period_end, units, returned_units, net_revenue,
             net_profit, note[:300], time.time()))
        self.feedback(product_id, "basarili" if net_profit > 0 else "basarisiz", "gerçek satış sonucu")
        return self.errors(product_id)

    def results(self, product_id: int | None = None) -> list[dict]:
        rows = self.memory.query(
            "SELECT s.*, p.title, p.category, p.keyword, r.margin AS predicted, r.score AS predicted_score, r.features FROM commerce_sales s "
            "JOIN commerce_products p ON p.id=s.product_id LEFT JOIN commerce_predictions r ON r.id=s.prediction_id "
            + ("WHERE s.product_id=? " if product_id else "") + "ORDER BY s.period_start, s.id", (product_id,) if product_id else ())
        for r in rows:
            r["actual"] = r["net_profit"] / r["net_revenue"]
            r["error"] = r["actual"] - r["predicted"] if r["predicted"] is not None else None
            r["features"] = json.loads(r["features"]) if r["features"] else None
        return rows

    def errors(self, product_id: int | None = None) -> dict:
        rows = [r for r in self.results(product_id) if r["error"] is not None]
        errs = [r["error"] for r in rows]
        return {"n": len(errs), "mean_error": round(statistics.mean(errs), 4) if errs else None,
                "mean_abs_error": round(statistics.mean(map(abs, errs)), 4) if errs else None,
                "rows": [{k: r[k] for k in ("id", "product_id", "title", "period_start", "units", "predicted", "actual", "error")} for r in rows[-50:]]}

    # -- kurallar ----------------------------------------------------------------------------------
    def propose(self, name: str, rule: dict, lesson: str) -> dict | None:
        rule = validate_rule(rule)
        body = json.dumps(rule, ensure_ascii=False, sort_keys=True)
        last = self.memory.one("SELECT * FROM commerce_rules WHERE name=? ORDER BY version DESC LIMIT 1", (name,))
        if last and last["rule"] == body:
            return None
        now = time.time()
        rule_id = self.memory.execute(
            "INSERT INTO commerce_rules(name, version, rule, lesson, status, created_at, updated_at) VALUES (?,?,?,?, 'taslak', ?,?)",
            (name, (last["version"] if last else 0) + 1, body, lesson[:500], now, now))
        return self.rule(rule_id)

    def rule(self, rule_id: int) -> dict:
        row = self.memory.one("SELECT * FROM commerce_rules WHERE id=?", (rule_id,))
        if not row:
            raise KeyError("Kural bulunamadı")
        return row | {"rule": json.loads(row["rule"]), "evaluation": json.loads(row["evaluation"]) if row["evaluation"] else None}

    def rules(self) -> list[dict]:
        return [self.rule(r["id"]) for r in self.memory.query("SELECT id FROM commerce_rules ORDER BY id DESC LIMIT 100")]

    def _set(self, rule_id: int, status: str, evaluation: dict | None = None):
        self.memory.execute("UPDATE commerce_rules SET status=?, evaluation=coalesce(?, evaluation), updated_at=? WHERE id=?",
                            (status, json.dumps(evaluation, ensure_ascii=False) if evaluation else None, time.time(), rule_id))

    def learn(self) -> dict:
        """Ret nedenleri ve gerçek sonuçlardan taslak ders üretir. Hiçbirini etkinleştirmez."""
        created = []
        rejected = self.memory.query("SELECT keyword, count(*) AS n FROM commerce_products WHERE status IN ('reddedildi','basarisiz') "
                                     "AND keyword!='' GROUP BY keyword HAVING n>=3")
        for r in rejected:
            kept = self.memory.one("SELECT count(*) AS n FROM commerce_products WHERE keyword=? AND status IN ('favori','basarili')",
                                   (r["keyword"],))["n"]
            if r["n"] >= 3 * max(1, kept):
                created.append(self.propose(f"ret:{r['keyword']}", {"type": "keyword_adjust", "match": r["keyword"], "points": -10},
                                            f"'{r['keyword']}' aramasında {r['n']} ürün reddedildi veya başarısız oldu"))
        groups = defaultdict(list)
        for r in self.results():
            if r["error"] is not None:
                groups[r["category"]].append(r)
        for category, rows in groups.items():
            errs = [r["error"] for r in rows]
            if len(errs) >= MIN_RULE_SALES and statistics.mean(errs) < -0.03:
                # Marj sistematik olarak iyimser: farkı reklam gideri varsayımına yansıt.
                base = self.store.params.value("ad_rate", [category], 0.1) or 0.1
                train = errs[:max(3, len(errs) * 2 // 3)]
                # Net ciroya göre marj farkı ~ reklam oranı farkı (iki taraf da KDV hariç).
                factor = max(0.5, min(3.0, 1 - statistics.mean(train) / base))
                created.append(self.propose(f"marj:{category}", {"type": "param_scale", "param": "ad_rate", "category": category, "factor": factor},
                                            f"{category}: {len(errs)} satış döneminde marj ortalama {-statistics.mean(errs) * 100:.1f} puan iyimser tahmin edildi"))
        created = [c for c in created if c]
        self.store.log("Learning Engine", f"{len(created)} yeni taslak ders")
        return {"drafts": created, "errors": self.errors(), "note": "Dersler test edilip onaylanmadan puanlamaya girmez."}

    def test(self, rule_id: int) -> dict:
        row = self.rule(rule_id)
        if row["status"] in ("etkin", "emekli"):
            raise ValueError("Yalnızca taslak kural test edilir")
        rule = row["rule"]
        if rule["type"] == "keyword_adjust":
            rows = self.memory.query("SELECT title, keyword, status FROM commerce_products WHERE status!='aday'")
            hit = [r for r in rows if coverage(rule["match"], f"{r['title']} {r['keyword']}") == 1]
            bad = sum(r["status"] in ("reddedildi", "basarisiz") for r in hit)
            good = len(hit) - bad
            result = {"etkilenen": len(hit), "olumsuz": bad, "olumlu": good, "yontem": "kullanıcı kararlarıyla geriye dönük test"}
            passed = bad >= 3 and bad >= 3 * max(1, good) if rule["points"] < 0 else good >= 3 and good >= 3 * max(1, bad)
        elif rule["type"] == "param_scale":
            rows = [r for r in self.results() if r["error"] is not None and rule["category"] in ("", r["category"])]
            holdout = rows[max(3, len(rows) * 2 // 3):]
            base = self.store.params.value(rule["param"], [rule["category"]], 0) or 0
            delta = base * (rule["factor"] - 1) if rule["param"] in ("ad_rate", "commission") else None
            if delta is None or len(holdout) < 2:
                result, passed = {"neden": "ayrılmış test verisi yetersiz"}, False
            else:
                before = statistics.mean(abs(r["error"]) for r in holdout)
                after = statistics.mean(abs(r["error"] + delta) for r in holdout)
                result, passed = {"ayrilan_satis": len(holdout), "once_ortalama_hata": round(before, 4), "sonra_ortalama_hata": round(after, 4)}, after < before
        else:
            rows = [r for r in self.results() if r["features"]]
            holdout = rows[len(rows) * 7 // 10:]
            if len(holdout) < 10:
                result, passed = {"neden": "en az 10 ayrılmış satış sonucu gerekir"}, False
            else:
                actual = [r["actual"] for r in holdout]
                ranks = [spearman([scoring.total(r["features"], w)["score"] for r in holdout], actual) for w in (None, rule["weights"])]
                result, passed = {"once_siralama": ranks[0], "sonra_siralama": ranks[1], "ayrilan_satis": len(holdout)}, ranks[1] > ranks[0]
        self._set(rule_id, "test_gecti" if passed else "test_kaldi", result)
        return self.rule(rule_id)

    def activate(self, rule_id: int) -> dict:
        row = self.rule(rule_id)
        if row["status"] not in ("test_gecti", "emekli") or not row["evaluation"]:
            raise ValueError("Yalnızca testi geçen kural etkinleştirilebilir")
        with self.memory.transaction() as db:
            sql = "UPDATE commerce_rules SET status='emekli', updated_at=? WHERE status='etkin' AND (name=?" + \
                  (" OR json_extract(rule, '$.type')='weights')" if row["rule"]["type"] == "weights" else ")")
            db.execute(sql, (time.time(), row["name"]))
            db.execute("UPDATE commerce_rules SET status='etkin', updated_at=? WHERE id=?", (time.time(), rule_id))
        return self.rule(rule_id)

    def retire(self, rule_id: int) -> dict:
        """Etkin kuralı geri alır; varsa bir önceki sürüm yeniden etkinleşir."""
        row = self.rule(rule_id)
        if row["status"] != "etkin":
            raise ValueError("Kural etkin değil")
        self._set(rule_id, "emekli")
        previous = self.memory.one("SELECT id FROM commerce_rules WHERE name=? AND version<? AND status='emekli' "
                                   "ORDER BY version DESC LIMIT 1", (row["name"], row["version"]))
        if previous:
            self._set(previous["id"], "etkin")
        return self.rule(rule_id)

    # -- deneysel modeller ----------------------------------------------------------------------------
    def experiment(self) -> dict:
        """Yeterli gerçek satış varsa LightGBM ve River'ı mevcut puanla karşılaştırır. Sonuç üretime uygulanmaz."""
        rows = [r for r in self.results() if r["features"]]
        report = {"samples": len(rows), "required": MIN_MODEL_SALES, "applied": False, "models": {},
                  "installed": {m: importlib.util.find_spec(m) is not None for m in ("lightgbm", "river")}}
        if len(rows) < MIN_MODEL_SALES:
            return report | {"status": "veri_yetersiz"}
        if not any(report["installed"].values()):
            return report | {"status": "kutuphane_yok"}
        x = [[float("nan") if r["features"].get(k) is None else float(r["features"][k]) for k in FEATURES] for r in rows]
        y = [r["actual"] for r in rows]
        cut = len(rows) * 7 // 10
        actual = y[cut:]
        report["models"]["mevcut_puan"] = {"siralama": spearman([r["predicted_score"] for r in rows[cut:]], actual)}
        if report["installed"]["lightgbm"]:
            import lightgbm
            import numpy
            data = lightgbm.Dataset(numpy.array(x[:cut]), label=numpy.array(y[:cut]))
            model = lightgbm.train({"objective": "regression", "num_leaves": 7, "min_data_in_leaf": 5, "learning_rate": 0.05,
                                    "num_threads": 2, "verbosity": -1, "seed": 7}, data, num_boost_round=80)
            pred = list(model.predict(numpy.array(x[cut:])))
            report["models"]["lightgbm"] = {"siralama": spearman(pred, actual),
                                            "ort_hata": round(statistics.mean(abs(a - b) for a, b in zip(pred, actual)), 4)}
        if report["installed"]["river"]:
            from river import linear_model, preprocessing
            model, pred = preprocessing.StandardScaler() | linear_model.LinearRegression(), []
            for i, (row, target) in enumerate(zip(x, y)):  # önce tahmin, sonra öğren
                features = {k: 0.0 if v != v else v for k, v in zip(FEATURES, row)}
                if i >= cut:
                    pred.append(model.predict_one(features))
                model.learn_one(features, target)
            report["models"]["river"] = {"siralama": spearman(pred, actual),
                                         "ort_hata": round(statistics.mean(abs(a - b) for a, b in zip(pred, actual)), 4)}
        self.store.set_setting("experiment", report | {"at": time.time()})
        return report | {"status": "deneysel"}

    def status(self) -> dict:
        return {"errors": self.errors(), "rules": self.rules(), "sales": len(self.results()), "model_required": MIN_MODEL_SALES,
                "experiment": self.store.setting("experiment"),
                "rejected": self.store.products(status="reddedildi", sort="new", limit=50),
                "failed": self.store.products(status="basarisiz", sort="new", limit=50),
                "successful": self.store.products(status="basarili", sort="new", limit=50),
                "log": self.memory.query("SELECT * FROM commerce_log WHERE level!='bilgi' ORDER BY id DESC LIMIT 50")}


def spearman(a: list[float], b: list[float]) -> float:
    def ranks(values):
        order = sorted(range(len(values)), key=values.__getitem__)
        out, i = [0.0] * len(values), 0
        while i < len(order):
            j = i
            while j + 1 < len(order) and values[order[j + 1]] == values[order[i]]:
                j += 1
            for k in range(i, j + 1):
                out[order[k]] = (i + j) / 2
            i = j + 1
        return out
    try:
        return round(statistics.correlation(ranks(a), ranks(b)), 3)
    except statistics.StatisticsError:
        return 0.0
