"""Veri kaynakları kütüğü ve erişim durumu. İzinler kullanıcı tarafından panelden kaynak kaynak verilir."""
from __future__ import annotations

import time
from dataclasses import dataclass

STATUS_TR = {
    "denenmedi": "Denenmedi", "erisilebilir": "Erişilebilir", "veri_yok": "Erişildi, okunabilir ürün verisi yok",
    "robots_engeli": "robots.txt izin vermiyor", "engellendi": "Site otomatik erişimi engelledi",
    "giris_gerekli": "Giriş veya doğrulama istiyor", "hiz_siniri": "Hız sınırı", "anahtar_gerekli": "Resmî API anahtarı gerekli",
    "hata": "Bağlantı hatası", "elle": "Yalnızca elle içe aktarma",
}


@dataclass(frozen=True)
class Source:
    id: str
    name: str
    side: str            # cn | tr | trend | fx
    access: str          # acik | sayfa | api | elle
    home: str
    search_url: str = ""  # {q} yerine sorgu gelir
    lang: str = "tr"
    needs_js: bool = False
    note: str = ""


_PAGE = "Kamuya açık sayfalar; robots.txt ve kullanım şartlarına tabidir. Engellenirse aşılmaz, dosyadan içe aktarın."
SOURCES: dict[str, Source] = {s.id: s for s in (
    Source("tcmb", "TCMB döviz kurları", "fx", "acik", "https://www.tcmb.gov.tr/", note="Resmî günlük kur XML'i."),
    Source("aliexpress_api", "AliExpress Affiliate API", "cn", "api", "https://api-sg.aliexpress.com/", lang="en",
           note="Resmî API. config\\commerce-keys.json içinde app_key, app_secret ve tracking_id gerekir. Fiyatlar perakendedir."),
    Source("alibaba", "Alibaba", "cn", "sayfa", "https://www.alibaba.com/",
           "https://www.alibaba.com/trade/search?SearchText={q}", "en", True, _PAGE),
    Source("1688", "1688", "cn", "sayfa", "https://www.1688.com/",
           "https://s.1688.com/selloffer/offer_search.htm?keywords={q}", "zh", True,
           _PAGE + " Genellikle giriş ister."),
    Source("aliexpress", "AliExpress", "cn", "sayfa", "https://www.aliexpress.com/",
           "https://www.aliexpress.com/w/wholesale-{q}.html", "en", True, _PAGE),
    Source("madeinchina", "Made-in-China", "cn", "sayfa", "https://www.made-in-china.com/",
           "https://www.made-in-china.com/products-search/hot-china-products/{q}.html", "en", False, _PAGE),
    Source("globalsources", "Global Sources", "cn", "sayfa", "https://www.globalsources.com/",
           "https://www.globalsources.com/searchList/products?keyWord={q}", "en", True, _PAGE),
    Source("dhgate", "DHgate", "cn", "sayfa", "https://www.dhgate.com/",
           "https://www.dhgate.com/wholesale/search.do?searchkey={q}", "en", True, _PAGE),
    Source("trendyol", "Trendyol", "tr", "sayfa", "https://www.trendyol.com/", "https://www.trendyol.com/sr?q={q}", note=_PAGE),
    Source("hepsiburada", "Hepsiburada", "tr", "sayfa", "https://www.hepsiburada.com/",
           "https://www.hepsiburada.com/ara?q={q}", note=_PAGE),
    Source("n11", "N11", "tr", "sayfa", "https://www.n11.com/", "https://www.n11.com/arama?q={q}", note=_PAGE),
    Source("amazon_tr", "Amazon Türkiye", "tr", "sayfa", "https://www.amazon.com.tr/",
           "https://www.amazon.com.tr/s?k={q}", note=_PAGE),
    Source("pazarama", "Pazarama", "tr", "sayfa", "https://www.pazarama.com/",
           "https://www.pazarama.com/arama?q={q}", needs_js=True, note=_PAGE),
    Source("ciceksepeti", "ÇiçekSepeti", "tr", "sayfa", "https://www.ciceksepeti.com/",
           "https://www.ciceksepeti.com/arama?query={q}", needs_js=True, note=_PAGE),
    Source("akakce", "Akakçe", "tr", "sayfa", "https://www.akakce.com/", "https://www.akakce.com/arama/?q={q}", note=_PAGE),
    Source("cimri", "Cimri", "tr", "sayfa", "https://www.cimri.com/", "https://www.cimri.com/arama?q={q}", note=_PAGE),
    Source("google_trends", "Google Trends (günlük yükselenler)", "trend", "acik", "https://trends.google.com/",
           note="Kamuya açık günlük RSS. Terim bazlı seri için CSV dışa aktarıp içe aktarın."),
    Source("tiktok_cc", "TikTok Creative Center", "trend", "elle", "https://ads.tiktok.com/business/creativecenter/",
           note="Sayfa etkileşim ister; verileri CSV/Excel ile içe aktarın."),
    Source("pinterest_trends", "Pinterest Trends", "trend", "elle", "https://trends.pinterest.com/",
           note="CSV dışa aktarımını içe aktarın."),
    Source("dosya", "Dosya ve elle giriş (üretici, toptancı, teklif)", "tr", "elle", "",
           note="CSV/Excel ile Türkiye'deki üretici ve toptancılar veya tedarikçi teklifleri."),
)}


