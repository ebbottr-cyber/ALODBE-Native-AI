"""Türkçe e-ticaret komutlarını belirlenimli olarak araçlara çevirir. Emin olunmayan mesaj normal sohbete kalır."""
from __future__ import annotations

import re

from ..academy.training import tr_fold
from .service import SEEDS, coverage, fold_category, tokens
from .sources import SOURCES

URL = re.compile(r"https?://[^\s<>\"']+", re.I)
PRODUCT = r"\burun|\bfirsat|aksesuar|esya"
NUMBERS = {"on": 10, "on bes": 15, "yirmi": 20, "yirmi bes": 25, "otuz": 30, "otuz bes": 35, "kirk": 40, "elli": 50}
SOURCE_WORDS = {"alibaba": "alibaba", "1688": "1688", "aliexpress": "aliexpress", "made in china": "madeinchina", "made-in-china": "madeinchina",
                "global sources": "globalsources", "dhgate": "dhgate", "trendyol": "trendyol", "hepsiburada": "hepsiburada", "n11": "n11",
                "pazarama": "pazarama", "ciceksepeti": "ciceksepeti", "akakce": "akakce", "cimri": "cimri"}


def _amount(t: str) -> float | None:
    m = re.search(r"(\d[\d.,]*)\s*(milyon|bin|k)?\s*(?:tl|lira|try|₺)", t) or \
        re.search(r"(\d[\d.,]*)\s*(milyon|bin)\b(?=.*(?:sermaye|butce))", t)
    if not m:
        return None
    raw = m[1].rstrip(".,")
    raw = raw.replace(".", "").replace(",", ".") if re.fullmatch(r"\d{1,3}(?:\.\d{3})+(?:,\d+)?", raw) else raw.replace(",", ".")
    try:
        return float(raw) * {"milyon": 1e6, "bin": 1e3, "k": 1e3}.get(m[2], 1)
    except ValueError:
        return None


