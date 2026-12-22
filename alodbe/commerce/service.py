"""Commerce çekirdeği: teklif kaydı, ürün-pazar eşleştirme, analiz ve sorgular (tek SQLite veritabanı)."""
from __future__ import annotations

import datetime as dt
import json
import re
import statistics
import time
from pathlib import Path

from ..academy.training import tr_fold
from . import images, parsers, profit, risk, scoring
from .params import Params
from .sources import SOURCES, SourceBook

CATEGORIES = json.loads((Path(__file__).with_name("data") / "categories.json").read_text(encoding="utf-8"))["categories"]
BY_ID = {c["id"]: c for c in CATEGORIES}
SEEDS = {s["tr"]: s | {"category": c["id"]} for c in CATEGORIES for s in c["seeds"]}
WORD = re.compile(r"[a-z0-9]+")
STOP = {"ve", "ile", "icin", "the", "for", "and", "of", "with", "set", "seti", "adet", "pcs", "new", "yeni", "2024", "2025", "2026"}
FIELD_LABELS = {
    "title": "Ürün adı", "image": "Ürün görseli", "category": "Kategori", "source_url": "Kaynak bağlantısı",
    "alibaba_price": "Alibaba fiyatı", "price_1688": "1688 fiyatı", "purchase_price": "Alış fiyatı (kullanılan)",
    "moq": "Minimum sipariş miktarı", "supplier": "Tedarikçi adı",
    "supplier_history": "Tedarikçi geçmişi", "weight_g": "Ürün ağırlığı (g)", "dims_cm": "Paket boyutları (cm)",
    "tr_price": "Türkiye satış fiyatı", "tr_wholesale": "Türkiye toptan fiyatı", "competitors": "Rakip satıcı sayısı",
    "reviews": "Yorum sayısı", "rating": "Değerlendirme puanı", "price_history": "Fiyat geçmişi", "demand": "Talep göstergeleri",
    "site_sold": "Site beyanı satış adedi", "real_sales": "Gerçek satış (kendi kaydınız)", "est_sales": "Tahmini aylık satış (pazar)",
    "est_return": "Tahmini iade oranı", "import_cost": "İthalat maliyeti (birim)", "net_profit": "Tahmini net kazanç (birim)",
    "margin": "Kâr marjı", "break_even": "Başabaş satış fiyatı", "capital": "Gerekli başlangıç sermayesi",
    "regulation": "Mevzuat riski", "reliability": "Veri güvenilirlik puanı", "updated": "Son güncelleme",
}
EDITABLE = {"weight_g": float, "dims_cm": str, "gtip": str, "moq": int, "sale_price": float, "purchase_price": float,
            "tr_wholesale": float, "marketplace": str, "risk_cleared": str}


def tokens(text: str) -> set[str]:
    return {w for w in WORD.findall(tr_fold(text)) if len(w) > 1 and w not in STOP}


def coverage(needle: str, text: str) -> float:
    """Aranan kelimelerin metinde (5 harf gövdeyle) geçme oranı."""
    want, have = tokens(needle), {w[:5] for w in tokens(text)}
    return sum(1 for w in want if w[:5] in have) / len(want) if want else 0.0


def jaccard(a: str, b: str) -> float:
    ta, tb = tokens(a), tokens(b)
    return len(ta & tb) / len(ta | tb) if ta and tb else 0.0


def fold_category(text: str) -> str | None:
    folded = tr_fold(text)
    if folded.strip() in BY_ID:
        return folded.strip()
    best = [(len(w), c["id"]) for c in CATEGORIES for w in [c["name"], *c["words"]]
            if re.search(r"(?<!\w)" + re.escape(tr_fold(w)), folded)]
    return max(best)[1] if best else None


