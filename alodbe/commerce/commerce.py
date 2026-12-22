"""Commerce Hunter: araçları tek merkezî modelin arkasında birleştiren katman.

15 'uzman ajan' ayrı model süreçleri değil, aşağıdaki hafif Python araçlarıdır. Hiçbiri satın alma,
sipariş, ödeme veya tedarikçiye mesaj gönderme yeteneğine sahip değildir."""
from __future__ import annotations

import logging
import statistics
import time

from . import intents, parsers, profit
from .browser import Browser
from .fetcher import Fetcher, FetchBlocked
from .hunters import Hunters, source_for
from .knowledge import Knowledge
from .learning import Learning
from .params import LABELS as PARAM_LABELS, RATES
from .reports import DISCLAIMER, Reports, line, pct, tl
from .risk import assess
from .service import BY_ID, CATEGORIES, Store
from .sources import SOURCES, STATUS_TR
from .tasks import Queue

log = logging.getLogger("alodbe.commerce")
ENGINES = (
    ("Product Hunter", "Kategori ve anahtar kelimelerle ürün adayı keşfeder"),
    ("China Hunter", "Çin kaynaklarındaki teklifleri toplar"),
    ("Turkey Hunter", "Türkiye pazaryeri fiyat, yorum ve satıcılarını toplar"),
    ("Trend Hunter", "Trend verisini toplar ve ürünle eşleştirir"),
    ("Supplier Intelligence", "Tedarikçi profilini puanlar, uyarıları listeler"),
    ("Competitor Intelligence", "Rakip ilanları ve rekabet düzeyini inceler"),
    ("Profit Calculator", "Üç senaryolu birim kârlılık, KDV ve nakit akışı"),
    ("Customs Intelligence", "Gümrük kıymeti, vergi ve GTİP doğrulama durumu"),
    ("Demand Intelligence", "Yorum artışı ve trendden talep göstergesi"),
    ("Risk Intelligence", "Marka, güvenlik ve mevzuat ön elemesi"),
    ("Image Matcher", "Yerel görsel imzasıyla ürün eşleştirme"),
    ("Stock Planner", "Bütçeye göre ilk parti ve yeniden sipariş planı"),
    ("Learning Engine", "Gerçek sonuçlardan sınanan, sürümlü dersler"),
    ("Report Engine", "TOP 100, günlük, haftalık ve araştırma raporları"),
    ("Decision Engine", "Puan, güvenilirlik ve riskten nihai değerlendirme"),
)
KIND_TR = {"gercek": "gerçek", "tahmin": "tahmin", "varsayim": "varsayım", "eksik": "eksik"}
SCENARIO_TR = {"iyimser": "İyimser", "normal": "Normal", "kotumser": "Kötümser"}
STATUS_WORD = {"varsayim": "varsayım", "kaynakli": "kaynaklı", "dogrulandi": "doğrulandı"}
ASK_PRODUCT = ("Hangi ürün? Ürün numarasını (ör. #12) veya ürün bağlantısını yazın ya da önce listeden bir ürün açtırın "
               "(ör. \"#12 ürününü incele\").")