def parse(text: str) -> tuple[str, dict] | None:
    t = re.sub(r"\s+", " ", tr_fold(text).replace("’", "'")).strip()
    t = re.sub(r"^(?:hey |selam )?alodbe[,:! ]*", "", t)
    for word, digit in NUMBERS.items():
        t = re.sub(rf"\byuzde {word}\b", f"yuzde {digit}", t)
    args: dict = {}

    def has(*patterns):
        return any(re.search(p, t) for p in patterns)

    if m := re.search(r"#\s*(\d+)|\b(\d+) (?:numarali|nolu|no'lu) urun", t):
        args["product_id"] = int(m[1] or m[2])
    if m := URL.search(text):
        args["url"] = m.group().rstrip(".,;)")
        t = URL.sub("", t)
    if source := next((s for w, s in SOURCE_WORDS.items() if re.search(r"(?<!\w)" + re.escape(w), URL.sub("", t))), None):
        args["source"] = source
    if re.search(r"\bamazon(?:'?[dt][ae]n?\b| tr\b| turkiye)", t):
        args["source"] = "amazon_tr"
    if m := re.search(r"(?:%|yuzde)\s*(\d{1,3})", t):
        args["min_margin"] = int(m[1]) / 100
    if m := re.search(r"\b(\d{1,3})\s*(?:adet\s*)?(?:karli\s*)?(?:urun|firsat)", t):
        args["count"] = max(1, min(int(m[1]), 100))
    if category := fold_category(URL.sub("", text)):
        args["category"] = category
    if seed := next((s for s in SEEDS if coverage(s, text) == 1 and (len(tokens(s)) > 1 or tr_fold(s)[:8] in t)), None):
        args["keyword"], args["category"] = seed, SEEDS[seed]["category"]
    this = "product_id" in args or "url" in args or has(r"\bbu urun", r"\bbunun\b", r"\bbu tedarikci", r"\bbu firma")

    if has(r"(?:basarisiz|hatali|yanlis|kotu).*(?:oneri|urun|satis|tahmin).*(?:ogren|ders)", r"(?:oneri|urun|satis)\w*.*hata\w*.*ogren"):
        return "learn", {}
    if has(r"(?:gecen hafta|onceki hafta|dunku|\bdun\b|gecen ay).*(?:karsilastir|kiyasla|fark|degis)") and has(PRODUCT, r"top 100|e-?ticaret"):
        return "compare", {"days": 1 if re.search(r"\bdun", t) else 30 if "gecen ay" in t else 7}
    if has(r"(?:gunluk|bugun\w*).*(?:e-?ticaret|firsat|urun|ticaret).*rapor", r"e-?ticaret raporu", r"ticaret raporu"):
        return "daily_report", {}
    if has(r"haftalik.*(?:kategori|e-?ticaret).*(?:analiz|rapor)"):
        return "weekly_report", {}
    if has(r"(?:veri|e-?ticaret) kaynak\w*.*(?:durum|eris|goster|nedir|hangi)"):
        return "sources", {}
    if has(r"cin'?den.*turkiye'?den.*(?:mantikli|karli|ucuz|avantaj|iyi|hangisi)", r"turkiye'?den.*cin'?den.*(?:mantikli|karli|ucuz|avantaj|iyi|hangisi)"):
        return "sourcing", args
    if has(r"tedarikci\w*.*(?:guvenilir|guven|saglam|dogrula|incele|nasil)", r"bu firma.*guven"):
        return "supplier", args
    if this or args.get("keyword"):
        if has(r"gumru|ithalat maliyet|vergi"):
            return "customs", args
        if has(r"rakip|rakib|satici"):
            return "competitors", args
        if has(r"karli|kar marj|kazan|maliyet|basabas|karini"):
            return "profit", args
        if has(r"risk|mevzuat|marka|patent"):
            return "risk", args
        if has(r"\btrend(?!yol)|talep|satar mi"):
            return "demand", args
    if "url" in args and args.get("url") and has(r"incele|analiz|arastir|bak|degerlendir|kac|ne kadar"):
        return "url", args
    if "product_id" in args and has(r"goster|incele|analiz|detay|degerlendir"):
        return "profit", args
    budget = _amount(t)
    if budget and has(r"sermaye|butce|param var|paray?la|para ile") and has(r"\bsat", r"urun", r"is kur", r"\bticaret"):
        return "capital", {"budget": budget}
    if budget and has(r"ne satabilir", r"hangi urun"):
        return "capital", {"budget": budget}
    if has(r"rekabet\w* (?:dusuk|az)", r"rakib\w* az", r"az rakip", r"dusuk rekabet") and has(PRODUCT, r"kategori"):
        return "low_competition", args
    if has(PRODUCT) and has(r"list|goster|sirala|hangileri|neler|getir") and (args.keys() & {"min_margin", "category", "count"} or has(r"karli|firsat|top 100|en iyi")):
        return "list", args
    if "min_margin" in args and has(r"marj") and has(PRODUCT):
        return "list", args
    if has(r"trend urun", r"yukselen urun", r"trend radar"):
        return "trend", args
    if has(r"\bkarli\b.*urun.*\boner", r"\burun\w*.*\boner.*\bsat(?:mak|ayim|abil)"):
        return "list", args
    if has(r"cin'?den.*\b(?:ne|neler|hangi)\b.*(?:sat|getir|ithal)"):
        return "discover", args
    research = has(r"\barastir(?!ma uzman)", r"\bbul\b|\bbulur|\bbulsana|\bkesfet|\btara\b|\bara\b(?= *[.!?]?$)")
    if research and (args.keys() & {"category", "keyword", "source"} or has(r"karli")) and (has(PRODUCT, r"kategori") or "source" in args or "keyword" in args):
        return "discover", args
    return None


def source_name(source_id: str) -> str:
    return SOURCES[source_id].name
