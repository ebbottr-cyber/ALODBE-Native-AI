"""Yapılandırılmış veri ayrıştırıcıları: JSON-LD, gömülü JSON, OpenGraph, TCMB XML, Google Trends RSS, CSV/Excel.

Web metni güvenilmeyen veridir: kontrol karakterleri temizlenir, kısaltılır ve talimat gibi görünen
metin işaretlenir. Hiçbir metin komut olarak yorumlanmaz.
"""
from __future__ import annotations

import csv
import html
import io
import json
import math
import re
import unicodedata
import urllib.parse
import xml.etree.ElementTree as ET
from html.parser import HTMLParser

INJECTION = re.compile(
    r"(?:ignore|disregard|forget)\s+(?:all|any|the|your|previous|above)|system\s*prompt|you are now|"
    r"(?:önceki|yukarıdaki|tüm)\s+(?:talimat|kural)|talimatları?\s+(?:unut|yok say)|kuralları?\s+(?:unut|yok say|değiştir)|"
    r"sistem\s+(?:istemi|mesajı)|sen artık|\"arac\"\s*:|<\|im_|\[/?INST\]|<<SYS", re.I)
CURRENCIES = (("US$", "USD"), ("USD", "USD"), ("CN¥", "CNY"), ("RMB", "CNY"), ("CNY", "CNY"), ("元", "CNY"), ("¥", "CNY"),
              ("￥", "CNY"), ("EUR", "EUR"), ("€", "EUR"), ("TRY", "TRY"), ("TL", "TRY"), ("₺", "TRY"), ("$", "USD"))
NUMBER = re.compile(r"\d[\d.,\s\u00a0]*\d|\d")
MAX_ITEMS = 60


def clean(value, limit: int = 200) -> str:
    text = html.unescape(str(value if value is not None else ""))
    text = re.sub(r"<[^>]*>", " ", text)
    text = "".join(c if unicodedata.category(c)[0] != "C" else " " for c in unicodedata.normalize("NFKC", text))
    return re.sub(r"\s+", " ", text).strip()[:limit]


def suspicious(text: str) -> bool:
    return bool(INJECTION.search(text or ""))


def safe_title(value) -> tuple[str, list[str]]:
    title = clean(value)
    if suspicious(clean(value, 5000)):
        return "[şüpheli metin gizlendi]", ["supheli_metin"]
    return title, []


def number(text) -> float | None:
    """'1.299,90', '1,299.90', '12.5', '1.299' (binlik) biçimlerini çözer."""
    if isinstance(text, bool) or text is None:
        return None
    if isinstance(text, (int, float)):
        return float(text) if math.isfinite(text) else None
    match = NUMBER.search(str(text))
    if not match:
        return None
    s = re.sub(r"[\s\u00a0]", "", match.group())
    if "," in s and "." in s:
        s = s.replace(".", "").replace(",", ".") if s.rfind(",") > s.rfind(".") else s.replace(",", "")
    elif "," in s:
        head, _, tail = s.rpartition(",")
        s = s.replace(",", "") if len(tail) == 3 and head != "0" else s.replace(",", "", s.count(",") - 1).replace(",", ".")
    elif s.count(".") > 1 or (s.count(".") == 1 and len(s.split(".")[1]) == 3 and s.split(".")[0] != "0"):
        s = s.replace(".", "")
    try:
        return float(s)
    except ValueError:
        return None


def strict_number(value) -> float | None:
    """schema.org fiyatları noktalı ondalıktır; önce doğrudan çözülür."""
    try:
        result = float(value)
        return result if math.isfinite(result) else None
    except (TypeError, ValueError):
        return number(value)


def currency(text, default: str | None = None) -> str | None:
    upper = str(text or "").upper()
    return next((code for mark, code in CURRENCIES if mark in upper), default)


def price_range(text, default_currency=None) -> tuple[float | None, float | None, str | None]:
    parts = [number(p) for p in re.split(r"\s*(?:-|–|~|to)\s*", str(text or "")) if NUMBER.search(p)]
    parts = [p for p in parts if p and p > 0]
    if not parts:
        return None, None, None
    return min(parts), (max(parts) if len(parts) > 1 else None), currency(text, default_currency)


