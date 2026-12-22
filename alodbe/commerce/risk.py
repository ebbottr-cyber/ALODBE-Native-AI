"""Risk Intelligence: mevzuat, güvenlik ve marka riskleri için kural tabanlı ön eleme.

Ön elemedir, hukuki görüş değildir. 'kritik' risk hiçbir puanla otomatik onaya geçmez."""
from __future__ import annotations

import re

from ..academy.training import tr_fold

LEVELS = ("dusuk", "orta", "yuksek", "kritik")
_R = [
    # (seviye, kod, açıklama, desen — tr_fold uygulanmış metinde aranır)
    ("kritik", "sahte_marka", "Taklit/kopya ürün ifadesi",
     r"\b(?:replika|replica|1:1|aaa quality|super kopya|imitasyon marka|a kalite|counterfeit|fake)\b"),
    ("kritik", "yasakli", "Satışı veya ithalatı yasak ya da özel izne bağlı ürün olabilir",
     r"\b(?:elektronik sigara|e-?cig\w*|vape\w*|silah|tabanca|gun|airsoft|muşta|musta|brass knuckles|sustali|kelebek bicak|butterfly knife|"
     r"sok cihazi|taser|stun gun|jammer|sinyal kesici|gizli kamera|spy camera|ilac|medicine|pestisit|pesticide|havai fisek|firework\w*)\b"),
    ("kritik", "marka", "Tescilli marka veya lisanslı karakter adı geçiyor; marka/lisans belgesi olmadan satılamaz",
     r"\b(?:nike|adidas|puma|apple|iphone original|airpods|samsung original|disney|marvel|lego|pokemon|hello kitty|barbie|stanley cup|"
     r"dyson|gucci|louis vuitton|chanel|rolex|bmw logo|mercedes logo|audi logo|labubu|pop mart|sanrio|stitch figur)\b"),
    ("yuksek", "bebek_guvenlik", "Bebek/çocuk ürünü: ürün güvenliği, kimyasal ve mekanik testler gerekebilir",
     r"\b(?:bebek|baby|infant|bebe|emzik|pacifier|biberon|toddler|stroller|teether)\b"),
    ("yuksek", "oyuncak", "Oyuncak: Oyuncak Güvenliği Yönetmeliği, CE ve ithalat denetimi",
     r"\b(?:oyuncak\w*|toy|toys|yapboz|puzzle|building blocks|yapi bloklari|flash cards|egitici kart)\b"),
    ("yuksek", "elektrikli", "Elektrikli/pilli ürün: CE, LVD/EMC/RoHS ve pil taşıma koşulları",
     r"\b(?:elektrikli|electric|battery|batarya\w*|pilli|lithium|lityum|powerbank|power bank|sarj aleti|charger|adaptor|adapter|"
     r"bluetooth|wifi|wireless|kablosuz|usb lamba|led light|rechargeable|sarjli)\b"),
    ("yuksek", "kozmetik", "Kozmetik veya cilde uygulanan ürün: bildirim ve güvenlik değerlendirmesi",
     r"\b(?:krem|cream|serum|lotion|losyon|sampuan|shampoo|parfum|perfume|ruj|lipstick|maskara|dovme|tattoo ink)\b"),
    ("yuksek", "tibbi", "Tıbbi cihaz veya sağlık iddiası", r"\b(?:tibbi|medical|ortopedik|orthopedic|tedavi|therapy|korse|tansiyon|thermometer)\b"),
    ("yuksek", "kkd", "Kişisel koruyucu donanım: CE ve KKD Yönetmeliği", r"\b(?:koruyucu gozluk|safety goggles|baret|helmet|kask|solunum maskesi|respirator)\b"),
    ("orta", "gida_temas", "Gıda ile temas eden malzeme: uygunluk beyanı ve ithalat kontrolü",
     r"\b(?:mutfak|kitchen|spatula|tabak|tableware|bowl|mama kabi|kase|sise|bottle|kapak|lids|dograyici|chopper|baharat|spice|sofra|cutlery)\b"),
    ("orta", "tekstil", "Tekstil/deri: etiketleme ve kimyasal (azo boya) kontrolleri",
     r"\b(?:kilif\w*|canta\w*|bag|eldiven\w*|gloves|havlu|towel|yastik\w*|pillow|hali|rug|ortu\w*|bib|onluk|sleeve)\b"),
    ("orta", "kesici", "Kesici ürün: taşıma ve satış kısıtı olabilir", r"\b(?:bicak|knife|makas|scissors|blade|falcata|cutter)\b"),
    ("orta", "patent", "Yenilikçi mekanizma iddiası: patent/tasarım tescili aranmalı", r"\b(?:patent\w*|patented|new design|private mold|ozel tasarim)\b"),
]
RULES = [(level, code, text, re.compile(pattern)) for level, code, text, pattern in _R]
CATEGORY_RISK = {"oyuncak": ("yuksek", "oyuncak", "Oyuncak kategorisi: CE ve ithalat denetimi"),
                 "bebek": ("yuksek", "bebek_guvenlik", "Bebek kategorisi: ürün güvenliği testleri"),
                 "mutfak": ("orta", "gida_temas", "Mutfak kategorisi: gıda ile temas kontrolü")}


def assess(texts: list[str], category: str = "", flags: list[str] | None = None, brands: list[str] | None = None) -> dict:
    folded = " | ".join(tr_fold(t) for t in texts if t)
    found = {code: {"level": level, "code": code, "text": text} for level, code, text, pattern in RULES
             if pattern.search(folded)}
    if category in CATEGORY_RISK:
        level, code, text = CATEGORY_RISK[category]
        found.setdefault(code, {"level": level, "code": code, "text": text})
    real = [b for b in (brands or []) if b and tr_fold(b) not in ("oem", "no brand", "generic", "markasiz", "diger", "other", "n/a")]
    if real:
        found.setdefault("markali", {"level": "yuksek", "code": "markali",
                                     "text": f"Tedarik ilanında marka var ({real[0]}); yetki belgesi gerekir"})
    if "supheli_metin" in (flags or []):
        found["supheli_metin"] = {"level": "yuksek", "code": "supheli_metin", "text": "İlan metninde yönlendirme/talimat benzeri içerik var"}
    items = sorted(found.values(), key=lambda x: -LEVELS.index(x["level"]))
    return {"level": items[0]["level"] if items else "dusuk", "items": items,
            "note": "Anahtar kelimeye dayalı ön elemedir; mevzuat, marka ve patent sorgusu ayrıca yapılmalıdır."}
