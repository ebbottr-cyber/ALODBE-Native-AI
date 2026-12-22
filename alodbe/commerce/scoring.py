"""Fırsat puanı (100) ve bağımsız veri güvenilirlik puanı.

Ölçülemeyen bileşen 0 puan alır ve 'ölçülemedi' olarak listelenir; ortalama ile doldurulmaz."""
from __future__ import annotations

import math
import time

WEIGHTS = {"karlilik": 25, "talep": 20, "rekabet": 15, "trend": 10, "tedarikci": 10, "lojistik": 10, "risk": 10}
LABELS = {"karlilik": "Kârlılık", "talep": "Talep potansiyeli", "rekabet": "Rekabet avantajı", "trend": "Trend gücü",
          "tedarikci": "Tedarikçi güvenilirliği", "lojistik": "Lojistik avantajı", "risk": "Düşük ticari risk"}
BANDS = ((85, "Çok yüksek potansiyel"), (70, "Yüksek potansiyel"), (55, "Araştırılabilir"), (40, "Riskli"), (0, "Elenecek"))
RELIABILITY = {"purchase": 20, "sale": 20, "duty": 15, "fx": 10, "weight": 10, "commission": 10, "supplier": 10, "demand": 5}
QUALITY = {"gercek": 1.0, "dogrulandi": 1.0, "kaynakli": 0.9, "tahmin": 0.4, "varsayim": 0.15}
MIN_RELIABILITY = 60


def clamp(x: float) -> float:
    return max(0.0, min(1.0, x))


def profit_score(normal: float | None, worst: float | None) -> float | None:
    if normal is None:
        return None
    main = clamp((normal - 0.05) / 0.35)
    return 0.7 * main + 0.3 * clamp(((worst if worst is not None else -1) + 0.05) / 0.25)


def demand_score(reviews: int | None, monthly: float | None, sold: int | None) -> float | None:
    parts = []
    if reviews is not None:
        parts.append(clamp(math.log10(1 + reviews) / math.log10(20001)))
    if monthly is not None:
        parts.append(clamp(math.log10(1 + monthly) / 3.3))
    if sold is not None:
        parts.append(clamp(math.log10(1 + sold) / 4.5))
    return sum(parts) / len(parts) if parts else None


def competition_score(sellers: int | None, listings: int, median_reviews: float | None) -> float | None:
    if listings < 3 or sellers is None:
        return None
    room = 1 - clamp(math.log10(1 + sellers) / 2)
    if median_reviews is None:
        return room
    return 0.6 * room + 0.4 * (1 - clamp(math.log10(1 + median_reviews) / 4))


def logistics_score(weight_g: float | None, volume_cm3: float | None) -> float | None:
    if weight_g is None:
        return None
    kg = max(weight_g / 1000, (volume_cm3 or 0) / 6000)
    return clamp(1 - math.log10(max(kg, 0.1) / 0.1) / 1.7)


def supplier_score(s: dict | None) -> float | None:
    if not s:
        return None
    parts = [(0.25, s.get("verified")), (0.25, None if s.get("years") is None else clamp(s["years"] / 5)),
             (0.25, None if s.get("rating") is None else clamp((s["rating"] - 3) / 1.9)),
             (0.10, None if s.get("response_rate") is None else clamp(s["response_rate"])),
             (0.15, s.get("trade_assurance"))]
    known = [(w, float(v)) for w, v in parts if v is not None]
    if len(known) < 2:
        return None
    weight = sum(w for w, _ in known)
    return clamp(sum(w * v for w, v in known) / weight * (0.5 + 0.5 * weight))


def trend_score(series: list[float], hits: int) -> float | None:
    if len(series) >= 4:
        third = max(1, len(series) // 3)
        first, last = sum(series[:third]) / third, sum(series[-third:]) / third
        return clamp((last / first - 0.5) / 1.5) if first > 0 else (1.0 if last > 0 else None)
    return 0.7 if hits else None


def total(components: dict[str, float | None], weights: dict[str, float] | None = None, adjust: float = 0) -> dict:
    weights = weights or WEIGHTS
    rows = [{"key": k, "label": LABELS[k], "weight": weights[k], "value": components.get(k),
             "points": round(weights[k] * (components.get(k) or 0), 1)} for k in WEIGHTS]
    score = max(0.0, min(100.0, sum(r["points"] for r in rows) + adjust))
    return {"score": round(score, 1), "band": band(score), "components": rows, "adjust": adjust,
            "unmeasured": [r["label"] for r in rows if r["value"] is None]}


def band(score: float) -> str:
    return next(name for low, name in BANDS if score >= low)


def freshness(at: float | None) -> float:
    if not at:
        return 1.0
    days = (time.time() - at) / 86400
    return 1.0 if days <= 7 else 0.8 if days <= 30 else 0.5


def reliability(evidence: dict[str, tuple[str | None, float | None, float]]) -> dict:
    """evidence: anahtar -> (tür, zaman, örneklem çarpanı)."""
    rows = []
    for key, weight in RELIABILITY.items():
        kind, at, sample = evidence.get(key, (None, None, 0))
        rows.append({"key": key, "weight": weight, "kind": kind or "eksik",
                     "points": round(weight * QUALITY.get(kind, 0) * freshness(at) * sample, 1)})
    return {"score": round(sum(r["points"] for r in rows), 1), "parts": rows}


def decide(score: float | None, reliability_score: float, risk_level: str, unverified: list[str], margin: float | None) -> dict:
    """Nihai değerlendirme. Hiçbir sonuç sipariş vermez; en iyi durum 'insan onayına hazır'dır."""
    if risk_level == "kritik":
        return {"code": "engelli", "text": "Engellendi: kritik marka, güvenlik veya mevzuat riski", "auto_ok": False}
    if margin is None:
        return {"code": "veri_eksik", "text": "Kârlılık hesaplanamadı: eksik veri", "auto_ok": False}
    if margin <= 0:
        return {"code": "elenecek", "text": "Elenecek: normal senaryoda zarar ediyor", "auto_ok": False}
    if score < 40:
        return {"code": "elenecek", "text": "Elenecek", "auto_ok": False}
    if risk_level == "yuksek":
        return {"code": "uzman_onayi", "text": "Mevzuat/marka uzmanı onayı gerekir", "auto_ok": False}
    if unverified or reliability_score < MIN_RELIABILITY:
        why = ", ".join(unverified) if unverified else f"veri güvenilirliği {reliability_score:.0f}/100"
        return {"code": "dogrulama_gerekli", "text": f"Doğrulama gerekli: {why}", "auto_ok": False}
    if score >= 70:
        return {"code": "onaya_hazir", "text": "İnsan onayına hazır", "auto_ok": True}
    return {"code": "arastirilabilir" if score >= 55 else "riskli",
            "text": "Araştırılabilir" if score >= 55 else "Riskli", "auto_ok": False}