class SourceBook:
    def __init__(self, memory):
        self.memory = memory
        with memory.transaction() as db:
            for s in SOURCES.values():
                db.execute("INSERT OR IGNORE INTO commerce_sources(id, status) VALUES (?,?)",
                           (s.id, "elle" if s.access == "elle" else "denenmedi"))

    def state(self, source_id: str) -> dict:
        if source_id not in SOURCES:
            raise KeyError(f"Bilinmeyen kaynak: {source_id}")
        return self.memory.one("SELECT * FROM commerce_sources WHERE id=?", (source_id,))

    def set_consent(self, source_id: str, consent: bool) -> dict:
        self.state(source_id)
        if SOURCES[source_id].access == "elle":
            raise ValueError("Bu kaynak yalnızca elle içe aktarılır; ağ izni gerekmez")
        self.memory.execute("UPDATE commerce_sources SET consent=?, consent_at=?, next_allowed=0 WHERE id=?",
                            (int(consent), time.time(), source_id))
        self.memory.guardian_event("commerce_consent", f"{source_id}: {'izin verildi' if consent else 'izin kaldırıldı'}")
        return self.state(source_id)

    def record(self, source_id: str, status: str, detail: str = "", http_code: int | None = None, wait: float = 0,
               ok: bool = False):
        now = time.time()
        self.memory.execute(
            "UPDATE commerce_sources SET status=?, detail=?, http_code=?, last_try=?, last_ok=CASE WHEN ? THEN ? ELSE last_ok END, "
            "ok_count=ok_count+?, fail_count=fail_count+?, next_allowed=max(next_allowed, ?) WHERE id=?",
            (status, detail[:300], http_code, now, ok, now, int(ok), int(not ok), now + wait if wait else 0, source_id))

    def usable(self, side: str | None = None) -> list[Source]:
        """İzin verilmiş ve arama yapabilen kaynaklar."""
        rows = {r["id"] for r in self.memory.query("SELECT id FROM commerce_sources WHERE consent=1")}
        return [s for s in SOURCES.values() if s.id in rows and (side is None or s.side == side)
                and (s.search_url or s.access == "api")]

    def overview(self) -> list[dict]:
        rows = {r["id"]: r for r in self.memory.query("SELECT * FROM commerce_sources")}
        offers = {r["source"]: r["n"] for r in self.memory.query(
            "SELECT source, count(*) AS n FROM commerce_offers GROUP BY source")}
        return [{"id": s.id, "name": s.name, "side": s.side, "access": s.access, "home": s.home, "needs_js": s.needs_js,
                 "note": s.note, "offers": offers.get(s.id, 0),
                 **{k: rows[s.id][k] for k in ("consent", "status", "detail", "http_code", "last_try", "last_ok",
                                               "next_allowed", "ok_count", "fail_count")},
                 "status_text": STATUS_TR.get(rows[s.id]["status"], rows[s.id]["status"])} for s in SOURCES.values()]
