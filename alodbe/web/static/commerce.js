// Commerce AI ekranı. Bütün sayılar API'den gelir; veri yoksa boş durum gösterilir, örnek veri üretilmez.
const NS = "http://www.w3.org/2000/svg";
const KIND = { gercek: "Gerçek", tahmin: "Tahmin", varsayim: "Varsayım", eksik: "Eksik" };
const PSTATUS = { varsayim: "Varsayım", kaynakli: "Kaynaklı", dogrulandi: "Doğrulandı", "hesaba özel": "Bu hesaba özel" };
const JOB = { queued: "Kuyrukta", running: "Çalışıyor", paused: "Duraklatıldı", done: "Tamamlandı", failed: "Başarısız", cancelled: "İptal", skipped: "Atlandı" };
const RULE = { taslak: "Taslak", test_gecti: "Testi geçti", test_kaldi: "Testi geçemedi", etkin: "Etkin", emekli: "Kapalı" };
const SCN = { iyimser: "İyimser", normal: "Normal", kotumser: "Kötümser" };
const SIDE = { cn: "Çin", tr: "Türkiye", tr_toptan: "TR toptan", trend: "Trend", fx: "Döviz" };
const RISK = { dusuk: "Düşük", orta: "Orta", yuksek: "Yüksek", kritik: "Kritik" };
const NEED = { unit_cost: "alış fiyatı", fx: "döviz kuru", usd_try: "USD kuru", sale_price: "satış fiyatı", weight_kg: "ağırlık" };
const VIEWS = [
  ["center", "🧭 Kontrol merkezi"], ["top", "🏆 TOP 100 fırsatlar"], ["discover", "🔎 Ürün keşif"], ["suppliers", "🏭 Çin tedarikçileri"],
  ["market", "🛍 Türkiye pazaryerleri"], ["rivals", "⚔ Rakip analizi"], ["trends", "📡 Trend radarı"], ["profit", "🧮 Kârlılık hesaplayıcısı"],
  ["customs", "🛃 Gümrük hesaplayıcısı"], ["capital", "💰 Sermaye planlayıcısı"], ["compare", "⚖ Ürün karşılaştırma"], ["favorites", "⭐ Favoriler"],
  ["history", "📉 Fiyat geçmişi"], ["learning", "🎓 Öğrenme merkezi"], ["tasks", "🗂 Görev merkezi"], ["reports", "📰 Günlük raporlar"],
  ["health", "🩺 Sistem sağlığı"], ["sources", "🌐 Veri kaynakları"]];

