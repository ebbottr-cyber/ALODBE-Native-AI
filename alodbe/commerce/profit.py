"""Profit Calculator: birim başına kârlılık (üç senaryo). Saf fonksiyonlar; ağ ve model kullanmaz.

Bütün satırlar, müşteride kalan (iade edilmeyen) bir satış başınadır. KDV iki ayrı tabloda izlenir:
- muhasebe: hesaplanan KDV - indirilebilir KDV; net kâr KDV hariç tutarlardan bulunur
- nakit akışı: ithalatta peşin ödenen KDV dahil, satıştan önce cepten çıkan tutar
Gelir/kurumlar vergisi hesaba dahil değildir.
"""
from __future__ import annotations

import math

SCENARIOS = ("iyimser", "normal", "kotumser")
RATE_KEYS = ("vat_sale", "vat_import", "vat_service", "customs_duty", "additional_duty", "kkdf", "ecommerce_withholding",
             "commission", "commission_vat_included", "service_fee", "domestic_cargo", "china_inland", "intl_freight",
             "insurance", "broker_fee", "storage", "packaging", "ad_rate", "return_rate", "return_value_loss", "damage_rate",
             "finance_monthly", "finance_months", "fixed_per_unit")
LABELS = {
    "purchase": "Ürün alış maliyeti", "china_inland": "Çin içi nakliye", "intl_freight": "Uluslararası nakliye",
    "insurance": "Sigorta", "customs_duty": "Gümrük vergisi", "additional_duty": "İlave gümrük vergileri", "kkdf": "KKDF",
    "broker_fee": "Gümrük müşavirliği", "storage": "Depolama", "packaging": "Paketleme",
    "commission": "Pazaryeri komisyonu", "service_fee": "Hizmet bedelleri", "domestic_cargo": "Türkiye içi kargo",
    "ads": "Reklam maliyeti", "returns": "İade maliyeti", "damage": "Hasarlı ürün riski", "finance": "Finansman maliyeti",
    "fixed": "Sabit işletme giderleri",
}


def _once(inp: dict, sale_price: float) -> dict:
    r = inp["rates"]
    qty = max(1, int(inp["qty"]))
    fx, usd = inp["fx"], inp["usd_try"]
    imported = inp.get("origin", "cn") == "cn"
    vs = r["vat_service"]
    lines: dict[str, dict] = {}

    def add(key, net, vat=0.0, upfront=False):
        lines[key] = {"key": key, "label": LABELS[key], "net": net, "vat": vat, "upfront": upfront}
        return net

    goods = inp["unit_cost"] * fx
    if imported:
        # Yurt içi alış dışında Çin tarafı giderleri CIF kıymete girer.
        add("purchase", goods, 0, True)
        weight = inp["weight_kg"]
        inland = add("china_inland", r["china_inland"] * usd * weight, 0, True)
        freight = add("intl_freight", r["intl_freight"] * usd * weight, 0, True)
        insurance = add("insurance", r["insurance"] * (goods + inland + freight), 0, True)
        cif = goods + inland + freight + insurance
        duty = add("customs_duty", cif * r["customs_duty"], 0, True)
        extra = add("additional_duty", cif * r["additional_duty"], 0, True)
        kkdf = add("kkdf", goods * r["kkdf"], 0, True)
        broker = r["broker_fee"] / qty
        add("broker_fee", broker, broker * vs, True)
        import_vat = (cif + duty + extra + kkdf + broker) * r["vat_import"]
        landed = cif + duty + extra + kkdf + broker
    else:
        cif = import_vat = 0.0
        net_goods = goods / (1 + r["vat_sale"])  # yurt içi toptan fiyat KDV dahil girilir
        add("purchase", net_goods, goods - net_goods, True)
        landed = net_goods
    add("storage", r["storage"], r["storage"] * vs, True)
    add("packaging", r["packaging"], r["packaging"] * vs, True)
    landed_total = landed + r["storage"]

    net_sale = sale_price / (1 + r["vat_sale"])
    gross_commission = sale_price * r["commission"]
    commission = gross_commission / (1 + vs) if r["commission_vat_included"] else gross_commission
    add("commission", commission, commission * vs)
    add("service_fee", r["service_fee"], r["service_fee"] * vs)
    add("domestic_cargo", r["domestic_cargo"], r["domestic_cargo"] * vs)
    ads = sale_price * r["ad_rate"] / (1 + vs)
    add("ads", ads, ads * vs)
    # k: kalıcı bir satış başına düşen iade sayısı. Gidiş+dönüş kargo, paket, reklam ve ürün değer kaybı boşa gider.
    ret = min(0.9, r["return_rate"])
    k = ret / (1 - ret)
    returned_services = k * (2 * r["domestic_cargo"] + r["packaging"] + r["service_fee"] + ads)
    add("returns", returned_services + k * r["return_value_loss"] * landed_total, returned_services * vs)
    add("damage", landed_total * r["damage_rate"] / (1 - min(0.9, r["damage_rate"])))
    upfront = sum(x["net"] + x["vat"] for x in lines.values() if x["upfront"]) + import_vat
    add("finance", upfront * ((1 + r["finance_monthly"]) ** r["finance_months"] - 1))
    add("fixed", r["fixed_per_unit"])

    total = sum(x["net"] for x in lines.values())
    output_vat = sale_price - net_sale
    input_vat = import_vat + sum(x["vat"] for x in lines.values())
    profit = net_sale - total
    withholding = net_sale * r["ecommerce_withholding"]
    return {
        "lines": [{**x, "net": round(x["net"], 2), "vat": round(x["vat"], 2)} for x in lines.values()],
        "sale_price": sale_price, "net_sale": net_sale, "total_cost": total, "net_profit": profit,
        "margin": profit / net_sale if net_sale else None, "landed_cost": landed, "cif": cif,
        "roi": profit / upfront if upfront else None,
        "vat_accounting": {"output_vat": output_vat, "import_vat": import_vat, "service_vat": input_vat - import_vat,
                           "deductible_vat": input_vat, "payable_vat": output_vat - input_vat},
        "cash_flow": {"upfront_per_unit": upfront, "import_vat_prepaid": import_vat, "withholding": withholding,
                      "upfront_total": upfront * qty,
                      "after_sale": sale_price - sum(x["net"] + x["vat"] for x in lines.values() if not x["upfront"])
                      - withholding},
    }