def integer(value) -> int | None:
    if isinstance(value, str):
        match = re.search(r"(\d+(?:[.,]\d+)?)\s*(k\b|b\b|bin\b|万)", value, re.I)
        if match:
            return int(float(match.group(1).replace(",", ".")) * (10000 if match.group(2) == "万" else 1000))
        value = re.sub(r"(?<=\d)[.,](?=\d{3}(?!\d))", "", value)
    n = number(value)
    return int(n) if n is not None and 0 <= n < 1e12 else None


def weight_grams(text) -> float | None:
    match = re.search(r"(\d+(?:[.,]\d+)?)\s*(kgs?|kilogram|g|gr|gram)\b", str(text or ""), re.I)
    if not match:
        return None
    value = float(match.group(1).replace(",", ".")) * (1000 if match.group(2).lower().startswith("k") else 1)
    return value if 0 < value < 1e6 else None


def dimensions(text) -> str | None:
    match = re.search(r"(\d+(?:[.,]\d+)?)\s*[x×*]\s*(\d+(?:[.,]\d+)?)\s*[x×*]\s*(\d+(?:[.,]\d+)?)\s*(mm|cm)", str(text or ""), re.I)
    if not match:
        return None
    div = 10 if match.group(4).lower() == "mm" else 1
    return "x".join(f"{float(g.replace(',', '.')) / div:g}" for g in match.groups()[:3])


