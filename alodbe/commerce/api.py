"""Commerce AI panel API'si (/api/commerce/*). Satın alma, sipariş, ödeme veya mesaj uç noktası yoktur."""
from __future__ import annotations

import time
from typing import Literal

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from . import parsers
from .params import LABELS
from .service import CATEGORIES, EDITABLE, SEEDS
from .sources import SOURCES

MAX_FILE, MAX_IMAGE = 5 * 1024 * 1024, 8 * 1024 * 1024


class ConsentIn(BaseModel):
    consent: bool = Field(strict=True)


class SwitchIn(BaseModel):
    paused: bool | None = None
    autonomous: bool | None = None


class ResearchIn(BaseModel):
    categories: list[str] = Field(default=[], max_length=20)
    keyword: str = Field(default="", max_length=80)
    keyword_en: str = Field(default="", max_length=80)
    source: str | None = None
    min_margin: float | None = Field(default=None, ge=0, le=1)


class UrlIn(BaseModel):
    url: str = Field(min_length=10, max_length=1000, pattern=r"^https?://")
    product_id: int | None = None


class OfferIn(BaseModel):
    side: Literal["cn", "tr", "tr_toptan"]
    source: str = "dosya"
    title: str = Field(min_length=2, max_length=300)
    price: float = Field(gt=0, lt=1e8)
    price_max: float | None = Field(default=None, gt=0, lt=1e8)
    currency: Literal["USD", "CNY", "EUR", "TRY"]
    url: str = Field(default="", max_length=1000, pattern=r"^(https?://.*)?$")
    seller: str = Field(default="", max_length=120)
    moq: int | None = Field(default=None, ge=1)
    weight_g: float | None = Field(default=None, gt=0, lt=1e6)
    dims: str = Field(default="", max_length=60)
    review_count: int | None = Field(default=None, ge=0)
    rating: float | None = Field(default=None, ge=0, le=5)
    keyword: str = Field(default="", max_length=80)
    category: str = Field(default="", max_length=40)
    product_id: int | None = None


class FieldIn(BaseModel):
    key: str
    value: str = Field(min_length=1, max_length=300)
    source: str = Field(min_length=2, max_length=300)
    kind: Literal["gercek", "tahmin", "varsayim"] = "gercek"


class FeedbackIn(BaseModel):
    kind: Literal["favori", "reddet", "aday", "basarili", "basarisiz"]
    reason: str = Field(default="", max_length=300)


class SaleIn(BaseModel):
    period_start: str = Field(pattern=r"^\d{4}-\d\d-\d\d$")
    period_end: str = Field(pattern=r"^\d{4}-\d\d-\d\d$")
    units: int = Field(ge=1)
    returned_units: int = Field(default=0, ge=0)
    net_revenue: float = Field(gt=0)
    net_profit: float
    note: str = Field(default="", max_length=300)


class ParamIn(BaseModel):
    key: str
    value: float
    source: str = Field(min_length=2, max_length=300)
    scope: str = Field(default="", max_length=80)
    status: Literal["varsayim", "kaynakli", "dogrulandi"] = "dogrulandi"
    url: str | None = Field(default=None, max_length=1000, pattern=r"^https?://")
    note: str = Field(default="", max_length=500)
    valid_from: str | None = None
    valid_to: str | None = None


class CalcIn(BaseModel):
    unit_cost: float | None = Field(default=None, gt=0)
    currency: Literal["USD", "CNY", "EUR", "TRY"] = "USD"
    qty: int = Field(default=1, ge=1, le=10_000_000)
    sale_price: float | None = Field(default=None, gt=0)
    weight_kg: float | None = Field(default=None, gt=0)
    dims_cm: str = Field(default="", max_length=60)
    category: str = ""
    gtip: str = Field(default="", max_length=20)
    marketplace: str = ""
    origin: Literal["cn", "tr"] = "cn"
    rates: dict[str, float] = {}


class StockIn(BaseModel):
    daily_sales: float
    lead_days: int
    safety_days: int = 14
    stock: int = 0
    cover_days: int = 45