class Commerce:
    def __init__(self, memory, guardian, engine, config):
        self.memory, self.guardian, self.config = memory, guardian, config
        self.settings = config.raw["commerce"]
        self.store = Store(memory, config.data_dir)
        self.browser = Browser(self.settings["browser"], config.root / "runtime" / "browsers", guardian)
        self.fetcher = Fetcher(self.store.book, self.settings, self.browser)
        self.hunters = Hunters(self.store, self.fetcher, config.root / "config" / "commerce-keys.json")
        self.learning = Learning(self.store)
        self.reports = Reports(self.store, engine)
        self.knowledge = Knowledge()
        self.queue = Queue(self)

    def start(self):
        self.queue.start()

    def stop(self):
        self.queue.stop()

    # -- durum ------------------------------------------------------------------------------
    def status(self) -> dict:
        counts = self.memory.one(
            "SELECT count(*) AS products, sum(score IS NOT NULL) AS scored, sum(status='favori') AS favorites, "
            "sum(score>=70) AS strong, sum(decision='onaya_hazir') AS ready, sum(decision='engelli') AS blocked FROM commerce_products")
        counts = {k: v or 0 for k, v in counts.items()}
        for key, sql in (("offers", "commerce_offers"), ("suppliers", "commerce_suppliers"), ("reports", "commerce_reports"),
                         ("sales", "commerce_sales"), ("trends", "commerce_trends")):
            counts[key] = self.memory.one(f"SELECT count(*) AS n FROM {sql}")["n"]
        usd = self.store.params.fx("USD")
        book = self.store.book.overview()
        return {"counts": counts, "queue": self.queue.status(), "network": self.fetcher.enabled,
                "browser": {"enabled": self.browser.enabled, "available": self.browser.available()},
                "consented": sum(s["consent"] for s in book), "reachable": sum(s["status"] == "erisilebilir" for s in book),
                "sources": len(book), "usd_try": usd and {k: usd[k] for k in ("value", "source", "valid_from")},
                "purchasing": "kapalı (satın alma, ödeme ve mesaj aracı yoktur)"}

    def engines(self) -> list[dict]:
        last = {r["engine"]: r for r in self.memory.query(
            "SELECT engine, detail, max(created_at) AS at FROM commerce_log GROUP BY engine")}
        s = self.status()
        count = s["counts"]
        waiting = {
            "China Hunter": not (s["network"] and self.store.book.usable("cn")) and "kaynak izni bekliyor; dosyadan içe aktarma çalışır",
            "Turkey Hunter": not (s["network"] and self.store.book.usable("tr")) and "kaynak izni bekliyor; dosyadan içe aktarma çalışır",
            "Product Hunter": not (s["network"] and self.store.book.usable()) and "kaynak izni bekliyor",
            "Trend Hunter": not count["trends"] and "trend verisi yok", "Profit Calculator": not s["usd_try"] and "USD kuru girilmedi",
            "Supplier Intelligence": not count["suppliers"] and "tedarikçi kaydı yok", "Learning Engine": not count["sales"] and "gerçek satış kaydı yok",
        }
        return [{"name": n, "description": d, "state": "bekliyor" if waiting.get(n) else "hazir", "note": waiting.get(n) or "",
                 "last_at": last.get(n, {}).get("at"), "last": last.get(n, {}).get("detail", "")} for n, d in ENGINES]

    # -- hesaplayıcılar ----------------------------------------------------------------------
    def calculate(self, data: dict) -> dict:
        """Panelin kârlılık/gümrük hesaplayıcısı. Oranlar parametre tablosundan gelir, yalnızca bu hesap için ezilebilir."""
        scopes = [data.get("gtip") or "", data.get("category") or "", data.get("marketplace") or ""]
        rates, rows = self.store.rates(scopes)
        for key, value in (data.get("rates") or {}).items():
            if key not in rates:
                raise ValueError(f"Bilinmeyen oran: {key}")
            value = float(value)
            if key in RATES and not 0 <= value < 3:
                raise ValueError("Oran ondalık yazılmalı (ör. yüzde 20 = 0,20)")
            rates[key] = value
        currency = (data.get("currency") or "USD").upper()
        fx, usd = self.store.params.fx(currency), self.store.params.fx("USD")
        weight = data.get("weight_kg")
        dims = parsers.dimensions(f"{data['dims_cm']} cm") if data.get("dims_cm") else None
        if dims:
            a, b, c = (float(x) for x in dims.split("x"))
            weight = max(weight or 0, a * b * c / 6000)
        inp = {"unit_cost": data.get("unit_cost"), "currency": currency, "fx": fx and fx["value"], "usd_try": usd and usd["value"],
               "qty": data.get("qty") or 1, "sale_price": data.get("sale_price"), "weight_kg": weight, "rates": rates,
               "origin": data.get("origin") or "cn"}
        overridden = set(data.get("rates") or {})
        used = [{"key": k, "label": PARAM_LABELS[k], "value": rates[k], "status": "hesaba özel" if k in overridden else r and r["status"],
                 "source": "bu hesap için girildi" if k in overridden else r and r["source"], "url": None if k in overridden or not r else r["url"],
                 "valid_from": None if k in overridden or not r else r["valid_from"]} for k, r in rows.items()]
        return {"scenarios": profit.scenarios(inp, self.store.multipliers()), "rates": used, "chargeable_kg": weight,
                "fx": fx and {k: fx[k] for k in ("value", "source", "valid_from")}, "disclaimer": DISCLAIMER}

    def customs(self, data: dict) -> dict:
        """Customs Intelligence: varış maliyeti. Satış fiyatı gerekmez."""
        result = self.calculate(data | {"sale_price": data.get("sale_price") or 1.0, "origin": "cn"})
        case = result["scenarios"]["normal"]
        if not case["complete"]:
            return {"complete": False, "missing": case["missing"], "rates": result["rates"]}
        qty, keys = max(1, int(data.get("qty") or 1)), ("purchase", "china_inland", "intl_freight", "insurance", "customs_duty", "additional_duty",
                                                        "kkdf", "broker_fee")
        lines = [x for x in case["lines"] if x["key"] in keys]
        duty = [r for r in result["rates"] if r["key"] in ("customs_duty", "additional_duty", "kkdf", "vat_import")]
        vat = case["vat_accounting"]["import_vat"]
        return {"complete": True, "missing": [], "lines": lines, "cif": case["cif"], "landed": case["landed_cost"], "import_vat": vat,
                "cash_per_unit": case["landed_cost"] + vat, "cash_total": (case["landed_cost"] + vat) * qty, "qty": qty, "duty_rates": duty,
                "verified": all(r["status"] in ("dogrulandi", "hesaba özel") for r in duty), "fx": result["fx"],
                "hs_candidate": BY_ID.get(data.get("category") or "", {}).get("hs_candidate"), "disclaimer": DISCLAIMER}

    @staticmethod
    def stock_plan(daily_sales: float, lead_days: int, safety_days: int = 14, stock: int = 0, cover_days: int = 45) -> dict:
        if not 0 < daily_sales < 1e6 or not 0 <= lead_days <= 365 or not 0 <= safety_days <= 365 or stock < 0 or not 0 < cover_days <= 365:
            raise ValueError("Stok girdilerini kontrol edin")
        safety = daily_sales * safety_days
        point = daily_sales * lead_days + safety
        return {"safety_stock": round(safety), "reorder_point": round(point), "days_left": round(stock / daily_sales, 1),
                "order_now": stock <= point, "order_qty": max(0, round(daily_sales * (lead_days + cover_days) + safety - stock))}

    def supplier(self, supplier_id: int) -> dict:
        """Supplier Intelligence: doğrulanan ve eksik kanıtları ayrı gösterir."""
        s = self.memory.one("SELECT * FROM commerce_suppliers WHERE id=?", (supplier_id,))
        if not s:
            raise KeyError("Tedarikçi bulunamadı")
        good, warn, missing = [], [], []
        for key, label, ok in (("verified", "Platform doğrulaması", lambda v: v == 1), ("years", "Faaliyet süresi (yıl)", lambda v: v >= 3),
                               ("rating", "Puan (5 üzerinden)", lambda v: v >= 4.3), ("response_rate", "Yanıt oranı", lambda v: v >= 0.8),
                               ("trade_assurance", "Platform ödeme güvencesi", lambda v: v == 1), ("transactions", "İşlem sayısı", lambda v: v >= 20)):
            if s[key] is None:
                missing.append(label)
            else:
                shown = ("var" if s[key] else "yok") if key in ("verified", "trade_assurance") else pct(s[key]) if key == "response_rate" else f"{s[key]:g}"
                (good if ok(s[key]) else warn).append(f"{label}: {shown}")
        verdict = "Karar verilemez: yeterli kanıt yok" if s["score"] is None else \
            "Kayıtlı kanıtlar olumlu; numune ve belge kontrolü yine de gerekir" if s["score"] >= 0.7 and not warn else \
            "Dikkatli ilerleyin: zayıf veya eksik kanıt var" if s["score"] >= 0.4 else "Riskli: kanıtlar zayıf"
        history = self.memory.query("SELECT snapshot, observed_at FROM commerce_supplier_history WHERE supplier_id=? ORDER BY id DESC LIMIT 30", (supplier_id,))
        offers = self.memory.query("SELECT id, product_id, title, price, price_max, currency, moq, url FROM commerce_offers WHERE supplier_id=? "
                                   "ORDER BY last_seen DESC LIMIT 50", (supplier_id,))
        return s | {"good": good, "warnings": warn, "missing": missing, "verdict": verdict, "history": history, "offers": offers,
                    "source_name": SOURCES[s["source"]].name}

    # -- araştırma başlatma --------------------------------------------------------------------
    def research(self, categories: list[str], keywords: list[str] | None = None, source: str | None = None, query: dict | None = None,
                 created_by: str = "user", keyword_en: str = "") -> dict:
        """Uzun araştırmayı kuyruğa böler. Kaynak hazır değilse nedenini söyler, veri uydurmaz."""
        for c in categories:
            if c not in BY_ID:
                raise ValueError(f"Bilinmeyen kategori: {c}")
        problem = self.blocked_reason(source)
        if problem:
            return {"task_id": None, "problem": problem}
        if keywords and keyword_en.strip():
            self.store.set_setting("sozluk", self.store.setting("sozluk", {}) | {k: {"en": keyword_en.strip()[:80]} for k in keywords})
        skipped = [s.name for s in self.store.book.usable("cn") if (not source or s.id == source or SOURCES[source].side != "cn")
                   and any(self.hunters.query_text(s.id, k) is None for k in keywords or [])]
        note = f"İngilizce karşılığı bilinmediği için atlanan kaynaklar: {', '.join(skipped)}" if skipped else None
        name = ", ".join(keywords or [BY_ID[c]["name"] for c in categories[:4]]) + ("…" if len(categories) > 4 and not keywords else "")
        args = {"categories": categories, "query": query or {}} | ({"keywords": keywords} if keywords else {}) | ({"source": source} if source else {})
        task = self.queue.add("discover", f"Keşif: {name}", args, 3, created_by)
        return {"task_id": task, "problem": None if task else "Aynı araştırma zaten kuyrukta", "note": note}

    def blocked_reason(self, source: str | None = None) -> str | None:
        if not self.fetcher.enabled:
            return ("E-ticaret araştırma erişimi kapalı. Yönetici PowerShell'de UPDATE.ps1 -CommerceNetwork ile veya kurulumda açılır; "
                    "sonra Commerce AI > Veri kaynakları ekranından kaynak izni verilir.")
        if source:
            s = SOURCES[source]
            if s.access == "elle":
                return f"{s.name} yalnızca dosyadan içe aktarılır."
            if not self.store.book.state(source)["consent"]:
                return f"{s.name} için izin verilmemiş (Commerce AI > Veri kaynakları)."
        elif not self.store.book.usable():
            return "İzin verilmiş arama kaynağı yok (Commerce AI > Veri kaynakları)."
        return None

    # -- sohbet ----------------------------------------------------------------------------------
    def answer(self, text: str, conversation_id: int | None = None) -> dict | None:
        """Ticaret komutunu çalıştırır, sonucu rapor olarak saklar. Komut değilse None döner."""
        found = intents.parse(text)
        if not found:
            return None
        intent, args = found
        try:
            product = self._resolve(args, conversation_id)
            content, title = getattr(self, "_do_" + intent)(args, product)
        except (KeyError, ValueError) as exc:
            return {"intent": intent, "arguments": args, "status": "error", "text": f"İşlem yapılamadı: {str(exc).strip(chr(39))}", "report_id": None}
        except FetchBlocked as exc:
            return {"intent": intent, "arguments": args, "status": "error", "text": f"Kaynağa erişilemedi: {exc}", "report_id": None}
        if product and conversation_id:
            self.store.set_setting(f"ctx.{conversation_id}", {"product_id": product})
        report_id = None
        if title:
            report_id = self.reports.save(f"komut:{intent}:{time.time_ns()}", title, content, {"command": text[:300], "arguments": args})["id"]
            content += f"\n\nRapor #{report_id} kaydedildi (Commerce AI > Günlük raporlar)."
        return {"intent": intent, "arguments": args, "status": "done", "text": content, "report_id": report_id}

    def _resolve(self, args: dict, conversation_id: int | None) -> int | None:
        if args.get("product_id"):
            return self.store.product(args["product_id"])["id"]
        if args.get("url"):
            url = args["url"]
            known = self.memory.one("SELECT product_id FROM commerce_offers WHERE url=? AND product_id IS NOT NULL", (url,))
            if known:
                return known["product_id"]
            source = source_for(url)
            if not source:
                raise ValueError("Bu bağlantı desteklenen kaynaklardan birine ait değil")
            problem = self.blocked_reason(source)
            if problem:
                raise ValueError(problem)
            return self._fetch_now(url)
        if args.get("keyword"):
            rows = self.store.products(q=args["keyword"], limit=1)
            return rows[0]["id"] if rows else None
        ctx = self.store.setting(f"ctx.{conversation_id}") if conversation_id else None
        if ctx and self.memory.one("SELECT 1 AS x FROM commerce_products WHERE id=?", (ctx["product_id"],)):
            return ctx["product_id"]
        return None

    def _fetch_now(self, url: str) -> int:
        task_id = self.queue.add("url", f"Bağlantı: {url[:120]}", {"url": url}, 1)
        if task_id is None:
            raise ValueError("Bu bağlantı zaten sırada; birazdan yeniden deneyin")
        if self.queue.status()["worker_alive"]:
            end = time.time() + 45
            while time.time() < end and self.queue.get(task_id)["status"] in ("queued", "running"):
                time.sleep(0.2)
        else:
            self.queue.run(task_id)
        task = self.queue.get(task_id)
        if task["status"] != "done":
            raise ValueError(task["error"] or f"Bağlantı görevi #{task_id} kuyrukta; tamamlanınca yeniden sorun")
        return task["result"]["products"][0]

    def _head(self, pid: int) -> tuple[dict, dict]:
        p = self.store.product(pid)
        return p, self.store.analyze(pid)

    def _do_discover(self, args, product):
        count = args.get("count") or 100
        if args.get("category"):
            categories = [args["category"]]
        else:
            start = self.store.setting("category_index", 0)
            n = max(1, min(len(CATEGORIES), -(-count // 20)))  # 100 ürün için 5 kategori
            categories = [CATEGORIES[(start + i) % len(CATEGORIES)]["id"] for i in range(n)]
        query = {k: args[k] for k in ("count", "min_margin") if k in args}
        started = self.research(categories, [args["keyword"]] if args.get("keyword") else None, args.get("source"), query)
        if started["task_id"]:
            parts = [f"Araştırmayı başlattım (görev #{started['task_id']}): {', '.join(BY_ID[c]['name'] for c in categories)}. Kaynakların hız "
                     "sınırına uyduğu için küçük aramalara bölündü; bitince ayrıca kaynaklı rapor oluşur (Görev merkezi)." + (f" {started['note']}." if started["note"] else "")]
        else:
            parts = [f"Yeni araştırma başlatılamadı: {started['problem']}"]
        rows = self.store.products(category=args.get("category", ""), min_margin=args.get("min_margin"), origin_source=args.get("source") or "",
                                   q=args.get("keyword", ""), limit=count)
        rows = [r for r in rows if (r["net_profit"] or 0) > 0 and r["decision"] != "engelli"]
        parts.append(f"Kayıtlı verilerde ölçüte uyan {len(rows)} kârlı görünen ürün var" + (":\n" + "\n".join(
            line(i, p) for i, p in enumerate(rows[:10], 1)) if rows else ". Uydurma liste vermiyorum."))
        parts.append(DISCLAIMER)
        return "\n\n".join(parts), "Ürün keşfi"

    def _do_list(self, args, product):
        self.store.reanalyze_stale()
        rows = [r for r in self.store.products(category=args.get("category", ""), min_margin=args.get("min_margin"), q=args.get("keyword", ""),
                                               origin_source=args.get("source") or "", limit=args.get("count") or 100) if r["score"] is not None]
        what = (f"tahmini marjı en az {pct(args['min_margin'])} olan " if "min_margin" in args else "") + "ürün"
        if not rows:
            return f"Kayıtlı verilerde {what} yok. Yeni ürün için araştırma başlatın veya teklif dosyası içe aktarın.", None
        return f"{len(rows)} {what}:\n" + "\n".join(line(i, p) for i, p in enumerate(rows[:20], 1)) + \
            ("\n…tam liste Commerce AI ekranında ve Excel'de." if len(rows) > 20 else "") + "\n\n" + DISCLAIMER, "Ürün listesi"

    def _do_capital(self, args, product):
        self.store.reanalyze_stale()
        plan = self.store.capital_plan(args["budget"])
        parts = [f"Sermaye: {tl(plan['budget'])}. {tl(plan['reserve'])} yedek (reklam, iade, ikinci sipariş) ayırdım."]
        if plan["picks"]:
            parts.append("İlk parti için sığan öneriler:\n" + "\n".join(line(i, p) for i, p in enumerate(plan["picks"], 1)))
            parts.append(f"Toplam ilk parti: {tl(plan['spend'])}; kalan: {tl(plan['left'] + plan['reserve'])}. Bu bir satın alma emri değildir; "
                         "önce numune, GTİP ve belge kontrolü yapın.")
        else:
            parts.append("Bu bütçeye uyan, kârlı ve verisi yeterli kayıtlı ürün yok; tahminî bir ürün adı uydurmuyorum. "
                         + (self.blocked_reason() or "Kategori araştırması başlatabilirsiniz (ör. \"Otomobil aksesuarlarını araştır\")."))
            if plan["nearest"]:
                parts.append("En düşük sermayeli kayıtlar:\n" + "\n".join(line(i, p) for i, p in enumerate(plan["nearest"], 1)))
        return "\n\n".join(parts + [DISCLAIMER]), "Sermaye planı"

    def _do_sourcing(self, args, product):
        if product:
            p, a = self._head(product)
            s = a["sourcing"]
            if not s:
                return (f"#{product} {p['title']}: karşılaştırma için hem Çin maliyeti hem Türkiye toptan fiyatı ve satış fiyatı gerekli. "
                        f"Eksikler: {', '.join(a['missing'][:8])}."), None
            better = "Çin'den ithalat" if s["better"] == "cn" else "Türkiye'den toptan alım"
            return (f"#{product} {p['title']}\nBirim net kâr — Çin: {tl(s['cn_profit'])}, Türkiye toptan: {tl(s['tr_profit'])}\n"
                    f"İlk sermaye — Çin: {tl(s['cn_capital'])}, Türkiye: {tl(s['tr_capital'])}\nBirim kâra göre {better} önde. Teslim süresi, MOQ ve "
                    f"iade kolaylığı yurt içi alım lehine ayrıca değerlendirilmelidir.\n\n{DISCLAIMER}"), "Çin / Türkiye karşılaştırması"
        rows = [r for r in self.store.products(limit=500) if r["sourcing"]]
        rule = "\n".join("- " + r["text"] for r in self.knowledge.search("yurt içi toptancı ithalat karşılaştırma teslim süresi birim kâr", 2))
        if not rows:
            return ("Genel tek bir cevap yok; ürüne göre değişir. Her iki tarafın teklifi kayıtlı ürün bulunmadığı için sayısal karşılaştırma "
                    f"yapamıyorum.\n{rule}\nTürkiye toptan fiyatını ürün sayfasına veya dosyaya (taraf: toptan) ekleyince hesaplarım."), None
        cn = sum(r["sourcing"]["better"] == "cn" for r in rows)
        gap = statistics.median(r["sourcing"]["cn_profit"] - r["sourcing"]["tr_profit"] for r in rows)
        return (f"İki tarafın teklifi de olan {len(rows)} üründe: {cn} üründe Çin, {len(rows) - cn} üründe Türkiye toptan daha kârlı. "
                f"Medyan birim kâr farkı {tl(gap)} (artı değer Çin lehine).\n{rule}\n\n{DISCLAIMER}"), "Çin / Türkiye karşılaştırması"

    def _do_low_competition(self, args, product):
        source = args.get("source")
        words = {r["keyword"] for r in self.memory.query("SELECT DISTINCT keyword FROM commerce_offers WHERE source=?", (source,))} if source else None
        rows = [r for r in self.store.products(category=args.get("category", ""), limit=500) if r["competition"] is not None
                and (words is None or r["keyword"] in words)]
        rows.sort(key=lambda r: -r["competition"])
        if not rows:
            return ("Rekabet ölçülebilen kayıt yok" + (f" ({SOURCES[source].name})" if source else "") + ". Ölçüm için en az 3 Türkiye ilanı gerekir. "
                    + (self.blocked_reason(source) or "Önce bir kategori araştırması başlatın.")), None
        return ("Rekabeti görece düşük ürünler (taranan ilan örneklemine göre, pazarın tamamı değildir):\n" + "\n".join(
            f"{i}. #{r['id']} {r['title'][:80]} — rekabet avantajı {r['competition'] * 100:.0f}/100, satıcı {r['competitors']}, yorum "
            f"{r['reviews'] if r['reviews'] is not None else '—'}, marj {pct(r['margin'])}" for i, r in enumerate(rows[:15], 1))
            + "\n\nAz rakip talep yokluğu da olabilir; talep göstergesini birlikte inceleyin."), "Düşük rekabetli ürünler"

    def _do_customs(self, args, product):
        if not product:
            return ASK_PRODUCT, None
        p, a = self._head(product)
        case = a["scenarios"]["normal"]
        if not case["complete"]:
            names = {"unit_cost": "alış fiyatı", "fx": "döviz kuru", "usd_try": "USD kuru", "sale_price": "Türkiye satış fiyatı", "weight_kg": "ağırlık"}
            return f"#{product} {p['title']}: gümrük maliyeti hesaplanamadı. Eksik: {', '.join(names.get(m, m) for m in case['missing'])}.", None
        rows = {x["key"]: x for x in case["lines"]}
        rates = {k: self.store.params.get(k, [a["gtip"], p["category"]]) for k in ("customs_duty", "additional_duty", "kkdf", "vat_import")}
        body = "\n".join(f"- {rows[k]['label']}: {rows[k]['net']:.2f} TL" for k in ("purchase", "china_inland", "intl_freight", "insurance", "customs_duty",
                                                                                "additional_duty", "kkdf", "broker_fee"))
        sources = "\n".join(f"- {PARAM_LABELS[k]}: {pct(r['value'])} — {r['source']} ({STATUS_WORD[r['status']]}, {r['valid_from']}){' ' + r['url'] if r['url'] else ''}"
                            for k, r in rates.items() if r)
        return (f"#{product} {p['title']} — birim ithalat maliyeti ({a['qty']} adet üzerinden)\n{body}\n- Varış maliyeti (KDV hariç): "
                f"{case['landed_cost']:.2f} TL\n- Gümrükte peşin ödenen KDV: {case['vat_accounting']['import_vat']:.2f} TL (indirilebilir, nakit bağlar)\n\n"
                f"GTİP: {a['gtip'] or 'girilmedi'}; aday HS: {a['hs_candidate'] or '—'}. Kullanılan oranlar:\n{sources}\n\n"
                "'Varsayım' durumundaki oranlar GTİP'e göre gümrük müşavirinden doğrulanmadan kullanılamaz. " + DISCLAIMER), "Gümrük maliyeti"

    def _do_supplier(self, args, product):
        if not product:
            return ASK_PRODUCT.replace("Hangi ürün?", "Hangi tedarikçi? Tedarikçi, ürün kaydından bulunur."), None
        row = self.memory.one("SELECT supplier_id FROM commerce_offers WHERE product_id=? AND supplier_id IS NOT NULL ORDER BY last_seen DESC LIMIT 1", (product,))
        if not row:
            return f"#{product} için kayıtlı tedarikçi yok; güvenilirlik değerlendirmesi yapılamaz.", None
        s = self.supplier(row["supplier_id"])
        return (f"{s['name']} ({s['source_name']})\nDeğerlendirme: {s['verdict']}\nOlumlu: {'; '.join(s['good']) or '—'}\nUyarı: {'; '.join(s['warnings']) or '—'}\n"
                f"Eksik bilgi: {', '.join(s['missing']) or '—'}\nKaynak: {s['url'] or 'profil bağlantısı yok'}\n\nPlatform beyanları bağımsız doğrulama değildir; "
                "ruhsat, numune ve platform içi ödeme güvencesi olmadan ödeme yapmayın."), "Tedarikçi değerlendirmesi"

    def _do_competitors(self, args, product):
        if not product:
            return ASK_PRODUCT, None
        p, m = self.store.product(product), self.store.market(self.store.product(product))
        if not m["rows"]:
            return f"#{product} {p['title']}: kayıtlı Türkiye ilanı yok. {self.blocked_reason() or 'Türkiye pazaryeri araması başlatın.'}", None
        rows = sorted(m["rows"], key=lambda r: -(r["review_count"] or 0))
        return (f"#{product} {p['title']} — {m['n']} karşılaştırılabilir ilan ({m['basis']})\nMedyan {tl(m['median'])}, aralık {tl(m['low'])}–{tl(m['high'])}, "
                f"görülen satıcı {m['sellers']}\n" + "\n".join(
                    f"{i}. {r['seller'] or 'satıcı bilinmiyor'} · {SOURCES[r['source']].name} · {r['price']:.2f} TL · yorum "
                    f"{r['review_count'] if r['review_count'] is not None else '—'} · puan {r['rating'] or '—'}\n   {r['title'][:80]}"
                    + (f"\n   {r['url']}" if r["url"].startswith("http") else "") for i, r in enumerate(rows[:10], 1))
                + "\n\nTaranan ilanlar örneklemdir; pazardaki bütün satıcılar değildir."), "Rakip analizi"

    def _do_profit(self, args, product):
        if not product:
            return ASK_PRODUCT, None
        p, a = self._head(product)
        n = a["scenarios"]["normal"]
        if not n["complete"]:
            return f"#{product} {p['title']}: kârlılık hesaplanamadı. Eksik alanlar: {', '.join(a['missing'][:10])}.", None
        cases = "\n".join(f"- {SCENARIO_TR[s]}: birim kâr {tl(a['scenarios'][s]['net_profit'])}, marj {pct(a['scenarios'][s]['margin'])}, başabaş "
                          f"{tl(a['scenarios'][s]['break_even_price'])}" for s in profit.SCENARIOS)
        return (f"#{product} {p['title']}\nPuan {a['score']['score']}/100 ({a['score']['band']}), veri güvenilirliği {a['reliability']['score']:.0f}/100\n"
                f"Karar: {a['decision']['text']}\nSatış {tl(n['sale_price'])} (KDV dahil), {a['qty']} adet ilk parti\n{cases}\n"
                f"İlk sermaye: {tl(n['cash_flow']['upfront_total'])} · kâra geçiş için en az parti: "
                f"{str(a['min_qty']) + ' adet' if a['min_qty'] else 'bu fiyatla hiçbir adette kâr yok'}\nVarsayıma dayanan kalemler: {', '.join(PARAM_LABELS[k] for k in a['assumptions']) or 'yok'}\n"
                f"Eksik: {', '.join(a['missing'][:8]) or 'yok'}\n\n{DISCLAIMER}"), "Kârlılık analizi"

    _do_url = _do_profit

    def _do_risk(self, args, product):
        if not product:
            return ASK_PRODUCT, None
        p, a = self._head(product)
        items = "\n".join(f"- [{x['level']}] {x['text']}" for x in a["risk"]["items"]) or "- Kural taramasında belirgin risk bulunmadı"
        return f"#{product} {p['title']}\nRisk düzeyi: {a['risk']['level']}\n{items}\nKarar: {a['decision']['text']}\n\n{a['risk']['note']}", "Risk değerlendirmesi"

    def _do_demand(self, args, product):
        if not product:
            return ASK_PRODUCT, None
        p, a = self._head(product)
        f = {x["key"]: x for x in a["fields"]}
        return (f"#{product} {p['title']} — talep göstergeleri\n" + "\n".join(
            f"- {f[k]['label']}: {f[k]['value'] if f[k]['value'] is not None else 'eksik'}" + (f" ({KIND_TR[f[k]['kind']]}; {f[k]['source']})" if f[k]["value"] is not None else "")
            for k in ("reviews", "rating", "site_sold", "est_sales", "real_sales", "demand"))
            + "\n\nTahmini satış gerçek satış değildir; en az birkaç haftalık gözlem gerekir."), "Talep analizi"

    def _do_trend(self, args, product):
        rows = self.memory.query("SELECT term, source, max(value) AS value, max(observed_at) AS at FROM commerce_trends WHERE observed_at>? "
                                 "GROUP BY term, source ORDER BY at DESC, value DESC LIMIT 20", (time.time() - 7 * 86400,))
        if not rows:
            return "Son 7 günde kayıtlı trend verisi yok. Google Trends iznini açın veya TikTok/Pinterest CSV dosyasını içe aktarın.", None
        return "Son 7 günün yükselen terimleri:\n" + "\n".join(f"- {r['term']} ({SOURCES[r['source']].name}, {r['value'] if r['value'] is not None else '—'})" for r in rows) + \
            "\n\nTrend terimi ürün talebi kanıtı değildir.", "Trend radarı"

    def _do_daily_report(self, args, product):
        return self.reports.daily(comment=False)["content"], None

    def _do_weekly_report(self, args, product):
        return self.reports.weekly()["content"], None

    def _do_compare(self, args, product):
        self.store.reanalyze_stale()
        r = self.reports.compare(args["days"])
        return r["content"], "Dönem karşılaştırması" if r["day"] else None

    def _do_learn(self, args, product):
        r = self.learning.learn()
        e = r["errors"]
        text = [f"{len(r['drafts'])} yeni taslak ders çıkardım."] + [f"- {d['name']}: {d['lesson']}" for d in r["drafts"]]
        text.append(f"Gerçek satışla eşleşen tahmin: {e['n']}" + (f", ortalama mutlak marj hatası {e['mean_abs_error'] * 100:.1f} puan." if e["n"] else
                    ". Satış sonucu girdikçe tahmin hatasını ölçebilirim."))
        text.append("Dersler Öğrenme merkezinde test edilip sizin tarafınızdan etkinleştirilmeden puanlamayı değiştirmez.")
        return "\n".join(text), "Öğrenme değerlendirmesi"

    def _do_sources(self, args, product):
        return "Veri kaynakları:\n" + "\n".join(
            f"- {s['name']}: {'izinli' if s['consent'] else 'izin yok' if s['access'] != 'elle' else 'dosya'} · {s['status_text']} · {s['offers']} teklif"
            for s in self.store.book.overview()) + ("" if self.fetcher.enabled else "\n\nAraştırma ağ erişimi yapılandırmada kapalı."), None

    # -- modelin aracı -----------------------------------------------------------------------------
    def tool(self, args: dict) -> str:
        """Tek 'eticaret' aracı: önce komut, sonra bilgi tabanı."""
        request = str(args.get("istek", "")).strip()[:500]
        if not request:
            raise ValueError("istek gerekli")
        result = self.answer(request)
        if result:
            return result["text"]
        rows = self.knowledge.search(request, 3)
        return "\n".join(f"- {r['text']} (kaynak: {r['title']})" for r in rows) or "Kayıt bulunamadı"

    def source_report(self) -> str:
        rows = ["| Kaynak | Yöntem | İzin | Son durum | HTTP | Son deneme | Son başarı |", "|---|---|---|---|---|---|---|"]

        def when(t):
            return time.strftime("%d.%m.%Y %H:%M", time.localtime(t)) if t else "—"
        for s in self.store.book.overview():
            rows.append(f"| {s['name']} | {s['access']} | {'var' if s['consent'] else 'yok'} | {STATUS_TR.get(s['status'], s['status'])} {s['detail']} | "
                        f"{s['http_code'] or '—'} | {when(s['last_try'])} | {when(s['last_ok'])} |")
        return "\n".join(rows)

    def risk(self, text: str, category: str = "") -> dict:
        return assess([text], category)


__all__ = ["Commerce", "ENGINES"]