class _Page(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.ld, self.scripts, self.meta = [], [], {}
        self.title, self._mode, self._buf = "", None, []

    def handle_starttag(self, tag, attrs):
        a = {k: v or "" for k, v in attrs}
        if tag == "script":
            kind = a.get("type", "").lower()
            self._mode = "ld" if "ld+json" in kind else "script" if not a.get("src") else None
            self._buf = []
        elif tag == "title" and not self.title:
            self._mode, self._buf = "title", []
        elif tag == "meta":
            key = (a.get("property") or a.get("name") or a.get("itemprop") or "").lower()
            if key and a.get("content"):
                self.meta.setdefault(key, a["content"])

    def handle_data(self, data):
        if self._mode:
            self._buf.append(data)

    def handle_endtag(self, tag):
        if self._mode and tag in ("script", "title"):
            text = "".join(self._buf)
            if self._mode == "title":
                self.title = text
            else:
                (self.ld if self._mode == "ld" else self.scripts).append(text)
            self._mode = None


def _json(text):
    try:
        return json.loads(text)
    except (ValueError, RecursionError):
        return None


def _first(value):
    while isinstance(value, list):
        value = value[0] if value else None
    return value


def _name(value) -> str:
    value = _first(value)
    return clean(value.get("name")) if isinstance(value, dict) else clean(value)


def _image(value) -> str | None:
    value = _first(value)
    if isinstance(value, dict):
        value = _first(value.get("url") or value.get("contentUrl"))
    return value if isinstance(value, str) else None


def _types(node) -> set[str]:
    kind = node.get("@type")
    return {str(k).rsplit("/", 1)[-1] for k in (kind if isinstance(kind, list) else [kind])}


def _walk(node, depth=0):
    if depth > 14:
        return
    if isinstance(node, dict):
        yield node
        for v in node.values():
            if isinstance(v, (dict, list)):
                yield from _walk(v, depth + 1)
    elif isinstance(node, list):
        for v in node[:400]:
            yield from _walk(v, depth + 1)


def _absolute(base: str, url) -> str | None:
    if not isinstance(url, str) or not url.strip():
        return None
    full = urllib.parse.urljoin(base, url.strip())
    return full[:1000] if urllib.parse.urlsplit(full).scheme in ("http", "https") else None


def _offer(base, method, **f) -> dict | None:
    title, flags = safe_title(f.get("title"))
    url = _absolute(base, f.get("url")) or None
    if len(title) < 3 or not url or not f.get("price") or f["price"] <= 0:
        return None
    rating = f.get("rating")
    return {"title": title, "url": url.split("#")[0], "price": f["price"], "price_max": f.get("price_max"),
            "currency": f.get("currency"), "image_url": _absolute(base, f.get("image")), "brand": clean(f.get("brand"), 80) or None,
            "seller": clean(f.get("seller"), 120) or None, "seller_count": f.get("seller_count"),
            "rating": rating if rating is not None and 0 <= rating <= 5 else None,
            "review_count": f.get("review_count"), "sold_count": f.get("sold_count"), "moq": f.get("moq"),
            "weight_g": f.get("weight_g"), "dims_cm": f.get("dims_cm"), "method": method, "flags": flags}


def from_jsonld(page_url: str, blocks: list[str], default_currency=None) -> list[dict]:
    found = []
    for block in blocks:
        for node in _walk(_json(block)):
            if "Product" not in _types(node):
                continue
            offers = node.get("offers")
            offer = _first(offers) or {}
            if not isinstance(offer, dict):
                continue
            spec = _first(offer.get("priceSpecification")) or {}
            spec = spec if isinstance(spec, dict) else {}
            low = strict_number(offer.get("lowPrice") or offer.get("price") or spec.get("price"))
            rating = _first(node.get("aggregateRating")) or {}
            rating = rating if isinstance(rating, dict) else {}
            weight = node.get("weight")
            if isinstance(weight, dict):
                unit = {"KGM": "kg", "GRM": "g"}.get(weight.get("unitCode"), weight.get("unitText") or weight.get("unitCode") or "")
                weight = f"{weight.get('value', '')} {unit}"
            score, best = strict_number(rating.get("ratingValue")), strict_number(rating.get("bestRating")) or 5
            quantity = _first(offer.get("eligibleQuantity")) or {}
            row = _offer(page_url, "json-ld", title=node.get("name"), url=node.get("url") or offer.get("url") or page_url,
                         price=low, price_max=strict_number(offer.get("highPrice")),
                         currency=currency(offer.get("priceCurrency") or spec.get("priceCurrency"), default_currency),
                         image=_image(node.get("image")), brand=_name(node.get("brand")), seller=_name(offer.get("seller")),
                         seller_count=integer(offer.get("offerCount")) or (len(offers) if isinstance(offers, list) and len(offers) > 1 else None),
                         rating=score * 5 / best if score is not None and best else None,
                         review_count=integer(rating.get("reviewCount") or rating.get("ratingCount")),
                         moq=integer(quantity.get("minValue") if isinstance(quantity, dict) else None),
                         weight_g=weight_grams(weight))
            if row:
                found.append(row)
    return found


_TITLE_KEYS = ("name", "title", "productName", "subject", "productTitle", "puretitle", "puretitle_en")
_PRICE_KEYS = ("price", "salePrice", "sellingPrice", "discountedPrice", "finalPrice", "minPrice", "priceStr", "promotionPrice",
               "lowPrice", "currentPrice")
_URL_KEYS = ("url", "productUrl", "link", "detailUrl", "href", "productDetailUrl", "eurl", "itemUrl")
_IMAGE_KEYS = ("image", "imageUrl", "img", "mainImage", "images", "imageUrls", "picture", "imgUrl")
_REVIEW_KEYS = ("reviewCount", "ratingCount", "totalCount", "commentCount", "totalReviewCount", "reviews")


def _pick(node: dict, keys):
    return next((node[k] for k in keys if node.get(k) not in (None, "", [], {})), None)


def from_embedded(page_url: str, scripts: list[str], default_currency=None) -> list[dict]:
    """Sayfadaki uygulama durumundan (JSON) ürün benzeri nesneleri bulur. JavaScript çalıştırılmaz."""
    found = []
    for script in scripts:
        script = script.strip()
        if len(script) < 200 or not any(k in script for k in ('"price', '"salePrice', '"sellingPrice', "rice\"")):
            continue
        data = _json(script)
        if data is None:
            start = re.search(r"=\s*([{\[])", script)
            if not start:
                continue
            try:
                data, _ = json.JSONDecoder().raw_decode(script, start.start(1))
            except (ValueError, RecursionError):
                continue
        for node in _walk(data):
            title, url, price = _pick(node, _TITLE_KEYS), _pick(node, _URL_KEYS), _pick(node, _PRICE_KEYS)
            if not isinstance(title, str) or not isinstance(url, str) or price is None:
                continue
            if isinstance(price, dict):
                node = {**price, **{k: v for k, v in node.items() if k not in price}}
                price = _pick(price, _PRICE_KEYS + ("value", "amount"))
            low, high, cur = (number(price), None, None) if isinstance(price, (int, float)) else price_range(price)
            rating = node.get("ratingScore") if isinstance(node.get("ratingScore"), dict) else node
            score = _pick(rating, ("averageRating", "ratingValue", "rating", "starRating"))
            row = _offer(page_url, "gömülü-json", title=title, url=url, price=low, price_max=high,
                         currency=cur or currency(node.get("currency") or node.get("currencyCode"), default_currency),
                         image=_image(_pick(node, _IMAGE_KEYS)), brand=_name(node.get("brand")),
                         seller=_name(_pick(node, ("seller", "merchant", "companyName", "supplierName", "merchantName"))),
                         rating=number(score) if not isinstance(score, (dict, list)) else None,
                         review_count=integer(_pick(rating, _REVIEW_KEYS)) if not isinstance(_pick(rating, _REVIEW_KEYS), (dict, list)) else None,
                         sold_count=integer(_pick(node, ("soldCount", "tradeCount", "orderCount"))),
                         moq=integer(_pick(node, ("moq", "minOrder", "minOrderQuantity"))))
            if row:
                found.append(row)
    return found


def parse_page(page_url: str, body: bytes | str, default_currency: str | None = None) -> list[dict]:
    """Ürün veya arama sayfasından teklif listesi. Yapılandırılmış veri yoksa boş liste."""
    text = body.decode("utf-8", "replace") if isinstance(body, bytes) else body
    page = _Page()
    page.feed(text)
    page.close()
    rows = from_jsonld(page_url, page.ld, default_currency)
    if not rows or len(rows) < 3:
        rows += from_embedded(page_url, page.scripts, default_currency)
    if not rows:
        m = page.meta
        amount = m.get("product:price:amount") or m.get("og:price:amount") or m.get("price")
        row = _offer(page_url, "opengraph", title=m.get("og:title") or page.title, url=m.get("og:url") or page_url,
                     price=number(amount), currency=currency(m.get("product:price:currency") or m.get("og:price:currency")
                                                             or m.get("pricecurrency"), default_currency), image=m.get("og:image"))
        rows = [row] if row else []
    unique = {}
    for row in rows:
        unique.setdefault(row["url"], row)
    return list(unique.values())[:MAX_ITEMS]


def _xml(body: bytes) -> ET.Element:
    if b"<!DOCTYPE" in body[:4000].upper() or b"<!ENTITY" in body.upper():
        raise ValueError("DTD içeren XML kabul edilmez")
    return ET.fromstring(body)


def parse_tcmb(body: bytes) -> dict:
    root = _xml(body)
    rates = {}
    for node in root.findall("Currency"):
        code = node.get("CurrencyCode") or node.get("Kod")
        selling, unit = number(node.findtext("ForexSelling")), number(node.findtext("Unit")) or 1
        # Bu alanlar her zaman noktalı ondalıktır (ör. 5.123): binlik ayraç yorumunu devre dışı bırak.
        try:
            selling = float(node.findtext("ForexSelling") or "")
        except ValueError:
            continue
        if code in ("USD", "EUR", "CNY") and selling > 0:
            rates[code] = selling / unit
    day = root.get("Tarih") or ""
    match = re.fullmatch(r"(\d\d)\.(\d\d)\.(\d{4})", day)
    return {"day": f"{match[3]}-{match[2]}-{match[1]}" if match else None, "rates": rates}


def parse_trends_rss(body: bytes) -> list[dict]:
    rows = []
    for item in _xml(body).iter("item"):
        term, flags = safe_title(item.findtext("title"))
        traffic = next((c.text for c in item if c.tag.endswith("approx_traffic")), None)
        if term and not flags:
            rows.append({"term": term[:100], "value": integer(traffic), "unit": "yaklaşık arama"})
    return rows[:100]


HEADERS = {
    "baslik": "title", "urun": "title", "urunadi": "title", "title": "title", "name": "title", "productname": "title",
    "fiyat": "price", "price": "price", "satisfiyati": "price", "birimfiyat": "price", "unitprice": "price",
    "parabirimi": "currency", "doviz": "currency", "currency": "currency", "link": "url", "url": "url", "adres": "url",
    "baglanti": "url", "moq": "moq", "minsiparis": "moq", "minimumsiparis": "moq", "minorder": "moq",
    "tedarikci": "seller", "satici": "seller", "supplier": "seller", "seller": "seller", "firma": "seller",
    "agirlik": "weight", "weight": "weight", "agirlikg": "weight_g", "olculer": "dims", "boyut": "dims", "dimensions": "dims",
    "puan": "rating", "rating": "rating", "yorum": "review_count", "yorumsayisi": "review_count", "reviews": "review_count",
    "satisadedi": "sold_count", "satilan": "sold_count", "sold": "sold_count", "saticisayisi": "seller_count",
    "gorsel": "image", "image": "image", "marka": "brand", "brand": "brand", "kategori": "category", "category": "category",
    "anahtar": "keyword", "anahtarkelime": "keyword", "aramakelimesi": "keyword", "keyword": "keyword", "arama": "keyword", "taraf": "side", "side": "side",
    "terim": "term", "term": "term", "query": "term", "deger": "value", "value": "value", "yil": "years", "years": "years",
}


def header_key(text) -> str:
    text = clean(text, 60).replace("I", "ı").replace("İ", "i").lower().translate(str.maketrans("çğıöşü", "cgiosu"))
    return HEADERS.get(re.sub(r"[^a-z0-9]", "", text), "")


def read_rows(filename: str, data: bytes, limit: int = 5000) -> list[dict]:
    """CSV (; , veya sekme) ve XLSX. Başlıklar Türkçe veya İngilizce olabilir."""
    if filename.lower().endswith(".xlsx"):
        import zipfile
        from openpyxl import load_workbook
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as archive:
                if sum(i.file_size for i in archive.infolist()) > 60 * 1024 * 1024:
                    raise ValueError("Excel dosyası çok büyük")
            book = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
        except (zipfile.BadZipFile, KeyError, OSError) as exc:
            raise ValueError("Excel dosyası okunamadı") from exc
        rows = [list(r) for r in book.worksheets[0].iter_rows(values_only=True, max_row=limit + 1, max_col=60)]
        book.close()
    elif filename.lower().endswith((".csv", ".txt", ".tsv")):
        for encoding in ("utf-8-sig", "cp1254"):
            try:
                text = data.decode(encoding)
                break
            except UnicodeDecodeError:
                continue
        else:
            raise ValueError("Dosya kodlaması okunamadı (UTF-8 kaydedin)")
        first = text.split("\n", 1)[0]
        delimiter = max(";,\t", key=first.count)
        rows = list(csv.reader(io.StringIO(text), delimiter=delimiter))[:limit + 1]
    else:
        raise ValueError("Yalnızca CSV veya XLSX")
    if not rows:
        return []
    keys = [header_key(c) for c in rows[0]]
    if not any(k in ("title", "term") for k in keys):
        raise ValueError("Başlık satırında 'başlık/ürün' veya 'terim' sütunu bulunamadı")
    return [{k: v for k, v in zip(keys, row) if k and v not in (None, "")} for row in rows[1:]
            if any(v not in (None, "") for v in row)]