class Store:
    def __init__(self, memory, data_dir: Path):
        self.memory = memory
        self.image_dir = data_dir / "commerce" / "images"
        self.book = SourceBook(memory)
        self.params = Params(memory)
        self._trends: tuple = (None, [])

    # -- ayar ve günlük ----------------------------------------------------------------
    def setting(self, key: str, default=None):
        row = self.memory.one("SELECT value FROM commerce_settings WHERE key=?", (key,))
        return json.loads(row["value"]) if row else default

    def set_setting(self, key: str, value):
        self.memory.execute("INSERT INTO commerce_settings VALUES (?,?,?) ON CONFLICT(key) DO UPDATE SET "
                            "value=excluded.value, updated_at=excluded.updated_at", (key, json.dumps(value), time.time()))

    def log(self, engine: str, detail: str, level: str = "bilgi"):
        self.memory.execute("INSERT INTO commerce_log(engine, level, detail, created_at) VALUES (?,?,?,?)",
                            (engine, level, str(detail)[:500], time.time()))

    # -- teklif kaydı --------------------------------------------------------------------
    def add_offer(self, side: str, source: str, row: dict, keyword: str = "", category: str = "",
                  product_id: int | None = None, supplier: dict | None = None) -> dict:
        if source not in SOURCES:
            raise KeyError("Bilinmeyen kaynak")
        now = time.time()
        title, flags = parsers.safe_title(row.get("title"))
        flags = sorted(set(flags) | set(row.get("flags") or []))
        price = row.get("price")
        if not title or not price or price <= 0:
            raise ValueError("Teklif için başlık ve pozitif fiyat gerekli")
        currency = row.get("currency")
        if currency is None:
            flags.append("para_birimi_belirsiz")
        url = str(row.get("url") or "").strip()[:1000]
        if not url:
            url = f"elle:{source}:{side}:{tr_fold(title)[:120]}:{tr_fold(row.get('seller') or '')[:60]}"
        category = category or fold_category(f"{keyword} {title}") or "diger"
        supplier_id = None
        if side == "cn" and row.get("seller"):
            supplier_id = self.add_supplier(source, row["seller"], supplier or {}, row.get("rating"))
        old = self.memory.one("SELECT * FROM commerce_offers WHERE source=? AND url=?", (source, url))
        values = {"side": side, "title": title, "price": price, "price_max": row.get("price_max"), "currency": currency,
                  "moq": row.get("moq"), "supplier_id": supplier_id, "seller": row.get("seller"),
                  "seller_count": row.get("seller_count"), "rating": row.get("rating"), "review_count": row.get("review_count"),
                  "sold_count": row.get("sold_count"), "weight_g": row.get("weight_g"), "dims_cm": row.get("dims_cm"),
                  "image_url": row.get("image_url"), "brand": row.get("brand"), "method": row.get("method") or "elle",
                  "flags": json.dumps(flags), "last_seen": now}
        if old:
            # Yeni taramada gelmeyen alan eski değeri silmez.
            values = {k: v for k, v in values.items() if v is not None}
            if product_id and not old["product_id"]:
                values["product_id"] = product_id
            offer_id = old["id"]
            self._update("commerce_offers", offer_id, values)
        else:
            values |= {"source": source, "url": url, "keyword": keyword, "category": category, "first_seen": now,
                       "product_id": product_id}
            offer_id = self._insert("commerce_offers", values)
        last = self.memory.one("SELECT * FROM commerce_prices WHERE offer_id=? ORDER BY id DESC LIMIT 1", (offer_id,))
        if currency and (not last or last["price"] != price or now - last["observed_at"] > 20 * 3600):
            self.memory.execute("INSERT INTO commerce_prices(offer_id, price, currency, review_count, observed_at) "
                                "VALUES (?,?,?,?,?)", (offer_id, price, currency, row.get("review_count"), now))
        offer = self.offer(offer_id)
        if side == "cn" and not offer["product_id"]:
            offer["product_id"] = self._product_for(offer)
            self._update("commerce_offers", offer_id, {"product_id": offer["product_id"]})
        return offer | {"new": not old}

    def _insert(self, table: str, values: dict) -> int:
        return self.memory.execute(f"INSERT INTO {table}({', '.join(values)}) VALUES ({', '.join('?' * len(values))})",
                                   tuple(values.values()))

    def _update(self, table: str, row_id: int, values: dict):
        self.memory.execute(f"UPDATE {table} SET {', '.join(k + '=?' for k in values)} WHERE id=?",
                            (*values.values(), row_id))

    def _product_for(self, offer: dict) -> int:
        """Aynı aramadaki neredeyse aynı başlık veya görsel tek üründe toplanır; aksi halde yeni ürün."""
        for other in self.memory.query("SELECT * FROM commerce_offers WHERE side='cn' AND keyword=? AND category=? "
                                       "AND product_id IS NOT NULL AND id!=? ORDER BY id DESC LIMIT 300",
                                       (offer["keyword"], offer["category"], offer["id"])):
            if jaccard(offer["title"], other["title"]) >= 0.85 or (
                    offer["image_hash"] and images.similarity(offer["image_hash"], other["image_hash"] or "") >= 0.93):
                return other["product_id"]
        return self.create_product(offer["title"], offer["category"], offer["keyword"], offer["source"])

    def create_product(self, title: str, category: str = "", keyword: str = "", origin: str = "elle") -> int:
        now = time.time()
        title, _ = parsers.safe_title(title)
        if not title:
            raise ValueError("Ürün adı gerekli")
        return self._insert("commerce_products", {
            "title": title, "category": category or fold_category(f"{keyword} {title}") or "diger", "keyword": keyword,
            "origin": origin, "created_at": now, "updated_at": now})

    def add_supplier(self, source: str, name: str, info: dict, rating=None) -> int:
        name, now = parsers.clean(name, 120), time.time()
        fields = {k: info.get(k) for k in ("url", "country", "years", "verified", "rating", "response_rate",
                                           "trade_assurance", "transactions") if info.get(k) is not None}
        if fields.get("rating") is not None and not 0 <= fields["rating"] <= 5:
            raise ValueError("Tedarikçi puanı 0-5 arasında olmalı")
        if fields.get("response_rate") is not None and not 0 <= fields["response_rate"] <= 1:
            raise ValueError("Yanıt oranı 0-1 arasında olmalı")
        row = self.memory.one("SELECT * FROM commerce_suppliers WHERE source=? AND name=?", (source, name))
        if row:
            changed = any(row[k] != v for k, v in fields.items())
            self._update("commerce_suppliers", row["id"], fields | {"last_seen": now})
            supplier_id = row["id"]
        else:
            changed = True
            supplier_id = self._insert("commerce_suppliers", {"source": source, "name": name, "first_seen": now,
                                                              "last_seen": now} | fields)
        score = scoring.supplier_score(self.memory.one("SELECT * FROM commerce_suppliers WHERE id=?", (supplier_id,)))
        self._update("commerce_suppliers", supplier_id, {"score": score})
        if changed:
            self.memory.execute("INSERT INTO commerce_supplier_history(supplier_id, snapshot, observed_at) VALUES (?,?,?)",
                                (supplier_id, json.dumps(fields, ensure_ascii=False), now))
        return supplier_id

    def add_trends(self, source: str, rows: list[dict], geo: str = "TR", observed_at: float | None = None) -> int:
        n = 0
        for row in rows:
            term, flags = parsers.safe_title(row.get("term"))
            if term and not flags:
                self.memory.execute("INSERT INTO commerce_trends(source, term, value, unit, geo, url, observed_at) "
                                    "VALUES (?,?,?,?,?,?,?)", (source, term[:100], row.get("value"), row.get("unit"), geo,
                                                              SOURCES[source].home, observed_at or time.time()))
                n += 1
        return n

    def import_rows(self, rows: list[dict], side: str, source: str = "dosya", keyword: str = "", category: str = "",
                    product_id: int | None = None) -> dict:
        """CSV/Excel satırları. Trend dosyasında 'terim' sütunu yeterlidir."""
        added, errors, products, terms = 0, [], set(), 0
        for i, row in enumerate(rows, 2):
            try:
                if "term" in row:
                    terms += self.add_trends(source, [{"term": row["term"], "value": parsers.number(row.get("value"))}])
                    continue
                low, high, cur = parsers.price_range(row.get("price"))
                row_side = {"cin": "cn", "cn": "cn", "tr": "tr", "turkiye": "tr", "toptan": "tr_toptan",
                            "tr_toptan": "tr_toptan"}.get(tr_fold(str(row.get("side") or side)).strip(), side)
                data = {"title": row.get("title"), "url": self._safe_link(row.get("url")), "price": low, "price_max": high,
                        "currency": parsers.currency(row.get("currency"), cur), "seller": parsers.clean(row.get("seller"), 120) or None,
                        "moq": parsers.integer(row.get("moq")), "rating": parsers.number(row.get("rating")),
                        "review_count": parsers.integer(row.get("review_count")), "sold_count": parsers.integer(row.get("sold_count")),
                        "seller_count": parsers.integer(row.get("seller_count")),
                        "weight_g": parsers.number(row.get("weight_g")) or parsers.weight_grams(row.get("weight")),
                        "dims_cm": parsers.dimensions(row.get("dims")), "image_url": self._safe_link(row.get("image")),
                        "brand": parsers.clean(row.get("brand"), 80) or None, "method": "dosya"}
                offer = self.add_offer(row_side, source, data, parsers.clean(row.get("keyword"), 80) or keyword,
                                       fold_category(str(row.get("category") or "")) or category, product_id,
                                       {"years": parsers.number(row.get("years"))})
                added += 1
                if offer["product_id"]:
                    products.add(offer["product_id"])
            except (ValueError, KeyError) as exc:
                errors.append(f"satır {i}: {exc}")
        return {"offers": added, "terms": terms, "products": sorted(products), "errors": errors[:50], "error_count": len(errors)}

    @staticmethod
    def _safe_link(url) -> str | None:
        url = str(url or "").strip()
        return url[:1000] if re.match(r"https?://", url, re.I) else None

    # -- okuma --------------------------------------------------------------------------
    def offer(self, offer_id: int) -> dict:
        row = self.memory.one("SELECT * FROM commerce_offers WHERE id=?", (offer_id,))
        if not row:
            raise KeyError("Teklif bulunamadı")
        return row

    def product(self, product_id: int) -> dict:
        row = self.memory.one("SELECT * FROM commerce_products WHERE id=?", (product_id,))
        if not row:
            raise KeyError("Ürün bulunamadı")
        row["analysis"] = json.loads(row["analysis"]) if row["analysis"] else None
        return row

    def fields(self, product_id: int) -> dict[str, dict]:
        return {r["key"]: r | {"value": json.loads(r["value"])} for r in self.memory.query(
            "SELECT * FROM commerce_fields WHERE product_id=?", (product_id,))}

    def set_field(self, product_id: int, key: str, value, source: str, kind: str = "gercek", url: str | None = None):
        if key not in EDITABLE:
            raise ValueError(f"Düzenlenemeyen alan: {key}")
        if not (source or "").strip():
            raise ValueError("Kaynak zorunlu")
        self.product(product_id)
        value = EDITABLE[key](value)
        if isinstance(value, (int, float)) and not 0 < value < 1e9:
            raise ValueError("Değer pozitif olmalı")
        if key == "gtip":
            value = re.sub(r"\D", "", value)
            if not 4 <= len(value) <= 12:
                raise ValueError("GTİP 4-12 hane olmalı")
        if key == "dims_cm":
            value = parsers.dimensions(value if re.search("[cm]m", value, re.I) else value + " cm")
            if not value:
                raise ValueError("Boyut 10x20x5 biçiminde olmalı (cm)")
        self.memory.execute(
            "INSERT INTO commerce_fields VALUES (?,?,?,?,?,?,?) ON CONFLICT(product_id, key) DO UPDATE SET value=excluded.value, "
            "kind=excluded.kind, source=excluded.source, url=excluded.url, observed_at=excluded.observed_at",
            (product_id, key, json.dumps(value), kind, source.strip()[:300], url, time.time()))

    def market(self, product: dict) -> dict:
        """Türkiye karşılaştırılabilir ilanları: doğrudan bağlı olanlar, yoksa aynı aramanın ilgili sonuçları."""
        rows = self.memory.query("SELECT * FROM commerce_offers WHERE side='tr' AND product_id=? AND currency='TRY'", (product["id"],))
        basis = "ürüne bağlı ilanlar"
        if not rows and product["keyword"]:
            basis = f"'{product['keyword']}' aramasının karşılaştırılabilir ilanları"
            rows = [r for r in self.memory.query(
                "SELECT * FROM commerce_offers WHERE side='tr' AND keyword=? AND currency='TRY' AND last_seen>? "
                "ORDER BY last_seen DESC LIMIT 300", (product["keyword"], time.time() - 60 * 86400))
                if coverage(product["keyword"], r["title"]) >= 0.5 and "supheli_metin" not in r["flags"]]
        prices = sorted(r["price"] for r in rows)
        if len(prices) >= 5:
            mid = statistics.median(prices)
            rows = [r for r in rows if mid * 0.35 <= r["price"] <= mid * 2.8]
            prices = sorted(r["price"] for r in rows)
        reviews = [r["review_count"] for r in rows if r["review_count"] is not None]
        sold = [r["sold_count"] for r in rows if r["sold_count"] is not None]
        ratings = [r["rating"] for r in rows if r["rating"] is not None]
        sellers = {(r["source"], tr_fold(r["seller"])) for r in rows if r["seller"]}
        multi = max([r["seller_count"] or 0 for r in rows], default=0)
        return {"rows": rows, "n": len(rows), "basis": basis, "median": statistics.median(prices) if prices else None,
                "low": prices[0] if prices else None, "high": prices[-1] if prices else None,
                "sellers": max(len(sellers), multi) or (len(rows) if rows else None),
                "reviews": sum(reviews) if reviews else None, "median_reviews": statistics.median(reviews) if reviews else None,
                "sold": sum(sold) if sold else None, "rating": round(statistics.mean(ratings), 2) if ratings else None,
                "at": max((r["last_seen"] for r in rows), default=None), "monthly": self._monthly_estimate(rows)}

    def _monthly_estimate(self, rows: list[dict]) -> float | None:
        """Yorum artış hızından tahmini aylık pazar satışı (en az 3 günlük gözlem gerekir)."""
        total, seen = 0.0, False
        for r in rows[:80]:
            h = self.memory.query("SELECT review_count AS n, observed_at AS t FROM commerce_prices WHERE offer_id=? "
                                  "AND review_count IS NOT NULL ORDER BY observed_at", (r["id"],))
            if len(h) >= 2 and h[-1]["t"] - h[0]["t"] >= 3 * 86400:
                seen = True
                total += max(0, h[-1]["n"] - h[0]["n"]) / ((h[-1]["t"] - h[0]["t"]) / 86400) * 30
        return total * self.params.value("sales_per_review", default=0) if seen else None

    def trend(self, product: dict) -> tuple[list[float], int, list[dict]]:
        want = {w[:5] for w in tokens(product["keyword"] or product["title"])}
        newest = self.memory.one("SELECT max(id) AS n FROM commerce_trends")["n"]
        if self._trends[0] != (newest, int(time.time() // 3600)):
            self._trends = ((newest, int(time.time() // 3600)), [(r, {w[:5] for w in tokens(r["term"])}) for r in self.memory.query(
                "SELECT * FROM commerce_trends WHERE observed_at>? ORDER BY observed_at DESC, id DESC LIMIT 5000",
                (time.time() - 120 * 86400,))][::-1])
        rows = [r for r, have in self._trends[1] if want and (len(want & have) / len(want) >= 0.6 or len(have) >= 2 and have <= want)]
        series = [r["value"] for r in rows if r["value"] is not None and r["source"] != "google_trends"]
        return series, len(rows), rows

    def price_history(self, product_id: int) -> list[dict]:
        p = self.product(product_id)
        ids = [r["id"] for r in self.market(p)["rows"]] + [r["id"] for r in self.memory.query(
            "SELECT id FROM commerce_offers WHERE product_id=?", (product_id,))]
        if not ids:
            return []
        marks = ",".join("?" * len(set(ids)))
        return self.memory.query(
            f"SELECT h.price, h.currency, h.observed_at, o.side, o.source, o.title, o.id AS offer_id FROM commerce_prices h "
            f"JOIN commerce_offers o ON o.id=h.offer_id WHERE o.id IN ({marks}) ORDER BY h.observed_at LIMIT 2000", tuple(set(ids)))

    # -- hesap girdileri -------------------------------------------------------------------
    def rates(self, scopes: list[str]) -> tuple[dict, dict]:
        rows = {k: self.params.get(k, scopes) for k in profit.RATE_KEYS}
        return {k: r["value"] if r else None for k, r in rows.items()}, rows

    def multipliers(self) -> dict:
        return {name: {k: v for k in ("fx", "sale_price", "freight", "ads", "returns")
                       if (v := self.params.value(f"scn.{name}.{k}")) is not None} for name in ("iyimser", "kotumser")}

    # -- analiz ------------------------------------------------------------------------------
    def analyze(self, product_id: int, rules: list[dict] | None = None, save: bool = True) -> dict:
        p = self.product(product_id)
        rules = self.active_rules() if rules is None else rules
        manual = self.fields(product_id)
        cn = self.memory.query("SELECT * FROM commerce_offers WHERE product_id=? AND side='cn' ORDER BY id", (product_id,))
        market = self.market(p)
        wholesale = [r for r in self.memory.query(
            "SELECT * FROM commerce_offers WHERE side='tr_toptan' AND currency='TRY' AND (product_id=? OR (keyword!='' AND keyword=?))",
            (product_id, p["keyword"]))]
        now, today = time.time(), dt.date.today().isoformat()
        out: dict[str, dict] = {}

        def put(key, value, kind=None, source="", url=None, at=None):
            empty = value is None or value == "" or value == []
            out[key] = {"key": key, "label": FIELD_LABELS[key], "value": None if empty else value,
                        "kind": "eksik" if empty else kind, "source": "" if empty else source, "url": None if empty else url,
                        "at": None if empty else at}

        def by_source(name):
            found = [o for o in cn if o["source"] == name]
            o = min(found, key=lambda x: x["price"]) if found else None
            return o and (f"{o['price']:g}" + (f"-{o['price_max']:g}" if o["price_max"] else "") + f" {o['currency'] or '?'}"), o

        # Alış teklifi: kullanıcı fiyatı > kuru bilinen en ucuz teklif. Aralıkta ihtiyatla üst fiyat alınır.
        priced = []
        for o in cn:
            fx = self.params.fx(o["currency"]) if o["currency"] else None
            if fx:
                priced.append(((o["price_max"] or o["price"]) * fx["value"], o, fx))
        best = min(priced, key=lambda x: x[0]) if priced else None
        offer, fx = (best[1], best[2]) if best else (cn[0] if cn else None, None)
        unit_cost = (offer["price_max"] or offer["price"]) if best else None
        cost_kind, currency = "gercek", offer["currency"] if offer else None
        cost_at, cost_source = (offer["last_seen"], SOURCES[offer["source"]].name) if offer else (None, "")
        if "purchase_price" in manual:  # USD olarak girilir
            unit_cost, currency, fx = manual["purchase_price"]["value"], "USD", self.params.fx("USD")
            cost_at, cost_source, cost_kind = manual["purchase_price"]["observed_at"], manual["purchase_price"]["source"], manual["purchase_price"]["kind"]
        flags = sorted({f for o in cn for f in json.loads(o["flags"])})
        put("title", p["title"], "gercek", p["origin"])
        image = next((o for o in cn if o["image_hash"]), None)
        put("image", image["id"] if image else None, "gercek", image and SOURCES[image["source"]].name, image and image["url"])
        put("category", BY_ID.get(p["category"], {}).get("name", "Diğer"), "tahmin", "kelimeye göre sınıflandırma")
        link = offer and offer["url"] if offer and offer["url"].startswith("http") else None
        put("source_url", link, "gercek", offer and SOURCES[offer["source"]].name, link)
        for key, name in (("alibaba_price", "alibaba"), ("price_1688", "1688")):
            text, o = by_source(name)
            put(key, text, "gercek", SOURCES[name].name, o and o["url"], o and o["last_seen"])
        put("purchase_price", unit_cost and f"{unit_cost:g} {currency}", cost_kind, cost_source, link, cost_at)

        moq = manual["moq"]["value"] if "moq" in manual else offer["moq"] if offer else None
        put("moq", moq, "gercek", manual["moq"]["source"] if "moq" in manual else cost_source)
        supplier = self.memory.one("SELECT * FROM commerce_suppliers WHERE id=?", (offer["supplier_id"],)) if offer and offer["supplier_id"] else None
        put("supplier", supplier and supplier["name"], "gercek", cost_source, supplier and supplier["url"])
        past = [f"{supplier['years']:g} yıl" if supplier and supplier["years"] else None,
                "doğrulanmış" if supplier and supplier["verified"] else None,
                f"puan {supplier['rating']:g}" if supplier and supplier["rating"] else None]
        put("supplier_history", ", ".join(x for x in past if x), "gercek", "tedarikçi profili")

        weights = [(manual["weight_g"]["value"], manual["weight_g"]["kind"], manual["weight_g"]["source"], manual["weight_g"]["observed_at"])] \
            if "weight_g" in manual else [(o["weight_g"], "gercek", SOURCES[o["source"]].name, o["last_seen"]) for o in cn if o["weight_g"]]
        measured = weights[0] if weights else None
        guess = self.params.get("weight_g", [p["category"]])
        weight_g = measured[0] if measured else guess["value"] if guess else None
        put("weight_g", weight_g, measured[1] if measured else "varsayim", measured[2] if measured else "kategori varsayımı",
            at=measured[3] if measured else None)
        dims = manual["dims_cm"]["value"] if "dims_cm" in manual else next((o["dims_cm"] for o in cn if o["dims_cm"]), None)
        put("dims_cm", dims, "gercek", "ilan veya kullanıcı")
        volume = None
        if dims:
            a, b, c = (float(x) for x in dims.split("x"))
            volume = a * b * c

        sale = market["median"]
        sale_kind, sale_source, sale_at = "gercek", f"{market['n']} ilanın medyanı ({market['basis']})", market["at"]
        if "sale_price" in manual:
            f = manual["sale_price"]
            sale, sale_kind, sale_source, sale_at = f["value"], f["kind"], f["source"], f["observed_at"]
        put("tr_price", sale, sale_kind, sale_source, at=sale_at)
        whole = manual["tr_wholesale"]["value"] if "tr_wholesale" in manual else \
            statistics.median([w["price"] for w in wholesale]) if wholesale else None
        put("tr_wholesale", whole, "gercek", manual["tr_wholesale"]["source"] if "tr_wholesale" in manual else f"{len(wholesale)} toptan teklif")
        put("competitors", market["sellers"], "gercek", "taranan ilanlardaki satıcılar (örneklem)", at=market["at"])
        put("reviews", market["reviews"], "gercek", "taranan TR ilanları toplamı", at=market["at"])
        put("rating", market["rating"], "gercek", "TR ilan ortalaması", at=market["at"])
        history = self.memory.one("SELECT count(*) AS n FROM commerce_prices h JOIN commerce_offers o ON o.id=h.offer_id "
                                  "WHERE o.product_id=? OR (o.side='tr' AND o.keyword!='' AND o.keyword=?)", (product_id, p["keyword"]))["n"]
        put("price_history", f"{history} kayıt" if history else None, "gercek", "yerel fiyat geçmişi")
        series, hits, trend_rows = self.trend(p)
        signals = [f"{market['reviews']} yorum" if market["reviews"] is not None else None,
                   f"{hits} trend kaydı" if hits else None]
        put("demand", ", ".join(x for x in signals if x), "gercek", "yorum ve trend göstergeleri")
        put("site_sold", market["sold"], "gercek", "site beyanı; doğrulanmış satış değildir")
        sales = self.memory.one("SELECT sum(units) AS u, sum(returned_units) AS r FROM commerce_sales WHERE product_id=?", (product_id,))
        put("real_sales", sales["u"], "gercek", "sizin girdiğiniz satış kaydı")
        put("est_sales", market["monthly"] and round(market["monthly"]), "tahmin", "yorum artış hızı × satış/yorum varsayımı")

        # Vergi ve maliyet parametreleri: GTİP > kategori > pazaryeri > genel.
        gtip = manual["gtip"]["value"] if "gtip" in manual else ""
        rates, rate_rows = self.rates([gtip, p["category"], manual["marketplace"]["value"] if "marketplace" in manual else ""])
        for rule in rules:
            if rule["type"] == "param_scale" and rule.get("category") in ("", None, p["category"]) and rates.get(rule["param"]) is not None:
                rates[rule["param"]] *= rule["factor"]
        if sales["u"] and sales["u"] >= 20:
            rates["return_rate"] = min(0.9, (sales["r"] or 0) / sales["u"])
        usd = self.params.fx("USD")
        trial = int(self.params.value("trial_units", default=50))
        qty = max(moq or 0, trial)
        chargeable = max((weight_g or 0) / 1000, (volume or 0) / 6000) or None
        inp = {"unit_cost": unit_cost, "currency": currency, "fx": fx and fx["value"], "usd_try": usd and usd["value"], "qty": qty,
               "sale_price": sale, "weight_kg": chargeable, "rates": rates, "origin": "cn"}
        cases = profit.scenarios(inp, self.multipliers())
        normal, worst = cases["normal"], cases["kotumser"]
        ok = normal["complete"]
        min_qty = profit.min_quantity(inp) if ok else None
        local = None
        if whole and sale:
            local = profit.scenarios(inp | {"unit_cost": whole, "currency": "TRY", "fx": 1.0, "qty": trial, "origin": "tr"},
                                     self.multipliers())
        real_return = bool(sales["u"] and sales["u"] >= 20)
        put("est_return", rates["return_rate"], "gercek" if real_return else "varsayim",
            "kendi satışlarınız" if real_return else rate_rows["return_rate"]["source"])
        capital = normal["cash_flow"]["upfront_total"] if ok else None
        for key, value in (("import_cost", normal.get("landed_cost")), ("net_profit", normal.get("net_profit")),
                           ("margin", normal.get("margin")), ("break_even", normal.get("break_even_price")), ("capital", capital)):
            put(key, value, "tahmin", f"normal senaryo, {qty} adet", at=now)

        assessment = risk.assess([p["title"], p["keyword"], *[o["title"] for o in cn]], p["category"], flags, [o["brand"] for o in cn])
        cleared = "risk_cleared" in manual and assessment["level"] != "kritik"
        level = "dusuk" if cleared else assessment["level"]
        put("regulation", assessment["level"] + (" (belge kontrolü yapıldı)" if cleared else ""), "tahmin", "kural tabanlı ön eleme")

        components = {
            "karlilik": scoring.profit_score(normal.get("margin"), worst.get("margin")) if ok else None,
            "talep": scoring.demand_score(market["reviews"], market["monthly"], market["sold"]),
            "rekabet": scoring.competition_score(market["sellers"], market["n"], market["median_reviews"]),
            "trend": scoring.trend_score(series, hits),
            "tedarikci": scoring.supplier_score(supplier),
            "lojistik": scoring.logistics_score(measured[0], volume) if measured else None,
            "risk": {"dusuk": 1.0, "orta": 0.6, "yuksek": 0.2, "kritik": 0.0}[level],
        }
        weights_rule = next((r["weights"] for r in rules if r["type"] == "weights"), None)
        adjust = sum(r["points"] for r in rules if r["type"] == "keyword_adjust" and coverage(r["match"], f"{p['title']} {p['keyword']}") == 1)
        score = scoring.total(components, weights_rule, adjust)

        def worst_status(*keys):
            order = ["varsayim", "kaynakli", "dogrulandi"]
            return min((rate_rows[k]["status"] for k in keys if rate_rows[k]), key=order.index, default=None)

        sample = 1.0 if "sale_price" in manual else min(1.0, market["n"] / 5)
        retail = offer and offer["source"] in ("aliexpress", "aliexpress_api", "dhgate") and "purchase_price" not in manual
        trust = scoring.reliability({
            "purchase": (cost_kind if unit_cost else None, cost_at, 0.5 if retail else 1.0),
            "sale": (sale_kind if sale else None, sale_at, sample), "duty": (worst_status("customs_duty", "additional_duty"), None, 1),
            "fx": (fx and usd and "gercek", min(usd["created_at"], fx["created_at"]) if fx and usd else None, 1),
            "weight": (measured[1] if measured else "varsayim" if weight_g else None, measured[3] if measured else None, 1),
            "commission": (worst_status("commission"), None, 1),
            "supplier": ("gercek" if components["tedarikci"] is not None else None, supplier and supplier["last_seen"], 1),
            "demand": ("gercek" if components["talep"] is not None else None, market["at"], sample)})
        unverified = []
        if ok:
            if worst_status("customs_duty", "additional_duty") != "dogrulandi" or not gtip:
                unverified.append("GTİP ve vergi oranı")
            if not measured:
                unverified.append("ağırlık")
            if sample < 1:
                unverified.append("Türkiye fiyat örneklemi")
        decision = scoring.decide(score["score"], trust["score"], level, unverified, normal.get("margin"))
        put("reliability", trust["score"], "tahmin", "kaynak türü, tazelik ve örneklem")
        put("updated", now, "gercek", "analiz zamanı")
        sourcing = None
        if ok and local and local["normal"]["complete"]:
            a, b = normal["net_profit"], local["normal"]["net_profit"]
            sourcing = {"cn_profit": a, "tr_profit": b, "better": "cn" if a > b else "tr",
                        "cn_capital": capital, "tr_capital": local["normal"]["cash_flow"]["upfront_total"]}
        analysis = {
            "fields": list(out.values()), "missing": [f["label"] for f in out.values() if f["kind"] == "eksik"],
            "scenarios": cases, "local": local, "sourcing": sourcing, "score": score, "reliability": trust, "decision": decision,
            "risk": assessment, "market": {k: v for k, v in market.items() if k != "rows"}, "qty": qty, "min_qty": min_qty,
            "hs_candidate": BY_ID.get(p["category"], {}).get("hs_candidate"), "gtip": gtip,
            "assumptions": sorted({k for k, r in rate_rows.items() if r and r["status"] == "varsayim"}),
            "trend": [{k: r[k] for k in ("source", "term", "value", "observed_at")} for r in trend_rows[-20:]],
            "retail_source": bool(retail), "rules": [r.get("name", r["type"]) for r in rules], "day": today,
        }
        if save:
            self._update("commerce_products", product_id, {
                "score": score["score"] if ok else None, "band": score["band"] if ok else None, "reliability": trust["score"],
                "decision": decision["code"], "risk_level": assessment["level"], "margin": normal.get("margin"),
                "net_profit": normal.get("net_profit"), "capital": capital, "analysis": json.dumps(analysis, ensure_ascii=False),
                "analyzed_at": now, "updated_at": now})
            if ok:
                last = self.memory.one("SELECT * FROM commerce_predictions WHERE product_id=? ORDER BY id DESC LIMIT 1", (product_id,))
                if not last or now - last["created_at"] > 20 * 3600 or abs(last["margin"] - normal["margin"]) > 0.02:
                    features = {k: v for k, v in components.items()} | {"price": sale, "reliability": trust["score"], "category": p["category"]}
                    self.memory.execute(
                        "INSERT INTO commerce_predictions(product_id, score, margin, price, monthly_units, features, created_at) "
                        "VALUES (?,?,?,?,?,?,?)", (product_id, score["score"], normal["margin"], sale, market["monthly"],
                                                  json.dumps(features), now))
        return analysis

    def active_rules(self) -> list[dict]:
        return [json.loads(r["rule"]) | {"name": f"{r['name']} v{r['version']}"} for r in self.memory.query(
            "SELECT * FROM commerce_rules WHERE status='etkin' ORDER BY id")]

    # -- listeler ------------------------------------------------------------------------------
    def products(self, category: str = "", status: str = "", min_margin: float | None = None, max_capital: float | None = None,
                 min_score: float | None = None, min_reliability: float | None = None, risk_level: str = "", q: str = "",
                 sort: str = "score", limit: int = 100, include_rejected: bool = False, origin_source: str = "") -> list[dict]:
        sql, params = "SELECT p.* FROM commerce_products p WHERE 1=1", []
        for clause, value in (("p.category=?", category), ("p.status=?", status), ("p.risk_level=?", risk_level)):
            if value:
                sql += " AND " + clause
                params.append(value)
        for clause, value in (("p.margin>=?", min_margin), ("p.capital<=?", max_capital), ("p.score>=?", min_score),
                              ("p.reliability>=?", min_reliability)):
            if value is not None:
                sql += " AND " + clause
                params.append(value)
        if not include_rejected and not status:
            sql += " AND p.status NOT IN ('reddedildi','basarisiz')"
        if origin_source:
            sql += " AND EXISTS (SELECT 1 FROM commerce_offers o WHERE o.product_id=p.id AND o.source=?)"
            params.append(origin_source)
        order = {"score": "p.score IS NULL, p.score DESC, p.reliability DESC", "margin": "p.margin IS NULL, p.margin DESC",
                 "capital": "p.capital IS NULL, p.capital", "new": "p.id DESC", "reliability": "p.reliability DESC"}.get(sort)
        if not order:
            raise ValueError("Bilinmeyen sıralama")
        rows = self.memory.query(sql + f" ORDER BY {order}, p.id LIMIT 2000", params)
        if q:
            rows = [r for r in rows if coverage(q, f"{r['title']} {r['keyword']}") >= 0.99]
        return [self.summary(r) for r in rows[:max(1, min(limit, 500))]]

    def summary(self, row: dict) -> dict:
        a = row.pop("analysis", None)
        a = json.loads(a) if isinstance(a, str) else a
        f = {x["key"]: x for x in a["fields"]} if a else {}
        value = {k: f.get(k, {}).get("value") for k in ("image", "source_url", "purchase_price", "tr_price", "moq", "supplier",
                                                       "competitors", "reviews", "break_even")}
        return row | value | {"category_name": BY_ID.get(row["category"], {}).get("name", "Diğer"),
                              "decision_text": a["decision"]["text"] if a else "Analiz bekliyor",
                              "auto_ok": bool(a and a["decision"]["auto_ok"]), "missing": len(a["missing"]) if a else None,
                              "competition": next((c["value"] for c in a["score"]["components"] if c["key"] == "rekabet"), None) if a else None,
                              "sourcing": a["sourcing"] if a else None,
                              "margins": [a["scenarios"][s].get("margin") for s in profit.SCENARIOS] if a else None}

    def detail(self, product_id: int) -> dict:
        p = self.product(product_id)
        market = self.market(p)
        offers = self.memory.query("SELECT * FROM commerce_offers WHERE product_id=? OR (side='tr_toptan' AND keyword!='' AND keyword=?)",
                                   (product_id, p["keyword"]))
        return {"product": p, "offers": [o for o in offers if o["side"] != "tr"], "competitors": market["rows"][:60],
                "history": self.price_history(product_id), "manual": list(self.fields(product_id).values()),
                "feedback": self.memory.query("SELECT * FROM commerce_feedback WHERE product_id=? ORDER BY id DESC", (product_id,)),
                "sales": self.memory.query("SELECT * FROM commerce_sales WHERE product_id=? ORDER BY id DESC", (product_id,))}

    def capital_plan(self, budget: float, reserve: float = 0.3, max_products: int = 3) -> dict:
        """Stock Planner: bütçenin %30'u yedekte kalır; ilk parti sermayesi sığan ürünler seçilir."""
        if not 0 < budget < 1e12:
            raise ValueError("Bütçe pozitif olmalı")
        usable, picks, left = budget * (1 - reserve), [], budget * (1 - reserve)
        rows = [r for r in self.products(max_capital=usable, min_score=40, limit=500)
                if r["decision"] not in ("engelli", "elenecek", "veri_eksik") and (r["net_profit"] or 0) > 0]
        for r in rows:
            if len(picks) < max_products and r["capital"] <= left and all(jaccard(r["title"], x["title"]) < 0.6 for x in picks):
                picks.append(r)
                left -= r["capital"]
        near = [] if picks else self.products(sort="capital", limit=3, min_score=40)
        return {"budget": budget, "reserve": budget - usable, "spend": usable - left, "left": left, "picks": picks, "nearest": near}

    def reanalyze_stale(self, limit: int = 200) -> int:
        """Yeni teklif, kur, parametre veya kural değiştiyse ürünler yeniden hesaplanır."""
        stamp = max(self.memory.one("SELECT coalesce(max(created_at),0) AS t FROM commerce_params")["t"],
                    self.memory.one("SELECT coalesce(max(updated_at),0) AS t FROM commerce_rules")["t"],
                    self.memory.one("SELECT coalesce(max(observed_at),0) AS t FROM commerce_trends")["t"])
        rows = self.memory.query(
            "SELECT p.id FROM commerce_products p WHERE p.status!='reddedildi' AND (p.analyzed_at IS NULL OR p.analyzed_at<? OR EXISTS "
            "(SELECT 1 FROM commerce_offers o WHERE o.last_seen>p.analyzed_at AND (o.product_id=p.id OR "
            "(o.keyword!='' AND o.keyword=p.keyword)))) ORDER BY p.analyzed_at IS NOT NULL, p.analyzed_at LIMIT ?", (stamp, limit))
        for r in rows:
            self.analyze(r["id"])
        return len(rows)