export function commerce({ el, api, run, act, toast }) {
  const $ = (id) => document.getElementById(id);
  let meta = null, view = "center", timer = null, picked = new Set();
  let filters = { sort: "score" }, lastProduct = "";
  const root = $("cx-view");
  const nf = (v, d = 0) => (v === null || v === undefined ? "—" : Number(v).toLocaleString("tr-TR", { minimumFractionDigits: d, maximumFractionDigits: d }));
  const tl = (v, d = 0) => (v === null || v === undefined ? "—" : nf(v, d) + " TL");
  const pct = (v, d = 0) => (v === null || v === undefined ? "—" : (v < 0 ? "-" : "") + "%" + nf(Math.abs(v) * 100, d));
  const when = (t) => (t ? new Date(t * 1000).toLocaleString("tr-TR", { dateStyle: "short", timeStyle: "short" }) : "—");
  const link = (url, text) => (/^https?:\/\//.test(url || "") ? el("a", { href: url, target: "_blank", rel: "noopener noreferrer" }, text || "Kaynağı aç ↗") : "—");
  const chip = (text, cls = "") => el("span", { class: "cx-chip " + cls }, text);
  const kind = (k) => chip(KIND[k] || k, "k-" + k);
  const card = (title, ...body) => el("div", { class: "cx-card" }, title && el("h3", {}, title), ...body);
  const empty = (text) => el("p", { class: "cx-empty" }, text);
  const num = (id) => { const v = $(id).value.trim().replace(",", "."); return v === "" ? null : Number(v); };
  const field = (label, input, hint) => el("label", { class: "cx-field" }, el("span", {}, label), input, hint && el("small", {}, hint));
  const input = (id, attrs = {}) => el("input", { id, ...attrs });
  const select = (id, options, value) => { const s = el("select", { id }, options.map(([v, t]) => el("option", { value: v }, t))); if (value !== undefined) s.value = value; return s; };
  const categories = (blank = "Tüm kategoriler") => [["", blank], ...meta.categories.map((c) => [c.id, c.name])];
  const form = (fields, label, task) => el("form", { class: "cx-form", onsubmit: (e) => { e.preventDefault(); run(e.submitter, task); } },
    ...fields, el("button", { type: "submit" }, label));

  function table(headers, rows, note = "Kayıt yok") {
    if (!rows.length) return empty(note);
    return el("div", { class: "cx-scroll" }, el("table", { class: "cx-table" }, el("thead", {}, el("tr", {}, headers.map((h) => el("th", {}, h)))),
      el("tbody", {}, rows.map((r) => el("tr", {}, r.map((c, i) => el("td", { "data-label": headers[i] }, c)))))));
  }

  // -- grafikler (tek eksen, ipucu ve tablo görünümüyle)
  function lineChart(title, points, unit) {
    if (points.length < 2) return el("div", {}, el("h4", {}, title), empty("Grafik için en az iki ölçüm gerekir."));
    const W = 640, H = 200, L = 58, R = 14, T = 12, B = 26;
    const xs = points.map((p) => p.t), ys = points.map((p) => p.v);
    let lo = Math.min(...ys), hi = Math.max(...ys);
    const pad = (hi - lo || hi * 0.1 || 1) * 0.12; lo = Math.max(0, lo - pad); hi += pad;
    const x = (t) => L + (t - xs[0]) / (xs[xs.length - 1] - xs[0] || 1) * (W - L - R), y = (v) => T + (hi - v) / (hi - lo) * (H - T - B);
    const s = (tag, attrs, text) => { const n = document.createElementNS(NS, tag); for (const [k, v] of Object.entries(attrs)) n.setAttribute(k, v); if (text) n.textContent = text; return n; };
    const svg = s("svg", { viewBox: `0 0 ${W} ${H}`, role: "img", "aria-label": `${title}: ${nf(ys[0], 2)} ile ${nf(ys[ys.length - 1], 2)} ${unit} arası`, class: "cx-svg" });
    for (let i = 0; i <= 3; i++) {
      const v = lo + (hi - lo) * i / 3;
      svg.append(s("line", { x1: L, x2: W - R, y1: y(v), y2: y(v), class: "grid" }), s("text", { x: L - 8, y: y(v) + 4, "text-anchor": "end" }, nf(v, hi < 20 ? 2 : 0)));
    }
    const day = (t) => new Date(t * 1000).toLocaleDateString("tr-TR", { day: "2-digit", month: "2-digit" });
    svg.append(s("text", { x: L, y: H - 6 }, day(xs[0])), s("text", { x: W - R, y: H - 6, "text-anchor": "end" }, day(xs[xs.length - 1])));
    svg.append(s("path", { d: points.map((p, i) => `${i ? "L" : "M"}${x(p.t).toFixed(1)} ${y(p.v).toFixed(1)}`).join(""), class: "line" }));
    const cross = s("line", { y1: T, y2: H - B, class: "cross", visibility: "hidden" }), dot = s("circle", { r: 5, class: "dot", visibility: "hidden" });
    svg.append(cross, dot);
    const tip = el("div", { class: "cx-tip hidden" });
    const box = el("div", { class: "cx-chart" }, svg, tip);
    svg.addEventListener("pointermove", (e) => {
      const r = svg.getBoundingClientRect(), px = (e.clientX - r.left) / r.width * W;
      const p = points.reduce((a, b) => (Math.abs(x(b.t) - px) < Math.abs(x(a.t) - px) ? b : a));
      cross.setAttribute("x1", x(p.t)); cross.setAttribute("x2", x(p.t)); dot.setAttribute("cx", x(p.t)); dot.setAttribute("cy", y(p.v));
      cross.setAttribute("visibility", "visible"); dot.setAttribute("visibility", "visible");
      tip.textContent = `${when(p.t)} · ${nf(p.v, 2)} ${unit}`; tip.classList.remove("hidden");
      tip.style.left = Math.min(r.width - 190, Math.max(0, x(p.t) / W * r.width - 80)) + "px";
    });
    svg.addEventListener("pointerleave", () => { tip.classList.add("hidden"); cross.setAttribute("visibility", "hidden"); dot.setAttribute("visibility", "hidden"); });
    return el("div", {}, el("h4", {}, `${title} (${unit})`), box, el("details", {}, el("summary", {}, "Tablo görünümü"),
      table(["Zaman", unit], points.slice(-60).map((p) => [when(p.t), nf(p.v, 2)]))));
  }
  function bars(rows) { // [{label, value, max, text}]
    return el("div", { class: "cx-bars" }, rows.map((r) => {
      const fill = el("i"); fill.style.width = Math.max(0, Math.min(100, (r.value || 0) / (r.max || 1) * 100)) + "%";
      return el("div", { class: "cx-bar", title: `${r.label}: ${r.text}` }, el("span", {}, r.label), el("b", {}, fill), el("em", {}, r.text));
    }));
  }

  // -- ürün listesi
  const thumb = (p) => (p.image ? el("img", { src: `/api/commerce/images/${p.image}`, alt: "", loading: "lazy", class: "cx-thumb", onerror: (e) => { e.target.replaceWith(el("span", { class: "cx-thumb none", title: "Görsel yok" }, "📦")); } }) : el("span", { class: "cx-thumb none", title: "Görsel yok" }, "📦"));
  function productTable(rows, note) {
    return table(["", "Ürün", "Puan", "Güvenilirlik", "Tahmini marj", "Birim kâr", "İlk sermaye", "Değerlendirme", "İşlem"], rows.map((p) => [
      thumb(p),
      el("div", { class: "cx-name" }, el("button", { class: "cx-link", onclick: () => openProduct(p.id) }, `#${p.id} ${p.title}`), el("small", {}, p.category_name, " · ", link(p.source_url, "kaynak ↗"))),
      p.score === null ? "—" : el("div", { class: "cx-score" }, el("strong", {}, nf(p.score, 1)), el("small", {}, p.band)),
      p.reliability === null ? "—" : `${nf(p.reliability)}/100`, pct(p.margin), tl(p.net_profit), tl(p.capital),
      el("div", {}, chip(p.decision_text, "d-" + p.decision), p.risk_level && p.risk_level !== "dusuk" ? chip("Risk: " + RISK[p.risk_level], "r-" + p.risk_level) : null),
      el("div", { class: "cx-actions" },
        act(p.status === "favori" ? "★" : "☆", () => mark(p.id, p.status === "favori" ? "aday" : "favori")),
        act(picked.has(p.id) ? "✓ Karşılaştır" : "Karşılaştır", async () => { picked.has(p.id) ? picked.delete(p.id) : picked.size < 4 ? picked.add(p.id) : toast("En fazla 4 ürün", true); await render(); }),
        act("Reddet", async () => { const why = prompt("Ret nedeni (öğrenme için)"); if (why !== null) await mark(p.id, "reddet", why); }))]), note);
  }
  async function mark(id, k, reason = "") { await api(`/api/commerce/products/${id}/feedback`, "POST", { kind: k, reason }); toast("Kaydedildi"); await render(); }

  const query = () => new URLSearchParams(Object.entries(filters).filter(([, v]) => v !== "" && v !== null && v !== undefined)).toString();
  async function topView(extra = {}) {
    const rows = await api("/api/commerce/products?" + new URLSearchParams([...new URLSearchParams(query()), ...Object.entries({ limit: 100, ...extra })]));
    const read = () => { filters = { category: $("cf-cat").value, q: $("cf-q").value.trim(), min_margin: num("cf-margin") === null ? "" : num("cf-margin") / 100, max_capital: num("cf-cap") ?? "", min_score: num("cf-score") ?? "", min_reliability: num("cf-rel") ?? "", risk: $("cf-risk").value, source: $("cf-src").value, sort: $("cf-sort").value }; };
    return [card(null, form([
      field("Ara", input("cf-q", { value: filters.q || "", maxlength: 80 })), field("Kategori", select("cf-cat", categories(), filters.category || "")),
      field("En az marj %", input("cf-margin", { inputmode: "decimal", value: filters.min_margin === "" || filters.min_margin === undefined ? "" : String(filters.min_margin * 100) })),
      field("En çok sermaye TL", input("cf-cap", { inputmode: "decimal", value: filters.max_capital ?? "" })), field("En az puan", input("cf-score", { inputmode: "decimal", value: filters.min_score ?? "" })),
      field("En az güvenilirlik", input("cf-rel", { inputmode: "decimal", value: filters.min_reliability ?? "" })),
      field("Risk", select("cf-risk", [["", "Tümü"], ...Object.entries(RISK)], filters.risk || "")),
      field("Kaynak", select("cf-src", [["", "Tümü"], ...meta.sources.filter((s) => s.side === "cn" || s.id === "dosya").map((s) => [s.id, s.name])], filters.source || "")),
      field("Sıralama", select("cf-sort", [["score", "Puan"], ["margin", "Marj"], ["capital", "Düşük sermaye"], ["reliability", "Güvenilirlik"], ["new", "En yeni"]], filters.sort)),
    ], "Filtrele", async () => { read(); await render(); }),
      el("div", { class: "cx-row" }, el("a", { class: "cx-btn", href: "/api/commerce/export.xlsx?" + query(), download: "" }, "⬇ Excel'e aktar"),
        el("small", {}, `${rows.length} ürün. Kâr ve satış değerleri tahmindir; ürün adına basınca bütün kaynaklar görünür.`))),
    productTable(rows, "Ölçütlere uyan ürün yok. Ürün keşif ekranından araştırma başlatın veya dosya içe aktarın.")];
  }

  // -- ürün ayrıntısı
  async function openProduct(id) { lastProduct = String(id); const d = await run(null, () => api("/api/commerce/products/" + id)); if (d) detail(d); }
  const show = (f) => { const v = f.value; if (v === null) return "—";
    if (f.key === "image") return el("img", { src: `/api/commerce/images/${v}`, alt: "Ürün görseli", class: "cx-thumb" });
    if (f.key === "updated") return when(v);
    if (["margin", "est_return"].includes(f.key)) return pct(v, 1);
    if (["import_cost", "net_profit", "break_even", "tr_price", "tr_wholesale"].includes(f.key)) return tl(v, 2);
    if (f.key === "capital") return tl(v); if (f.key === "source_url") return link(v);
    return typeof v === "number" ? nf(v, Number.isInteger(v) ? 0 : 2) : String(v); };
  function scenarioTable(s) {
    const keys = Object.keys(SCN), ok = keys.every((k) => s[k].complete);
    if (!ok) return empty("Hesaplanamadı. Eksik girdiler: " + s.normal.missing.map((m) => NEED[m] || m).join(", "));
    const row = (name, fn) => [name, ...keys.map((k) => fn(s[k]))];
    return el("div", {}, table(["Kalem", ...Object.values(SCN)], [
      row("Satış fiyatı (KDV dahil)", (x) => tl(x.sale_price, 2)), row("Net satış (KDV hariç)", (x) => tl(x.net_sale, 2)),
      ...s.normal.lines.map((l, i) => row(l.label, (x) => tl(x.lines[i].net, 2))), row("Toplam maliyet", (x) => tl(x.total_cost, 2)),
      row("Net kâr (birim, gelir vergisi hariç)", (x) => el("strong", {}, tl(x.net_profit, 2))), row("Kâr marjı", (x) => el("strong", {}, pct(x.margin, 1))), row("Başabaş satış fiyatı", (x) => tl(x.break_even_price, 2))]),
    el("div", { class: "cx-grid2" },
      card("KDV muhasebesi (normal, birim)", table(["Kalem", "TL"], [["Hesaplanan KDV", tl(s.normal.vat_accounting.output_vat, 2)], ["İndirilebilir ithalat KDV'si", tl(s.normal.vat_accounting.import_vat, 2)], ["İndirilebilir hizmet KDV'si", tl(s.normal.vat_accounting.service_vat, 2)], ["Ödenecek (+) / devreden (-) KDV", tl(s.normal.vat_accounting.payable_vat, 2)]])),
      card("Nakit akışı (normal)", table(["Kalem", "TL"], [["Satıştan önce çıkan nakit (birim)", tl(s.normal.cash_flow.upfront_per_unit, 2)], ["Bunun peşin ithalat KDV'si", tl(s.normal.cash_flow.import_vat_prepaid, 2)], ["Satıştan sonra kalan nakit (birim)", tl(s.normal.cash_flow.after_sale, 2)], ["İlk parti toplam sermaye", tl(s.normal.cash_flow.upfront_total)]]))));
  }
  function historyCharts(rows) {
    const groups = {};
    for (const r of rows) { const key = (r.side === "cn" ? "Çin teklifleri" : r.side === "tr" ? "Türkiye ilanları" : "Türkiye toptan") + " medyan fiyat|" + r.currency; const day = Math.floor(r.observed_at / 86400); ((groups[key] ||= {})[day] ||= []).push(r.price); }
    const med = (a) => { a.sort((x, y) => x - y); const m = a.length >> 1; return a.length % 2 ? a[m] : (a[m - 1] + a[m]) / 2; };
    const list = Object.entries(groups).map(([k, days]) => lineChart(k.split("|")[0], Object.entries(days).map(([d, v]) => ({ t: d * 86400 + 43200, v: med(v) })).sort((a, b) => a.t - b.t), k.split("|")[1]));
    return list.length ? list : [empty("Fiyat kaydı yok.")];
  }
  function detail(d) {
    const p = d.product, a = p.analysis, dialog = $("cx-dialog");
    const again = async () => { const fresh = await api(`/api/commerce/products/${p.id}/analyze`, "POST"); detail(fresh); render(); };
    const body = [el("div", { class: "cx-row cx-head" }, el("h2", {}, `#${p.id} ${p.title}`), el("button", { class: "secondary", onclick: () => dialog.close() }, "Kapat ✕"))];
    if (a) {
      const s = a.score;
      body.push(el("div", { class: "cx-kpis" }, kpi(a.scenarios.normal.complete ? nf(s.score, 1) + "/100" : "—", "Fırsat puanı", a.scenarios.normal.complete ? s.band : "kârlılık eksik"), kpi(nf(a.reliability.score) + "/100", "Veri güvenilirliği"),
        kpi(pct(a.scenarios.normal.margin), "Tahmini marj", "normal senaryo"), kpi(a.min_qty ? nf(a.min_qty) + " adet" : "—", "Kâra geçiş partisi", a.min_qty ? "normal senaryo" : "bu fiyatla yok")),
      el("p", { class: "cx-decision d-" + a.decision.code }, a.decision.text, " — bu ekran sipariş vermez."),
      el("div", { class: "cx-grid2" },
        card("Puan bileşenleri", bars(s.components.map((c) => ({ label: c.label, value: c.points, max: c.weight, text: c.value === null ? "ölçülemedi" : `${nf(c.points, 1)}/${nf(c.weight)}` })))),
        card("Risk", a.risk.items.length ? el("ul", {}, a.risk.items.map((r) => el("li", {}, chip(RISK[r.level], "r-" + r.level), " ", r.text))) : empty("Kural taramasında belirgin risk yok."), el("small", {}, a.risk.note))),
      card("Bütün veriler", table(["Alan", "Değer", "Tür", "Kaynak", "Tarih"], a.fields.map((f) => [f.label, show(f), kind(f.kind), f.url ? link(f.url, f.source || "kaynak ↗") : f.source || "—", f.at ? when(f.at) : "—"]))),
      card(`Üç senaryolu kârlılık (${nf(a.qty)} adet)`, scenarioTable(a.scenarios), a.assumptions.length ? el("small", {}, "Varsayıma dayanan oranlar: " + a.assumptions.map((k) => meta.params[k] || k).join(", ")) : null));
    } else body.push(empty("Henüz analiz edilmedi."));
    body.push(card("Fiyat geçmişi", ...historyCharts(d.history)),
      card("Tedarik teklifleri", table(["Taraf", "Başlık", "Fiyat", "MOQ", "Satıcı", "Kaynak", "Görsel"], d.offers.map((o) => [SIDE[o.side], o.title, `${nf(o.price, 2)}${o.price_max ? "–" + nf(o.price_max, 2) : ""} ${o.currency || "?"}`, nf(o.moq), o.seller || "—", link(o.url), upload("Görsel yükle", "image/*", async (f) => { await send(`/api/commerce/offers/${o.id}/image`, f); await again(); })]))),
      card("Türkiye'deki rakipler", rivalsTable(d.competitors)),
      el("div", { class: "cx-grid2" },
        card("Doğrulanmış bilgi gir", form([field("Alan", select("cd-key", [["weight_g", "Paketli ağırlık (gram)"], ["dims_cm", "Paket boyutu (30x20x10 cm)"], ["gtip", "GTİP (müşavir onaylı)"], ["purchase_price", "Alış fiyatı (USD)"], ["moq", "MOQ"], ["sale_price", "Satış fiyatı (TL, KDV dahil)"], ["tr_wholesale", "Türkiye toptan (TL, KDV dahil)"], ["marketplace", "Pazaryeri (komisyon kapsamı)"], ["risk_cleared", "Mevzuat belgeleri kontrol edildi"]])), field("Değer", input("cd-val", { required: "", maxlength: 300 })), field("Kaynak", input("cd-src", { required: "", minlength: 2, placeholder: "ör. tedarikçi teklifi 12.03" })), field("Tür", select("cd-kind", [["gercek", "Gerçek"], ["tahmin", "Tahmin"], ["varsayim", "Varsayım"]], "gercek"))],
          "Kaydet ve yeniden hesapla", async () => { const r = await api(`/api/commerce/products/${p.id}/fields`, "POST", { key: $("cd-key").value, value: $("cd-val").value, source: $("cd-src").value, kind: $("cd-kind").value }); detail(r); render(); })),
        card("Gerçek satış sonucu", form([field("Başlangıç", input("cs-a", { type: "date", required: "" })), field("Bitiş", input("cs-b", { type: "date", required: "" })), field("Satılan adet", input("cs-u", { inputmode: "numeric", required: "" })), field("İade adedi", input("cs-r", { inputmode: "numeric", value: "0" })), field("Net ciro (KDV hariç TL)", input("cs-n", { inputmode: "decimal", required: "" })), field("Net kâr (TL)", input("cs-p", { inputmode: "decimal", required: "" }))],
          "Satışı kaydet", async () => { await api(`/api/commerce/products/${p.id}/sales`, "POST", { period_start: $("cs-a").value, period_end: $("cs-b").value, units: num("cs-u"), returned_units: num("cs-r") || 0, net_revenue: num("cs-n"), net_profit: num("cs-p") }); toast("Gerçek sonuç kaydedildi"); await again(); }),
          table(["Dönem", "Adet", "Net kâr"], d.sales.map((s) => [`${s.period_start} – ${s.period_end}`, nf(s.units), tl(s.net_profit)]), "Satış kaydı yok"))));
    $("cx-dialog-body").replaceChildren(...body);
    if (!dialog.open) dialog.showModal();
  }
  const rivalsTable = (rows) => table(["Satıcı", "Pazaryeri", "İlan", "Fiyat", "Yorum", "Puan", "Bağlantı"], [...rows].sort((a, b) => (b.review_count || 0) - (a.review_count || 0)).map((o) => [o.seller || "—", sourceName(o.source), o.title, tl(o.price, 2), nf(o.review_count), o.rating ? nf(o.rating, 1) : "—", link(o.url)]), "Kayıtlı Türkiye ilanı yok.");
  const sourceName = (id) => (meta.sources.find((s) => s.id === id) || { name: id }).name;
  const kpi = (value, label, note) => el("div", { class: "cx-kpi" }, el("strong", {}, value), el("span", {}, label), note && el("small", {}, note));

  async function send(path, file) {
    const r = await fetch(path, { method: "POST", headers: { "X-ALODBE": "1", "Content-Type": "application/octet-stream" }, body: file });
    const data = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(typeof data.detail === "string" ? data.detail : `Hata ${r.status}`);
    return data;
  }
  function upload(label, accept, task) {
    const pick = el("input", { type: "file", accept, class: "hidden", onchange: () => { if (pick.files[0]) run(button, () => task(pick.files[0])).then(() => { pick.value = ""; }); } });
    const button = el("button", { type: "button", class: "small secondary", onclick: () => pick.click() }, label);
    return el("span", {}, button, pick);
  }
  const productPicker = (id, label, task) => form([field("Ürün no", input(id, { inputmode: "numeric", required: "", value: lastProduct, placeholder: "ör. 12" }))], label, async () => { lastProduct = $(id).value.replace("#", ""); await task(Number(lastProduct)); });

  // -- ekranlar
  const V = {
    async center() {
      const s = await api("/api/commerce/status"), c = s.counts, q = s.queue, warn = [];
      if (!s.network) warn.push("Araştırma ağ erişimi kapalı. VPS'te yönetici PowerShell: .\\UPDATE.ps1 -CommerceNetwork");
      else if (!s.consented) warn.push("Hiçbir kaynağa izin verilmedi: Veri kaynakları ekranını açın.");
      if (!s.usd_try) warn.push("USD kuru yok; kârlılık hesaplanamaz. TCMB iznini açın veya Gümrük hesaplayıcısı > Parametreler'den girin.");
      if (q.blocked_reason) warn.push("Yeni görev bekletiliyor: " + q.blocked_reason);
      const out = el("pre", { class: "cx-answer hidden" });
      return [el("div", { class: "cx-kpis" }, kpi(nf(c.products), "Kayıtlı ürün", `${nf(c.offers)} teklif`), kpi(nf(c.strong), "70+ puanlı", `${nf(c.ready)} insan onayına hazır`), kpi(nf(c.blocked), "Risk nedeniyle engelli"), kpi(s.usd_try ? nf(s.usd_try.value, 4) : "—", "USD/TL", s.usd_try ? `${s.usd_try.source} · ${s.usd_try.valid_from}` : "eksik"), kpi(`${s.reachable}/${s.consented}`, "Erişilen / izinli kaynak"), kpi(nf(q.counts.queued || 0), "Kuyruktaki görev")),
        warn.length ? el("div", { class: "cx-warn" }, el("ul", {}, warn.map((w) => el("li", {}, w)))) : null,
        card("ALODBE'ye sor", form([field("Komut", input("cc-ask", { required: "", maxlength: 1000, placeholder: "50 bin TL sermayeyle ne satabilirim?" }))], "Çalıştır", async () => { const r = await api("/api/chat", "POST", { message: "/ticaret " + $("cc-ask").value }); out.textContent = r.reply; out.classList.remove("hidden"); }), out),
        el("div", { class: "cx-row" }, act(q.autonomous ? "Otonom araştırma: AÇIK" : "Otonom araştırma: KAPALI", async () => { await api("/api/commerce/switch", "POST", { autonomous: !q.autonomous }); await render(); }, q.autonomous ? "" : "secondary"),
          act(q.paused ? "Kuyruğu sürdür" : "Kuyruğu duraklat", async () => { await api("/api/commerce/switch", "POST", { paused: !q.paused }); await render(); }, "secondary"), el("small", {}, "Satın alma, ödeme ve tedarikçi mesajı: " + s.purchasing)),
        card("Uzman araçlar", el("div", { class: "cx-engines" }, s.engines.map((e) => el("div", { class: "cx-engine" }, el("div", {}, el("strong", {}, e.name), chip(e.state === "hazir" ? "Hazır" : "Bekliyor", e.state === "hazir" ? "ok" : "wait")), el("p", {}, e.description), el("small", {}, e.note || (e.last ? `${when(e.last_at)} · ${e.last}` : "Henüz çalışmadı"))))))];
    },
    top: () => topView(),
    async discover() {
      const cats = el("div", { class: "cx-checks" }, meta.categories.map((c) => el("label", {}, el("input", { type: "checkbox", value: c.id, name: "cx-cat" }), c.name)));
      const matches = el("div", {}), summary = el("p", { class: "cx-empty hidden" });
      const started = (r) => toast(r.problem || (r.task_id ? `Görev #${r.task_id} kuyruğa alındı. ${r.note || ""}` : "Aynı görev zaten kuyrukta"), !!r.problem);
      return [card("Kategori veya kelime araştır", cats, form([field("Anahtar kelime (isteğe bağlı)", input("cr-word", { maxlength: 80 })), field("İngilizce karşılığı", input("cr-en", { maxlength: 80 }), "Çin kaynaklarında bu aranır"), field("Çin kaynağı", select("cr-src", [["", "İzinli olanların tümü"], ...meta.sources.filter((s) => s.search && s.side !== "fx").map((s) => [s.id, s.name])]))], "Araştırmayı kuyruğa al", async () => started(await api("/api/commerce/research", "POST", { categories: [...document.querySelectorAll('input[name="cx-cat"]:checked')].map((x) => x.value), keyword: $("cr-word").value, keyword_en: $("cr-en").value, source: $("cr-src").value || null })))),
        el("div", { class: "cx-grid2" },
          card("Ürün bağlantısı ekle", form([field("Bağlantı", input("cu-url", { type: "url", required: "" }))], "Bilgileri al", async () => started(await api("/api/commerce/url", "POST", { url: $("cu-url").value })))),
          card("Dosyadan içe aktar (CSV / Excel)", el("p", {}, "Sütunlar: başlık, fiyat, para birimi, taraf (cin / tr / toptan), satıcı, moq, ağırlık_g, boyut, yorum, puan, anahtar kelime, kategori, link. Trend dosyası: terim, değer."),
            form([field("Varsayılan taraf", select("ci-side", [["cn", "Çin teklifi"], ["tr", "Türkiye ilanı"], ["tr_toptan", "Türkiye toptan"]])), field("Kaynak", select("ci-src", meta.sources.filter((s) => s.id !== "tcmb").map((s) => [s.id, s.name]), "dosya")), field("Dosya", input("ci-file", { type: "file", accept: ".csv,.xlsx,.tsv,.txt", required: "" }))], "İçe aktar", async () => {
              const f = $("ci-file").files[0]; const r = await send("/api/commerce/import?" + new URLSearchParams({ filename: f.name, side: $("ci-side").value, source: $("ci-src").value }), f);
              summary.textContent = `${r.offers} teklif, ${r.terms} trend terimi, ${r.products.length} ürün. Hatalı satır: ${r.error_count}. ${r.errors.slice(0, 5).join(" | ")}`; summary.classList.remove("hidden"); }), summary)),
        card("Elle teklif gir", form([field("Taraf", select("co-side", [["cn", "Çin teklifi"], ["tr", "Türkiye ilanı"], ["tr_toptan", "Türkiye toptan"]])), field("Başlık", input("co-title", { required: "", minlength: 2, maxlength: 300 })), field("Fiyat", input("co-price", { required: "", inputmode: "decimal" })), field("Üst fiyat", input("co-max", { inputmode: "decimal" })), field("Para birimi", select("co-cur", ["USD", "CNY", "EUR", "TRY"].map((x) => [x, x]))), field("MOQ", input("co-moq", { inputmode: "numeric" })), field("Ağırlık (g)", input("co-w", { inputmode: "decimal" })), field("Boyut (30x20x10)", input("co-dim")), field("Satıcı", input("co-sel", { maxlength: 120 })), field("Anahtar kelime", input("co-key", { maxlength: 80 }), "Çin ve Türkiye tekliflerini eşleştirir"), field("Kategori", select("co-cat", categories("Otomatik"))), field("Bağlantı", input("co-url", { type: "url" })), field("Ürün no", input("co-pid", { inputmode: "numeric" }), "Var olan ürüne bağlamak için")], "Kaydet", async () => {
          const r = await api("/api/commerce/offers", "POST", { side: $("co-side").value, title: $("co-title").value, price: num("co-price"), price_max: num("co-max"), currency: $("co-cur").value, moq: num("co-moq"), weight_g: num("co-w"), dims: $("co-dim").value, seller: $("co-sel").value, keyword: $("co-key").value, category: $("co-cat").value, url: $("co-url").value, product_id: num("co-pid") }); toast(r.product_id ? `Ürün #${r.product_id} güncellendi` : "İlan kaydedildi"); if (r.product_id) openProduct(r.product_id); })),
        card("Görselle ürün eşleştir", el("p", {}, "Yüklenen görsel yalnızca bu sunucuda, kayıtlı ürün görselleriyle karşılaştırılır."), upload("Görsel seç", "image/jpeg,image/png,image/webp", async (f) => { const rows = await send("/api/commerce/match", f); matches.replaceChildren(table(["", "Benzerlik", "İlan", "Fiyat", "Kaynak", "Ürün"], rows.map((r) => [thumb({ image: r.id }), pct(r.similarity), r.title, `${nf(r.price, 2)} ${r.currency || ""}`, link(r.url), r.product_id ? act("#" + r.product_id, () => openProduct(r.product_id)) : "—"]), "Yakın görsel bulunamadı.")); }), matches)];
    },
    async suppliers() {
      const rows = await api("/api/commerce/suppliers"), box = el("div", {});
      const open = async (id) => { const s = await api("/api/commerce/suppliers/" + id); box.replaceChildren(card(`${s.name} — ${s.source_name}`, el("p", { class: "cx-decision" }, s.verdict), table(["Kanıt", "Ayrıntı"], [["Olumlu", s.good.join("; ") || "—"], ["Uyarı", s.warnings.join("; ") || "—"], ["Eksik", s.missing.join(", ") || "—"]]), el("h4", {}, "Teklifleri"), table(["Ürün", "Fiyat", "MOQ", "Bağlantı"], s.offers.map((o) => [o.title, `${nf(o.price, 2)} ${o.currency || ""}`, nf(o.moq), link(o.url)])), el("h4", {}, "Profil geçmişi"), table(["Tarih", "Kayıt"], s.history.map((h) => [when(h.observed_at), h.snapshot])))); box.scrollIntoView({ block: "nearest" }); };
      const yes = [["", "Bilinmiyor"], ["1", "Var"], ["0", "Yok"]], flag = (id) => ($(id).value === "" ? null : $(id).value === "1");
      return [table(["Tedarikçi", "Kaynak", "Kanıt puanı", "Yıl", "Doğrulama", "Teklif", ""], rows.map((s) => [s.name, sourceName(s.source), s.score === null ? "yeterli kanıt yok" : nf(s.score * 100) + "/100", nf(s.years), s.verified === null ? "—" : s.verified ? "Var" : "Yok", nf(s.offers), act("İncele", () => open(s.id))]), "Tedarikçi kaydı yok."), box,
        card("Tedarikçi kanıtı ekle", form([field("Kaynak", select("sp-src", meta.sources.filter((s) => s.side === "cn" || s.id === "dosya").map((s) => [s.id, s.name]))), field("Ad (tekliftekiyle aynı)", input("sp-name", { required: "", minlength: 2 })), field("Profil bağlantısı", input("sp-url", { type: "url" })), field("Faaliyet yılı", input("sp-y", { inputmode: "decimal" })), field("Puan (0–5)", input("sp-r", { inputmode: "decimal" })), field("Yanıt oranı %", input("sp-rr", { inputmode: "decimal" })), field("İşlem sayısı", input("sp-t", { inputmode: "numeric" })), field("Doğrulama", select("sp-v", yes)), field("Ödeme güvencesi", select("sp-ta", yes))], "Kaydet", async () => { const s = await api("/api/commerce/suppliers", "POST", { source: $("sp-src").value, name: $("sp-name").value, url: $("sp-url").value || null, years: num("sp-y"), rating: num("sp-r"), response_rate: num("sp-rr") === null ? null : num("sp-rr") / 100, transactions: num("sp-t"), verified: flag("sp-v"), trade_assurance: flag("sp-ta") }); await render(); toast(s.verdict); }))];
    },
    async market() {
      const rows = await api("/api/commerce/market");
      return [el("p", { class: "cx-note" }, "Taranan ilanların özetidir; pazarın tamamını göstermez."), table(["Pazaryeri", "Arama", "İlan", "Görülen satıcı", "En düşük", "Ortalama", "En yüksek", "Yorum", "Güncelleme"], rows.map((r) => [sourceName(r.source), r.keyword || "—", nf(r.n), nf(r.sellers), tl(r.low), tl(r.mean), tl(r.high), nf(r.reviews), when(r.at)]), "Türkiye ilanı yok.")];
    },
    async rivals() {
      const box = el("div", {}), load = async (id) => { const d = await api("/api/commerce/products/" + id), m = d.product.analysis?.market; box.replaceChildren(card(`#${id} ${d.product.title}`, m && m.n ? el("div", { class: "cx-kpis" }, kpi(nf(m.n), "Karşılaştırılan ilan", m.basis), kpi(nf(m.sellers), "Görülen satıcı"), kpi(tl(m.median), "Medyan fiyat", `${tl(m.low)} – ${tl(m.high)}`), kpi(nf(m.reviews), "Toplam yorum")) : null, rivalsTable(d.competitors))); };
      if (lastProduct) await load(lastProduct).catch(() => {});
      return [card("Ürün seç", productPicker("rv-id", "Rakipleri göster", load)), box];
    },
    async trends() {
      const rows = await api("/api/commerce/trends");
      return [el("div", { class: "cx-row" }, act("Google Trends güncelle", async () => { const r = await api("/api/commerce/run/trends", "POST"); toast(r.task_id ? `Görev #${r.task_id}` : "Zaten kuyrukta"); }), el("small", {}, "TikTok Creative Center ve Pinterest Trends verisi Ürün keşif > Dosyadan içe aktar ile eklenir.")),
        table(["Terim", "Kaynak", "Ölçüm", "En yüksek değer", "Son görülme"], rows.map((r) => [r.term, sourceName(r.source), nf(r.n), r.value === null ? "—" : `${nf(r.value)} ${r.unit || ""}`, when(r.at)]), "Son 30 günde trend verisi yok.")];
    },
    async profit() { return calcView(false); },
    async customs() {
      const params = await api("/api/commerce/params");
      return [...await calcView(true), card("Vergi, kur ve maliyet parametreleri", el("p", {}, "Oranlar kodda sabit değildir. Yeni değer eklenince eskisi tarihçede kalır. Kapsam boşsa herkese, GTİP / kategori / pazaryeri yazılırsa yalnızca ona uygulanır."),
        form([field("Parametre", select("pm-key", Object.entries(meta.params))), field("Değer", input("pm-val", { required: "", inputmode: "decimal" }), "Yüzde 20 = 0,20"), field("Kapsam", input("pm-scope", { placeholder: "GTİP, kategori kodu veya pazaryeri" })), field("Kaynak", input("pm-src", { required: "", minlength: 2 })), field("Kaynak bağlantısı", input("pm-url", { type: "url" })), field("Durum", select("pm-st", [["dogrulandi", "Doğrulandı"], ["kaynakli", "Kaynaklı"], ["varsayim", "Varsayım"]])), field("Geçerlilik başlangıcı", input("pm-from", { type: "date" }))], "Yeni değeri kaydet", async () => { await api("/api/commerce/params", "POST", { key: $("pm-key").value, value: num("pm-val"), scope: $("pm-scope").value, source: $("pm-src").value, url: $("pm-url").value || null, status: $("pm-st").value, valid_from: $("pm-from").value || null }); toast("Kaydedildi; ürünler yeniden hesaplanacak"); await render(); }),
        table(["Parametre", "Kapsam", "Değer", "Birim", "Durum", "Kaynak", "Geçerli", "Not"], params.map((p) => [p.label, p.scope || "genel", nf(p.value, 4).replace(/,?0+$/, "") || "0", p.unit, chip(PSTATUS[p.status], "s-" + p.status), p.url ? link(p.url, p.source) : p.source, p.valid_from, p.note || "—"])))];
    },
    async capital() {
      const out = el("div", {}), stock = el("div", {});
      return [card("Sermayeme göre öner", form([field("Toplam sermaye (TL)", input("cp-b", { required: "", inputmode: "decimal", placeholder: "50000" }))], "Planla", async () => { const r = await api("/api/commerce/calc/capital?budget=" + num("cp-b")); out.replaceChildren(el("div", { class: "cx-kpis" }, kpi(tl(r.reserve), "Yedek", "reklam, iade, ikinci sipariş"), kpi(tl(r.spend), "İlk parti toplamı"), kpi(tl(r.left), "Kullanılmayan")), productTable(r.picks.length ? r.picks : r.nearest, "Bu bütçeye uygun, verisi yeterli ürün yok."), r.picks.length ? null : el("p", { class: "cx-note" }, "Bütçeye sığan kârlı ürün yok; yukarıdakiler varsa en düşük sermayeli kayıtlardır.")); }), out),
        card("Stok ve yeniden sipariş", form([field("Günlük satış", input("st-d", { required: "", inputmode: "decimal" })), field("Tedarik süresi (gün)", input("st-l", { required: "", inputmode: "numeric", value: "45" })), field("Güvenlik stoğu (gün)", input("st-s", { inputmode: "numeric", value: "14" })), field("Eldeki stok", input("st-n", { inputmode: "numeric", value: "0" })), field("Sipariş kaç günü karşılasın", input("st-c", { inputmode: "numeric", value: "45" }))], "Hesapla", async () => { const r = await api("/api/commerce/calc/stock", "POST", { daily_sales: num("st-d"), lead_days: num("st-l"), safety_days: num("st-s"), stock: num("st-n"), cover_days: num("st-c") }); stock.replaceChildren(el("div", { class: "cx-kpis" }, kpi(nf(r.reorder_point), "Yeniden sipariş noktası (adet)"), kpi(nf(r.days_left, 1), "Stok kaç gün yeter"), kpi(nf(r.order_qty), "Önerilen parti", r.order_now ? "sipariş zamanı geldi" : "henüz gerekmiyor"))); }), stock)];
    },
    async compare() {
      const ids = [...picked], rows = ids.length ? await api("/api/commerce/compare?ids=" + ids.join(",")) : [];
      const head = card("Karşılaştırılacak ürünler", form([field("Ürün numaraları (en çok 4)", input("cm-ids", { required: "", value: ids.join(", "), placeholder: "12, 18" }))], "Karşılaştır", async () => { picked = new Set($("cm-ids").value.split(/[\s,#]+/).filter(Boolean).map(Number).slice(0, 4)); await render(); }));
      const ready = rows.filter((r) => r.analysis);
      if (!ready.length) return [head, empty("Listeden 'Karşılaştır'a basın veya ürün numarası girin.")];
      const row = (name, fn) => [name, ...ready.map(fn)];
      const f = ready[0].analysis.fields.filter((x) => !["title", "updated"].includes(x.key));
      return [head, table(["Alan", ...ready.map((p) => `#${p.id} ${p.title.slice(0, 50)}`)], [row("Puan", (p) => p.score === null ? "—" : nf(p.score, 1)), row("Karar", (p) => p.analysis.decision.text), ...f.map((x, i) => row(x.label, (p) => { const y = p.analysis.fields.find((z) => z.key === x.key); return el("span", {}, show(y), " ", y.kind !== "gercek" ? kind(y.kind) : null); }))])];
    },
    async favorites() { return [productTable(await api("/api/commerce/products?status=favori"), "Favori ürün yok. Listede ☆ düğmesine basın.")]; },
    async history() {
      const box = el("div", {}), load = async (id) => { const d = await api("/api/commerce/products/" + id); box.replaceChildren(card(`#${id} ${d.product.title}`, ...historyCharts(d.history))); };
      if (lastProduct) await load(lastProduct).catch(() => {});
      return [card("Ürün seç", productPicker("hs-id", "Geçmişi göster", load)), box];
    },
    async learning() {
      const l = await api("/api/commerce/learning"), k = l.knowledge, out = el("div", {});
      const ruleAct = (r, a, t) => act(t, async () => { const x = await api(`/api/commerce/rules/${r.id}/${a}`, "POST"); toast(`${x.name}: ${RULE[x.status]}`); await render(); });
      return [el("div", { class: "cx-kpis" }, kpi(nf(l.sales), "Gerçek satış kaydı"), kpi(l.errors.n ? nf(l.errors.mean_abs_error * 100, 1) + " puan" : "—", "Ortalama marj hatası", `${l.errors.n} eşleşen tahmin`), kpi(nf(k.docs.length), "Uzmanlık belgesi", `${k.chunks} bilgi parçası, ${k.cases.length} vaka`), kpi(`${k.retrieval.correct}/${k.retrieval.total}`, "Bilgi bulma testi", "modelsiz ölçüm"), kpi(k.exam ? `${k.exam.correct}/${k.exam.total}` : "—", "Model sınavı", k.exam ? when(k.exam.at) : "TRAIN.ps1 ile çalıştırılır")),
        el("div", { class: "cx-row" }, act("Sonuçlardan ders çıkar", async () => { const r = await api("/api/commerce/learning/run", "POST"); toast(`${r.drafts.length} yeni taslak ders`); await render(); }), act("LightGBM / River deneyi", async () => { const r = await api("/api/commerce/learning/experiment", "POST"); out.replaceChildren(card("Deney sonucu (üretime uygulanmaz)", el("pre", { class: "cx-answer" }, JSON.stringify(r, null, 2)))); }), el("small", {}, `Deneysel model için en az ${l.model_required} gerçek satış gerekir.`)), out,
        card("Dersler ve kurallar", el("p", {}, "Ders önce test edilir, sonra siz etkinleştirirsiniz. Kapatılan kuralın önceki sürümü geri gelir."), table(["Ders", "Sürüm", "Durum", "Gerekçe", "Test", "İşlem"], l.rules.map((r) => [r.name, r.version, RULE[r.status], r.lesson, r.evaluation ? JSON.stringify(r.evaluation) : "—", el("div", { class: "cx-actions" }, ["taslak", "test_kaldi", "test_gecti"].includes(r.status) ? ruleAct(r, "test", "Test et") : null, r.status === "test_gecti" ? ruleAct(r, "activate", "Etkinleştir") : null, r.status === "etkin" ? ruleAct(r, "retire", "Kapat") : null)]), "Henüz ders yok.")),
        card("Tahmin ve gerçek sonuç", table(["Ürün", "Dönem", "Adet", "Tahmini marj", "Gerçek marj", "Fark"], l.errors.rows.map((r) => [`#${r.product_id} ${r.title}`, r.period_start, nf(r.units), pct(r.predicted, 1), pct(r.actual, 1), pct(r.error, 1)]), "Satış sonucu girilmedi.")),
        card("Reddedilen ve başarısız ürünler", table(["Ürün", "Durum", ""], [...l.rejected, ...l.failed].map((p) => [`#${p.id} ${p.title}`, p.status === "reddedildi" ? "Reddedildi" : "Başarısız", act("Listeye geri al", () => mark(p.id, "aday"))]))),
        card("Uzmanlık belgeleri", table(["Konu", "Kaynak", "Parça"], k.docs.map((d) => [d.title, d.source, d.chunks])))];
    },
    async tasks() {
      const t = await api("/api/commerce/tasks"), q = t.status, go = (id, a, l) => act(l, async () => { await api(`/api/commerce/tasks/${id}/${a}`, "POST"); await render(); });
      return [el("div", { class: "cx-row" }, act(q.paused ? "Kuyruğu sürdür" : "Kuyruğu duraklat", async () => { await api("/api/commerce/switch", "POST", { paused: !q.paused }); await render(); }), act("Fiyatları yenile", async () => { await api("/api/commerce/run/refresh", "POST"); await render(); }), act("Yeniden hesapla", async () => { await api("/api/commerce/run/analyze", "POST"); await render(); }), el("small", {}, q.blocked_reason || (q.worker_alive ? "İşçi çalışıyor" : "İşçi çalışmıyor"))),
        table(["No", "Görev", "Durum", "Deneme", "Sıradaki zaman / bitiş", "Sonuç", "İşlem"], t.rows.map((j) => ["#" + j.id, j.title, chip(JOB[j.status], "j-" + j.status), `${j.attempts}/${j.max_attempts}`, when(j.finished_at || j.scheduled_at), j.error || (j.result ? resultText(j.result) : "—"), el("div", { class: "cx-actions" }, j.status === "queued" ? go(j.id, "pause", "Duraklat") : null, j.status === "paused" ? go(j.id, "resume", "Sürdür") : null, ["queued", "paused"].includes(j.status) ? go(j.id, "cancel", "İptal") : null, ["failed", "cancelled", "skipped"].includes(j.status) ? go(j.id, "retry", "Yeniden dene") : null)]), "Görev yok.")];
    },
    async reports() {
      const rows = await api("/api/commerce/reports"), out = el("div", {}), open = (r) => { out.replaceChildren(card(r.title, el("pre", { class: "cx-answer" }, r.content))); out.scrollIntoView({ block: "start" }); };
      const start = async (k) => { const r = await api("/api/commerce/run/" + k, "POST"); toast(r.task_id ? `Görev #${r.task_id}; bitince listede görünür` : "Zaten kuyrukta"); };
      if (rows[0]) open(rows[0]);
      return [el("div", { class: "cx-row" }, act("Günlük rapor hazırla", () => start("daily_report")), act("Haftalık analiz", () => start("weekly_report")), act("Geçen haftayla karşılaştır", async () => open({ title: "Dönem karşılaştırması", ...await api("/api/commerce/reports/compare?days=7") }))), out, table(["Rapor", "Gün", "Oluşturma", ""], rows.map((r) => [r.title, r.day, when(r.created_at), act("Aç", async () => open(r))]), "Rapor yok.")];
    },
    async health() {
      const [h, s] = await Promise.all([api("/api/health"), api("/api/commerce/status")]), l = await api("/api/commerce/learning");
      const gb = (b) => nf(b / 1024 ** 3, 2) + " GB";
      return [el("div", { class: "cx-kpis" }, kpi(h.status === "ok" ? "✓ Çalışıyor" : "⚠ Sorunlu", "Genel durum", "sürüm " + h.version), kpi(h.memory_db === "ok" ? "✓ Sağlam" : "⚠ " + h.memory_db, "Veritabanı"), kpi("%" + nf(s.ram.system_ram_percent), "Sistem RAM", s.ram.system_ok ? "%85 sınırının altında" : "sınır aşıldı; yeni görev yok"), kpi(gb(h.ram.alodbe_bytes), "ALODBE RAM", "sınır " + gb(h.ram.budget_bytes)), kpi(s.queue.worker_alive ? "✓ Çalışıyor" : "⚠ Durdu", "Araştırma işçisi"), kpi(h.model.state, "Dil modeli", h.model.model || h.model.default_model || "kurulu değil"), kpi(s.browser.available ? "✓ Hazır" : "Kapalı", "Playwright tarayıcı", "isteğe bağlı")),
        card("Uyarılar ve hatalar", table(["Zaman", "Araç", "Ayrıntı"], l.log.map((x) => [when(x.created_at), x.engine, x.detail]), "Kayıtlı uyarı yok."))];
    },
    async sources() {
      const d = await api("/api/commerce/sources"), TYPE = { acik: "Resmî/açık veri", sayfa: "Kamuya açık sayfa", api: "Resmî API", elle: "Dosya" };
      return [el("div", { class: "cx-warn" }, el("p", {}, d.network ? "İzin verdiğiniz kaynaklara yavaş ve sınırlı istek gönderilir. robots.txt izin vermezse veya site engellerse aşılmaz, durum burada görünür. Sitenin kullanım koşullarına uymak sizin sorumluluğunuzdadır." : "Araştırma ağ erişimi kapalı. Açmak için VPS'te yönetici PowerShell: .\\UPDATE.ps1 -CommerceNetwork")),
        table(["Kaynak", "Taraf", "Yöntem", "Erişim durumu", "HTTP", "Son başarı", "Teklif", "İzin"], d.rows.map((s) => [el("div", {}, s.home ? link(s.home, s.name + " ↗") : s.name, el("small", {}, s.note)), SIDE[s.side], TYPE[s.access], el("div", {}, chip(s.status_text, s.status === "erisilebilir" ? "ok" : ["denenmedi", "elle"].includes(s.status) ? "" : "wait"), el("small", {}, s.detail)), s.http_code || "—", when(s.last_ok), nf(s.offers), s.access === "elle" ? "—" : act(s.consent ? "İzni kaldır" : "İzin ver", async () => { await api(`/api/commerce/sources/${s.id}/consent`, "POST", { consent: !s.consent }); await render(); }, s.consent ? "small secondary" : "small")]))];
    },
  };
  const resultText = (r) => (r.offers !== undefined ? `${r.offers} teklif` : r.subtasks !== undefined ? `${r.subtasks} alt görev` : r.report_id ? `rapor #${r.report_id}` : r.analyzed !== undefined ? `${r.analyzed} ürün` : r.rates ? `USD ${r.rates.USD}` : r.terms !== undefined ? `${r.terms} terim` : "tamam");

  async function calcView(customs) {
    const out = el("div", {});
    const data = () => ({ unit_cost: num("ck-cost"), currency: $("ck-cur").value, qty: num("ck-qty") || 1, sale_price: customs ? null : num("ck-sale"), weight_kg: num("ck-w"), dims_cm: $("ck-dim").value, category: $("ck-cat").value, gtip: $("ck-gtip").value, origin: customs ? "cn" : $("ck-org").value, marketplace: customs ? "" : $("ck-mp").value, rates: Object.fromEntries((customs ? [["ck-duty", "customs_duty"], ["ck-extra", "additional_duty"]] : [["ck-com", "commission"], ["ck-ads", "ad_rate"]]).filter(([id]) => num(id) !== null).map(([id, k]) => [k, num(id) / 100])) });
    const rates = (rows) => card("Kullanılan oranlar", table(["Oran", "Değer", "Durum", "Kaynak", "Geçerli"], rows.map((r) => [r.label, r.value === null ? "eksik" : nf(r.value, 4).replace(/,?0+$/, "") || "0", chip(PSTATUS[r.status] || "Eksik", "s-" + r.status), r.url ? link(r.url, r.source) : r.source || "—", r.valid_from || "—"])));
    return [card(customs ? "Gümrük ve varış maliyeti" : "Üç senaryolu birim kârlılık", form([field("Birim alış", input("ck-cost", { required: "", inputmode: "decimal" })), field("Para birimi", select("ck-cur", ["USD", "CNY", "EUR", "TRY"].map((x) => [x, x]))), field("Adet", input("ck-qty", { required: "", inputmode: "numeric", value: "300" })), customs ? null : field("Satış fiyatı (TL, KDV dahil)", input("ck-sale", { required: "", inputmode: "decimal" })), field("Paketli ağırlık (kg)", input("ck-w", { inputmode: "decimal" })), field("Paket boyutu (30x20x10)", input("ck-dim")), field("Kategori", select("ck-cat", categories("Seçilmedi"))), field("GTİP", input("ck-gtip", { inputmode: "numeric" })), ...(customs ? [field("Gümrük vergisi %", input("ck-duty", { inputmode: "decimal" }), "boşsa parametre"), field("İlave gümrük vergisi %", input("ck-extra", { inputmode: "decimal" }), "boşsa parametre")] : [field("Alım yeri", select("ck-org", [["cn", "Çin (ithalat)"], ["tr", "Türkiye (toptan, KDV dahil)"]])), field("Pazaryeri", input("ck-mp", { placeholder: "trendyol" })), field("Komisyon %", input("ck-com", { inputmode: "decimal" }), "boşsa parametre"), field("Reklam %", input("ck-ads", { inputmode: "decimal" }), "boşsa parametre")])], "Hesapla", async () => {
      const r = await api("/api/commerce/calc/" + (customs ? "customs" : "profit"), "POST", data());
      if (!customs) { out.replaceChildren(scenarioTable(r.scenarios), rates(r.rates), el("p", { class: "cx-note" }, r.disclaimer)); return; }
      if (!r.complete) { out.replaceChildren(empty("Hesaplanamadı. Eksik: " + r.missing.map((m) => NEED[m] || m).join(", "))); return; }
      out.replaceChildren(el("div", { class: "cx-kpis" }, kpi(tl(r.landed, 2), "Birim varış maliyeti", "KDV hariç"), kpi(tl(r.import_vat, 2), "Peşin ithalat KDV'si", "indirilebilir, nakit bağlar"), kpi(tl(r.cash_total), "Toplam nakit ihtiyacı", nf(r.qty) + " adet"), kpi(r.verified ? "✓ Doğrulanmış" : "⚠ Varsayım var", "Vergi oranları", r.hs_candidate ? "aday HS " + r.hs_candidate : "")), card("Maliyet dağılımı (TL / adet)", bars(r.lines.map((l) => ({ label: l.label, value: l.net, max: Math.max(...r.lines.map((x) => x.net)), text: tl(l.net, 2) })))), rates(r.duty_rates), el("p", { class: "cx-note" }, r.disclaimer));
    }), out)];
  }

  async function render() {
    clearTimeout(timer);
    const mine = view, nodes = await run(null, () => V[view]());
    if (nodes && mine === view) root.replaceChildren(...nodes.filter(Boolean));
    if (["tasks"].includes(view)) timer = setTimeout(() => { if ($("tab-commerce").classList.contains("active") && !document.hidden) render(); }, 8000);
  }
  async function go(next) {
    view = next;
    document.querySelectorAll("#cx-tabs button").forEach((b) => { const on = b.dataset.view === next; b.classList.toggle("active", on); b.setAttribute("aria-current", on ? "page" : "false"); if (on) b.scrollIntoView({ block: "nearest", inline: "center" }); });
    root.replaceChildren(empty("Yükleniyor…"));
    await render();
  }
  return async () => {
    if (!meta) {
      meta = await run(null, () => api("/api/commerce/meta"));
      if (!meta) return;
      $("cx-tabs").replaceChildren(...VIEWS.map(([id, label]) => el("button", { "data-view": id, onclick: () => go(id) }, label)));
    }
    await go(view);
  };
}
