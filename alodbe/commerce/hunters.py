"""Kaynaklardan veri toplayan araçlar: China/Turkey/Trend/Product Hunter ve görsel indirme."""
from __future__ import annotations

import hashlib
import hmac
import json
import time
import urllib.parse

from ..guardian.rules import COMMERCE_HOSTS
from . import images, parsers
from .fetcher import FetchBlocked
from .service import BY_ID, SEEDS
from .sources import SOURCES

TCMB_URL = "https://www.tcmb.gov.tr/kurlar/today.xml"
TRENDS_URL = "https://trends.google.com/trending/rss?geo=TR"
DEFAULT_CURRENCY = {"1688": "CNY", "trendyol": "TRY", "hepsiburada": "TRY", "n11": "TRY", "amazon_tr": "TRY", "pazarama": "TRY",
                    "ciceksepeti": "TRY", "akakce": "TRY", "cimri": "TRY"}


def source_for(url: str) -> str | None:
    host = (urllib.parse.urlsplit(url).hostname or "").lower()
    for source, hosts in COMMERCE_HOSTS.items():
        if source in SOURCES and SOURCES[source].access == "sayfa" and (host == hosts[0] or host.endswith("." + hosts[0])):
            return source
    return None


class Hunters:
    def __init__(self, store, fetcher, keys_path):
        self.store = store
        self.fetcher = fetcher
        self.keys_path = keys_path

    def keys(self) -> dict:
        """Resmî API anahtarları yalnızca yöneticinin yazdığı dosyadan okunur; API'de ve günlükte gösterilmez."""
        try:
            data = json.loads(self.keys_path.read_text(encoding="utf-8-sig"))
            return data if isinstance(data, dict) else {}
        except (OSError, ValueError):
            return {}

    # -- döviz ve trend --------------------------------------------------------------------------
    def update_fx(self) -> dict:
        page = self.fetcher.get("tcmb", TCMB_URL, "application/xml,text/xml")
        data = parsers.parse_tcmb(page["body"])
        if "USD" not in data["rates"] or not data["day"]:
            raise ValueError("TCMB yanıtında kur bulunamadı")
        for code, value in data["rates"].items():
            old = self.store.params.fx(code)
            if not old or old["value"] != value or old["valid_from"] != data["day"]:
                self.store.params.set("fx." + code, value, "TCMB döviz satış", url=TCMB_URL, valid_from=data["day"], created_by="Trend Hunter")
        self.store.log("Profit Calculator", f"TCMB kuru {data['day']}: {data['rates']}")
        return data

    def update_trends(self) -> dict:
        page = self.fetcher.get("google_trends", TRENDS_URL, "application/rss+xml,application/xml")
        n = self.store.add_trends("google_trends", parsers.parse_trends_rss(page["body"]))
        self.store.log("Trend Hunter", f"{n} yükselen arama kaydedildi")
        return {"terms": n}

    # -- arama --------------------------------------------------------------------------------------
    def query_text(self, source_id: str, keyword: str) -> str | None:
        """Türkçe araştırma başlığını kaynağın diline çevirir; sözlükte yoksa None (tahmini çeviri yapılmaz)."""
        lang, seed = SOURCES[source_id].lang, SEEDS.get(keyword)
        if lang == "tr":
            return keyword
        if seed:
            return seed[lang]
        own = self.store.setting("sozluk", {}).get(keyword, {})
        if own.get(lang) or own.get("en"):
            return own.get(lang) or own["en"]
        return keyword if keyword.isascii() or lang == "zh" and any("\u4e00" <= c <= "\u9fff" for c in keyword) else None

    def search(self, source_id: str, keyword: str, category: str = "") -> dict:
        source = SOURCES[source_id]
        text = self.query_text(source_id, keyword)
        if text is None:
            raise ValueError(f"'{keyword}' için {source.name} dilinde karşılık yok; İngilizce/Çince anahtar kelime girin")
        if source_id == "aliexpress_api":
            rows = self._aliexpress(text)
        else:
            quoted = urllib.parse.quote(text.replace(" ", "-") if "wholesale-{q}" in source.search_url else text, safe="",
                                        encoding="gbk" if source_id == "1688" else "utf-8")
            page = self.fetcher.get(source_id, source.search_url.format(q=quoted), render=source.needs_js)
            rows = parsers.parse_page(page["url"], page["body"], DEFAULT_CURRENCY.get(source_id))
            if not rows:
                hint = " Sayfa tarayıcı gerektiriyor olabilir (INSTALL.ps1 -WithBrowser)." if source.needs_js and not (
                    self.fetcher.browser and self.fetcher.browser.available()) else ""
                self.store.book.record(source_id, "veri_yok", "Yapılandırılmış ürün verisi bulunamadı." + hint, 200)
                return {"offers": 0, "products": [], "note": "yapılandırılmış ürün verisi yok"}
        return self._save(source_id, rows, keyword, category or SEEDS.get(keyword, {}).get("category", ""))

    def _save(self, source_id, rows, keyword, category, product_id=None) -> dict:
        products, saved, new = set(), 0, 0
        for row in rows:
            try:
                offer = self.store.add_offer(SOURCES[source_id].side, source_id, row, keyword, category, product_id)
            except ValueError:
                continue
            saved += 1
            new += offer["new"]
            if offer["product_id"]:
                products.add(offer["product_id"])
        engine = "China Hunter" if SOURCES[source_id].side == "cn" else "Turkey Hunter"
        self.store.log(engine, f"{SOURCES[source_id].name} '{keyword}': {saved} teklif ({new} yeni)")
        return {"offers": saved, "new": new, "products": sorted(products)}

    def fetch_url(self, url: str, product_id: int | None = None) -> dict:
        """Kullanıcının verdiği ürün bağlantısı."""
        source_id = source_for(url)
        if not source_id:
            raise ValueError("Bu bağlantı izinli kaynaklardan birine ait değil")
        source = SOURCES[source_id]
        page = self.fetcher.get(source_id, url, render=source.needs_js)
        rows = parsers.parse_page(page["url"], page["body"], DEFAULT_CURRENCY.get(source_id))
        if not rows:
            self.store.book.record(source_id, "veri_yok", "Ürün sayfasında yapılandırılmış veri yok", 200)
            raise ValueError("Sayfada okunabilir ürün verisi yok; bilgileri elle girin")
        path = urllib.parse.urlsplit(page["url"]).path
        row = next((r for r in rows if urllib.parse.urlsplit(r["url"]).path == path), rows[0])
        result = self._save(source_id, [row], "", "", product_id)
        if source.side == "tr" and not product_id:
            product = self.store.create_product(row["title"], origin=source_id)
            self.store.memory.execute("UPDATE commerce_offers SET product_id=? WHERE source=? AND url=?", (product, source_id, row["url"]))
            result["products"] = [product]
        if product_id and not result["products"]:
            result["products"] = [product_id]
        return result

    def _aliexpress(self, text: str) -> list[dict]:
        key = self.keys().get("aliexpress") or {}
        if not all(key.get(k) for k in ("app_key", "app_secret", "tracking_id")):
            self.store.book.record("aliexpress_api", "anahtar_gerekli", "config\\commerce-keys.json içinde aliexpress anahtarı yok")
            raise FetchBlocked("anahtar_gerekli", "AliExpress Affiliate API anahtarı gerekli")
        params = {"app_key": key["app_key"], "timestamp": str(int(time.time() * 1000)), "sign_method": "sha256",
                  "method": "aliexpress.affiliate.product.query", "format": "json", "v": "2.0", "keywords": text,
                  "target_currency": "USD", "target_language": "EN", "ship_to_country": "TR", "page_no": "1", "page_size": "50",
                  "tracking_id": key["tracking_id"]}
        params["sign"] = aliexpress_sign(params, key["app_secret"])
        page = self.fetcher.get("aliexpress_api", "https://api-sg.aliexpress.com/sync?" + urllib.parse.urlencode(params),
                                "application/json", check_robots=False)  # belgelenmiş API uç noktası
        return parse_aliexpress(json.loads(page["body"]))

    # -- görsel ------------------------------------------------------------------------------------------
    def fetch_image(self, offer_id: int) -> dict:
        offer = self.store.offer(offer_id)
        if not offer["image_url"]:
            raise ValueError("Teklifte görsel bağlantısı yok")
        page = self.fetcher.get(offer["source"], offer["image_url"], "image/*")
        return self.store_image(offer_id, page["body"])

    def store_image(self, offer_id: int, data: bytes) -> dict:
        image = images.load(data)
        images.save_thumb(image, self.store.image_dir / f"{int(offer_id)}.jpg")
        self.store.memory.execute("UPDATE commerce_offers SET image_hash=? WHERE id=?", (images.signature(image), offer_id))
        return {"offer": offer_id}

    def match_image(self, data: bytes, limit: int = 12) -> list[dict]:
        """Image Matcher: yüklenen görsele en yakın kayıtlı teklifler."""
        sig = images.signature(images.load(data))
        rows = self.store.memory.query("SELECT id, product_id, side, source, title, price, currency, url, image_hash FROM commerce_offers "
                                       "WHERE image_hash IS NOT NULL")
        for r in rows:
            r["similarity"] = round(images.similarity(sig, r.pop("image_hash")), 3)
        rows = sorted((r for r in rows if r["similarity"] >= 0.6), key=lambda r: -r["similarity"])[:limit]
        self.store.log("Image Matcher", f"{len(rows)} yakın görsel")
        return rows