def calculate(inp: dict) -> dict:
    """inp: unit_cost, fx, usd_try, qty, sale_price, weight_kg, rates, origin ('cn'|'tr').
    Eksik zorunlu girdi varsa sayı üretilmez; 'missing' listesi döner."""
    need = ["unit_cost", "fx", "sale_price", "qty"] + (["usd_try", "weight_kg"] if inp.get("origin", "cn") == "cn" else [])
    missing = [k for k in need if inp.get(k) is None]
    missing += [k for k in RATE_KEYS if inp.get("rates", {}).get(k) is None]
    if missing:
        return {"complete": False, "missing": missing}
    inp = {"usd_try": 0, "weight_kg": 0, **inp}
    numbers = [inp[k] for k in need] + [inp["rates"][k] for k in RATE_KEYS]
    if any(not math.isfinite(float(n)) or float(n) < 0 for n in numbers) or inp["sale_price"] <= 0 or inp["qty"] < 1:
        raise ValueError("Hesap girdileri pozitif ve sonlu olmalı")
    result = _once(inp, float(inp["sale_price"]))
    # Kâr satış fiyatına göre doğrusaldır; başabaş fiyatı iki noktadan bulunur.
    p0 = _once(inp, 1.0)["net_profit"]
    slope = _once(inp, 2.0)["net_profit"] - p0
    result["break_even_price"] = round(1.0 - p0 / slope, 2) if slope > 0 else None
    return {"complete": True, "missing": []} | _round(result)


def min_quantity(inp: dict) -> int | None:
    """Sevkiyat başı sabit gider yayıldığında kâra geçilen en küçük parti. Hiçbir adette kâr yoksa None."""
    q = max(1, int(inp["qty"]))
    now, limit = calculate(inp), calculate(dict(inp, qty=10 ** 9))
    if not now["complete"] or limit["net_profit"] <= 0:
        return None
    return max(1, math.ceil((limit["net_profit"] - now["net_profit"]) * q / limit["net_profit"]))


def scenarios(inp: dict, multipliers: dict[str, dict]) -> dict:
    out = {}
    for name in SCENARIOS:
        m = {"fx": 1, "sale_price": 1, "freight": 1, "ads": 1, "returns": 1} | multipliers.get(name, {})
        case = dict(inp, rates=dict(inp.get("rates", {})))
        for key in ("fx", "usd_try"):
            # Yurt içi (TL) alışta kur çarpanı uygulanmaz.
            if case.get(key) is not None and not (key == "fx" and case.get("currency") == "TRY"):
                case[key] = case[key] * m["fx"]
        if case.get("sale_price") is not None:
            case["sale_price"] = case["sale_price"] * m["sale_price"]
        for key, mult in (("intl_freight", "freight"), ("china_inland", "freight"), ("ad_rate", "ads"),
                          ("return_rate", "returns")):
            if case["rates"].get(key) is not None:
                case["rates"][key] = min(0.9, case["rates"][key] * m[mult]) if key == "return_rate" else \
                    case["rates"][key] * m[mult]
        out[name] = calculate(case)
    return out


def _round(value):
    if isinstance(value, float):
        return round(value, 4)
    if isinstance(value, dict):
        return {k: _round(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_round(v) for v in value]
    return value
