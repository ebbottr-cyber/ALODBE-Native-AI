"""Tarihli, kaynaklı ve düzenlenebilir hesap parametreleri. Vergi oranı kodda sabit değildir.

Değer değişince yeni satır eklenir, eskisi tarihçe olarak kalır. Kapsam (scope) GTİP, kategori veya
pazaryeri olabilir; en özel kapsam kazanır. Döviz kuru için başlangıç değeri yoktur: TCMB'den alınır
veya elle girilir, yoksa kârlılık hesaplanmaz.
"""
from __future__ import annotations

import datetime as dt
import json
import math
import time
from pathlib import Path

SEED = Path(__file__).with_name("data") / "params_seed.json"
STATUSES = ("varsayim", "kaynakli", "dogrulandi")
RATES = {"vat_sale", "vat_import", "vat_service", "customs_duty", "additional_duty", "kkdf", "commission", "insurance",
         "ad_rate", "return_rate", "return_value_loss", "damage_rate", "finance_monthly", "ecommerce_withholding"}
LABELS = {
    "vat_sale": "Satış KDV oranı", "vat_import": "İthalat KDV oranı", "vat_service": "Hizmet KDV oranı", "customs_duty": "Gümrük vergisi oranı",
    "additional_duty": "İlave gümrük vergisi oranı", "kkdf": "KKDF oranı", "ecommerce_withholding": "E-ticaret stopajı",
    "commission": "Pazaryeri komisyonu", "commission_vat_included": "Komisyon KDV dahil mi", "service_fee": "Platform hizmet bedeli",
    "domestic_cargo": "Türkiye içi kargo", "china_inland": "Çin içi nakliye", "intl_freight": "Uluslararası nakliye", "insurance": "Sigorta oranı",
    "broker_fee": "Gümrük müşavirliği", "storage": "Depolama", "packaging": "Paketleme", "ad_rate": "Reklam oranı", "return_rate": "İade oranı",
    "return_value_loss": "İadede ürün değer kaybı", "damage_rate": "Hasar oranı", "finance_monthly": "Aylık finansman oranı",
    "finance_months": "Finansman süresi", "fixed_per_unit": "Sabit gider payı", "trial_units": "Deneme partisi", "weight_g": "Ağırlık varsayımı",
    "sales_per_review": "Satış / yorum oranı", "fx.USD": "USD kuru", "fx.CNY": "CNY kuru", "fx.EUR": "EUR kuru",
}
_SCN = {"iyimser": "İyimser", "kotumser": "Kötümser", "fx": "kur", "sale_price": "satış fiyatı", "freight": "navlun", "ads": "reklam", "returns": "iade"}
LABELS |= {f"scn.{s}.{k}": f"{_SCN[s]} senaryo: {_SCN[k]} çarpanı" for s in ("iyimser", "kotumser") for k in ("fx", "sale_price", "freight", "ads", "returns")}
EXTRA_KEYS = {"fx.USD", "fx.CNY", "fx.EUR"}


class Params:
    def __init__(self, memory):
        self.memory = memory
        self.seed = json.loads(SEED.read_text(encoding="utf-8"))
        self.keys = {row["key"] for row in self.seed} | EXTRA_KEYS
        known = {r["key"] for r in memory.query("SELECT DISTINCT key FROM commerce_params")}
        for row in self.seed:
            if row["key"] not in known:
                self._insert(created_by="kurulum", **row)

    def _insert(self, key, value, unit, status, source, valid_from, created_by, scope="", url=None, note="", valid_to=None):
        return self.memory.execute(
            "INSERT INTO commerce_params(key, scope, value, unit, status, source, url, note, valid_from, valid_to, "
            "created_by, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            (key, scope, float(value), unit, status, source, url, note, valid_from, valid_to, created_by, time.time()))

    def set(self, key: str, value: float, source: str, scope: str = "", status: str = "dogrulandi", url: str | None = None,
            note: str = "", valid_from: str | None = None, valid_to: str | None = None, created_by: str = "kullanıcı") -> dict:
        if key not in self.keys:
            raise ValueError(f"Bilinmeyen parametre: {key}")
        value = float(value)
        if not math.isfinite(value) or value < 0:
            raise ValueError("Değer sıfır veya pozitif olmalı")
        if key in RATES and value >= (3 if key in ("customs_duty", "additional_duty") else 1):
            raise ValueError("Oran ondalık yazılmalı (ör. yüzde 20 = 0,20)")
        if key.startswith("fx.") and not value:
            raise ValueError("Kur sıfır olamaz")
        if status not in STATUSES:
            raise ValueError("Geçersiz doğrulama durumu")
        if not source.strip():
            raise ValueError("Kaynak zorunlu")
        valid_from = valid_from or dt.date.today().isoformat()
        for day in (valid_from, valid_to):
            if day:
                dt.date.fromisoformat(day)
        unit = next((r["unit"] for r in self.seed if r["key"] == key), "TL")
        self._insert(key, value, unit, status, source.strip()[:300], valid_from, created_by, scope.strip().lower()[:80],
                     url, note[:500], valid_to)
        return self.get(key, [scope])

    def get(self, key: str, scopes=(), at: str | None = None) -> dict | None:
        """En özel kapsamdaki, verilen tarihte geçerli en yeni kayıt. GTİP kapsamında üst fasıl da aranır."""
        at = at or dt.date.today().isoformat()
        order: list[str] = []
        for scope in scopes:
            scope = (scope or "").strip().lower()
            digits = scope.replace(".", "")
            if digits.isdigit() and len(digits) >= 4:
                order += [digits[:n] for n in range(len(digits), 3, -1)]
            elif scope:
                order.append(scope)
        for scope in dict.fromkeys(order + [""]):
            row = self.memory.one(
                "SELECT * FROM commerce_params WHERE key=? AND replace(scope,'.','')=? AND valid_from<=? "
                "AND (valid_to IS NULL OR valid_to>=?) ORDER BY valid_from DESC, id DESC LIMIT 1",
                (key, scope.replace(".", ""), at, at))
            if row:
                return row
        return None

    def value(self, key: str, scopes=(), default=None):
        row = self.get(key, scopes)
        return row["value"] if row else default

    def current(self) -> list[dict]:
        rows = self.memory.query("SELECT DISTINCT key, scope FROM commerce_params ORDER BY key, scope")
        found = []
        for r in rows:
            row = self.get(r["key"], [r["scope"]])
            if row and row["scope"] == r["scope"]:
                found.append(row | {"label": LABELS.get(row["key"], row["key"])})
        return found

    def history(self, key: str) -> list[dict]:
        return self.memory.query("SELECT * FROM commerce_params WHERE key=? ORDER BY id DESC LIMIT 200", (key,))

    def fx(self, currency: str) -> dict | None:
        currency = {"RMB": "CNY", "TL": "TRY"}.get((currency or "").upper(), (currency or "").upper())
        if currency == "TRY":
            return {"value": 1.0, "status": "dogrulandi", "source": "TL", "valid_from": None, "created_at": time.time()}
        return self.get("fx." + currency) if "fx." + currency in EXTRA_KEYS else None