def aliexpress_sign(params: dict, secret: str) -> str:
    body = "".join(k + str(params[k]) for k in sorted(params) if k != "sign")
    return hmac.new(secret.encode(), body.encode(), hashlib.sha256).hexdigest().upper()


def parse_aliexpress(data: dict) -> list[dict]:
    if "error_response" in data:
        raise ValueError(f"AliExpress API hatası: {parsers.clean(data['error_response'].get('msg'), 200)}")
    result = data.get("aliexpress_affiliate_product_query_response", {}).get("resp_result", {})
    if result.get("resp_code") not in (200, "200"):
        raise ValueError(f"AliExpress API yanıtı: {parsers.clean(result.get('resp_msg'), 200)}")
    products = ((result.get("result") or {}).get("products") or {}).get("product") or []
    rows = []
    for p in products:
        price = parsers.strict_number(p.get("target_sale_price") or p.get("sale_price"))
        rate = parsers.strict_number(str(p.get("evaluate_rate") or "").rstrip("%"))
        title, flags = parsers.safe_title(p.get("product_title"))
        if price and p.get("product_detail_url"):
            rows.append({"title": title, "flags": flags, "url": str(p["product_detail_url"]).split("?")[0], "price": price,
                         "currency": p.get("target_sale_price_currency") or "USD", "image_url": p.get("product_main_image_url"),
                         "seller": parsers.clean(p.get("shop_name") or p.get("shop_id"), 120) or None, "moq": 1,
                         "sold_count": parsers.integer(p.get("lastest_volume")), "rating": rate / 20 if rate else None, "method": "api"})
    return rows


def category_keywords(category: str) -> list[str]:
    return [s["tr"] for s in BY_ID[category]["seeds"]]