class SupplierIn(BaseModel):
    source: str = "dosya"
    name: str = Field(min_length=2, max_length=120)
    url: str | None = Field(default=None, max_length=1000, pattern=r"^https?://")
    country: str | None = Field(default=None, max_length=60)
    years: float | None = Field(default=None, ge=0, le=200)
    verified: bool | None = None
    rating: float | None = Field(default=None, ge=0, le=5)
    response_rate: float | None = Field(default=None, ge=0, le=1)
    trade_assurance: bool | None = None
    transactions: int | None = Field(default=None, ge=0)


def router(core, guarded) -> APIRouter:
    c = core.commerce
    store, queue = c.store, c.queue
    r = APIRouter(prefix="/api/commerce")

    async def body(request: Request, limit: int) -> bytes:
        data = bytearray()
        async for chunk in request.stream():
            data += chunk
            if len(data) > limit:
                raise HTTPException(413, f"Dosya en fazla {limit // 1024 // 1024} MB olabilir")
        if not data:
            raise HTTPException(400, "Dosya boş")
        return bytes(data)

    @r.get("/status")
    def status():
        return c.status() | {"engines": c.engines(), "ram": {k: core.guardian.resources()[k] for k in ("system_ram_percent", "system_ok")}}

    @r.get("/meta")
    def meta():
        return {"categories": [{"id": x["id"], "name": x["name"], "hs": x.get("hs_candidate"), "seeds": [s["tr"] for s in x["seeds"]]} for x in CATEGORIES],
                "editable": list(EDITABLE), "params": LABELS,
                "sources": [{"id": s.id, "name": s.name, "side": s.side, "search": bool(s.search_url or s.access == "api")} for s in SOURCES.values()]}

    # -- kaynaklar
    @r.get("/sources")
    def sources():
        return {"network": c.fetcher.enabled, "rows": store.book.overview()}

    @r.post("/sources/{source_id}/consent")
    def consent(source_id: str, data: ConsentIn):
        return guarded(store.book.set_consent, source_id, data.consent)

    # -- ürünler
    @r.get("/products")
    def products(category: str = "", status: str = "", min_margin: float | None = None, max_capital: float | None = None,
                 min_score: float | None = None, min_reliability: float | None = None, risk: str = "", q: str = "", sort: str = "score",
                 limit: int = 100, source: str = ""):
        return guarded(store.products, category, status, min_margin, max_capital, min_score, min_reliability, risk, q, sort, limit,
                       False, source)

    @r.get("/export.xlsx")
    def export(category: str = "", status: str = "", min_margin: float | None = None, max_capital: float | None = None,
               min_score: float | None = None, min_reliability: float | None = None, risk: str = "", q: str = "", sort: str = "score",
               source: str = ""):
        rows = guarded(store.products, category, status, min_margin, max_capital, min_score, min_reliability, risk, q, sort, 500, False, source)
        return Response(c.reports.excel(rows), media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                        headers={"Content-Disposition": f'attachment; filename="alodbe-firsatlar-{time.strftime("%Y%m%d")}.xlsx"'})

    @r.get("/products/{product_id}")
    def product(product_id: int):
        return guarded(store.detail, product_id)

    @r.post("/products/{product_id}/analyze")
    def analyze(product_id: int):
        guarded(store.analyze, product_id)
        return guarded(store.detail, product_id)

    @r.post("/products/{product_id}/fields")
    def fields(product_id: int, data: FieldIn):
        guarded(store.set_field, product_id, data.key, data.value.replace(",", ".") if EDITABLE.get(data.key) in (float, int) else data.value,
                data.source, data.kind)
        return analyze(product_id)

    @r.post("/products/{product_id}/feedback")
    def feedback(product_id: int, data: FeedbackIn):
        guarded(c.learning.feedback, product_id, data.kind, data.reason)
        return {"ok": True}

    @r.post("/products/{product_id}/sales")
    def sale(product_id: int, data: SaleIn):
        result = guarded(c.learning.add_sale, product_id, data.period_start, data.period_end, data.units, data.net_revenue, data.net_profit,
                         data.returned_units, data.note)
        guarded(store.analyze, product_id)
        return result

    @r.get("/compare")
    def compare(ids: str):
        picked = [int(x) for x in ids.split(",") if x.strip().isdigit()][:4]
        if not picked:
            raise HTTPException(400, "En az bir ürün numarası girin")
        return [guarded(store.product, i) for i in picked]

    @r.get("/images/{offer_id}")
    def image(offer_id: int):
        path = store.image_dir / f"{int(offer_id)}.jpg"
        if not path.is_file():
            raise HTTPException(404, "Görsel yok")
        return FileResponse(path, media_type="image/jpeg")

    @r.post("/offers/{offer_id}/image")
    async def upload_image(offer_id: int, request: Request):
        data = await body(request, MAX_IMAGE)
        guarded(store.offer, offer_id)
        return await run_in_threadpool(guarded, c.hunters.store_image, offer_id, data)

    @r.post("/match")
    async def match(request: Request):
        data = await body(request, MAX_IMAGE)
        return await run_in_threadpool(guarded, c.hunters.match_image, data)

    # -- veri girişi ve araştırma
    @r.post("/research")
    def research(data: ResearchIn):
        cats, words = data.categories, None
        if data.keyword.strip():
            words = [data.keyword.strip()]
            cats = cats[:1] or [SEEDS.get(words[0], {}).get("category") or CATEGORIES[0]["id"]]
        if not cats:
            raise HTTPException(400, "Kategori veya anahtar kelime seçin")
        if data.source and data.source not in SOURCES:
            raise HTTPException(400, "Bilinmeyen kaynak")
        return guarded(c.research, cats, words, data.source, {"min_margin": data.min_margin} if data.min_margin is not None else {},
                       "user", data.keyword_en)

    @r.post("/url")
    def url(data: UrlIn):
        from .hunters import source_for
        source = source_for(data.url)
        if not source:
            raise HTTPException(400, "Bu bağlantı desteklenen kaynaklardan birine ait değil")
        problem = c.blocked_reason(source)
        if problem:
            raise HTTPException(400, problem)
        return {"task_id": queue.add("url", f"Bağlantı: {data.url[:120]}", {"url": data.url} | ({"product_id": data.product_id} if data.product_id else {}), 1)}

    @r.post("/offers")
    def offer(data: OfferIn):
        row = data.model_dump() | {"dims_cm": parsers.dimensions(data.dims + " cm") if data.dims else None, "method": "elle",
                                   "seller": data.seller or None}

        def save():
            product_id = data.product_id
            if data.side != "cn" and not product_id and not data.keyword:
                product_id = store.create_product(data.title, data.category)
            saved = store.add_offer(data.side, data.source, row, data.keyword, data.category, product_id)
            if saved["product_id"]:
                store.analyze(saved["product_id"])
            else:
                store.reanalyze_stale()
            return saved
        return guarded(save)

    @r.post("/import")
    async def import_file(request: Request, filename: str, side: Literal["cn", "tr", "tr_toptan"] = "cn", source: str = "dosya",
                          keyword: str = "", category: str = "", product_id: int | None = None):
        data = await body(request, MAX_FILE)
        if source not in SOURCES:
            raise HTTPException(400, "Bilinmeyen kaynak")

        def work():
            result = store.import_rows(parsers.read_rows(filename, data), side, source, keyword[:80], category, product_id)
            store.reanalyze_stale(1000)
            store.log("Product Hunter", f"Dosya: {result['offers']} teklif, {result['error_count']} hatalı satır")
            return result
        return await run_in_threadpool(guarded, work)

    # -- tedarikçi, pazar, trend
    @r.get("/suppliers")
    def suppliers():
        return core.memory.query("SELECT s.*, (SELECT count(*) FROM commerce_offers o WHERE o.supplier_id=s.id) AS offers "
                                 "FROM commerce_suppliers s ORDER BY s.score IS NULL, s.score DESC, s.id DESC LIMIT 300")

    @r.post("/suppliers")
    def save_supplier(data: SupplierIn):
        if data.source not in SOURCES:
            raise HTTPException(400, "Bilinmeyen kaynak")
        info = data.model_dump(exclude={"source", "name"})
        info |= {k: int(info[k]) for k in ("verified", "trade_assurance") if info[k] is not None}
        supplier_id = guarded(store.add_supplier, data.source, data.name, info)
        for row in core.memory.query("SELECT DISTINCT product_id FROM commerce_offers WHERE supplier_id=? AND product_id IS NOT NULL LIMIT 200", (supplier_id,)):
            store.analyze(row["product_id"])
        return guarded(c.supplier, supplier_id)

    @r.get("/suppliers/{supplier_id}")
    def supplier(supplier_id: int):
        return guarded(c.supplier, supplier_id)

    @r.get("/market")
    def market():
        return core.memory.query(
            "SELECT source, keyword, category, count(*) AS n, count(DISTINCT seller) AS sellers, min(price) AS low, avg(price) AS mean, max(price) AS high, "
            "sum(review_count) AS reviews, max(last_seen) AS at FROM commerce_offers WHERE side='tr' AND currency='TRY' "
            "GROUP BY source, keyword ORDER BY at DESC LIMIT 200")

    @r.get("/trends")
    def trends():
        return core.memory.query("SELECT term, source, unit, count(*) AS n, max(value) AS value, max(observed_at) AS at FROM commerce_trends "
                                 "WHERE observed_at>? GROUP BY term, source ORDER BY at DESC, value DESC LIMIT 100", (time.time() - 30 * 86400,))

    # -- hesaplayıcılar
    @r.post("/calc/profit")
    def calc_profit(data: CalcIn):
        return guarded(c.calculate, data.model_dump())

    @r.post("/calc/customs")
    def calc_customs(data: CalcIn):
        return guarded(c.customs, data.model_dump())

    @r.get("/calc/capital")
    def calc_capital(budget: float):
        return guarded(store.capital_plan, budget)

    @r.post("/calc/stock")
    def calc_stock(data: StockIn):
        return guarded(c.stock_plan, **data.model_dump())

    @r.get("/params")
    def params():
        return store.params.current()

    @r.get("/params/{key}/history")
    def params_history(key: str):
        return store.params.history(key)

    @r.post("/params")
    def set_param(data: ParamIn):
        row = guarded(store.params.set, data.key, data.value, data.source, data.scope, data.status, data.url, data.note, data.valid_from, data.valid_to)
        queue.add("analyze", "Parametre değişti: ürünleri yeniden hesapla", priority=2)
        return row

    # -- görevler ve raporlar
    @r.get("/tasks")
    def tasks():
        return {"status": queue.status(), "rows": queue.list(limit=100)}

    @r.post("/tasks/{task_id}/{action}")
    def task_action(task_id: int, action: Literal["pause", "resume", "cancel", "retry"]):
        return guarded(queue.action, task_id, action)

    @r.post("/switch")
    def switch(data: SwitchIn):
        if data.paused is not None:
            queue.set_paused(data.paused)
        if data.autonomous is not None:
            store.set_setting("autonomous", data.autonomous)
            core.memory.guardian_event("commerce_autonomous", "otonom araştırma " + ("açıldı" if data.autonomous else "kapatıldı"))
        return queue.status()

    @r.post("/run/{kind}")
    def run_now(kind: Literal["fx", "trends", "daily_report", "weekly_report", "analyze", "refresh"]):
        source = {"fx": "tcmb", "trends": "google_trends"}.get(kind)
        problem = c.blocked_reason(source) if source else c.blocked_reason() if kind == "refresh" else None
        if problem:
            raise HTTPException(400, problem)
        titles = {"fx": "Kur güncelle", "trends": "Trend güncelle", "daily_report": "Günlük rapor", "weekly_report": "Haftalık analiz",
                  "analyze": "Yeniden hesapla", "refresh": "Fiyat ve rakip yenile"}
        return {"task_id": queue.add(kind, titles[kind], priority=1)}

    @r.get("/reports")
    def reports():
        return c.reports.list()

    @r.get("/reports/compare")
    def report_compare(days: int = 7):
        return c.reports.compare(max(1, min(days, 365)))

    @r.get("/reports/{report_id}")
    def report(report_id: int):
        return guarded(c.reports.get, report_id)

    # -- öğrenme ve bilgi
    @r.get("/learning")
    def learning():
        return c.learning.status() | {"knowledge": {"docs": c.knowledge.docs, "chunks": len(c.knowledge.chunks), "cases": c.knowledge.cases,
                                                    "retrieval": c.knowledge.retrieval_test(), "exam": store.setting("exam")}}

    @r.post("/learning/run")
    def learn():
        return guarded(c.learning.learn)

    @r.post("/learning/experiment")
    def experiment():
        return guarded(c.learning.experiment)

    @r.post("/rules/{rule_id}/{action}")
    def rule(rule_id: int, action: Literal["test", "activate", "retire"]):
        return guarded(getattr(c.learning, action), rule_id)

    @r.get("/knowledge")
    def knowledge(q: str):
        return c.knowledge.search(q[:300], 5)
    return r
