// Commerce AI paneli: masaüstü + mobil. Kullanım: node tests/e2e/commerce_e2e.js http://127.0.0.1:PORT [ekran görüntüsü klasörü]
// Veriler TEST dosyasıdır; gerçek pazaryeri verisi değildir.
const { chromium, devices } = require("playwright");
const base = process.argv[2], shots = process.argv[3];
const fail = [], ok = [];
const check = (name, pass, detail = "") => { (pass ? ok : fail).push(name); console.log(`${pass ? "PASS" : "FAIL"} ${name} ${detail}`); };
const csv = ["taraf;başlık;fiyat;para birimi;satıcı;moq;ağırlık_g;boyut;yorum;puan;anahtar kelime;link"];
const items = [["Car seat gap organizer", "araba koltuk arası düzenleyici", 0.9, 420, 90], ["Magnetic cable organizer clips", "kablo düzenleyici klips", 0.35, 260, 40], ["Silicone baby feeding set", "silikon bebek mama seti", 1.6, 520, 210]];
for (const [en, tr, cost, sale, w] of items) {
  csv.push(`cin;${en} TEST;${cost};USD;Test Factory;500;${w};20x10x4 cm;;;${tr};https://www.alibaba.com/product-detail/test-${w}.html`);
  for (let i = 0; i < 6; i++) csv.push(`tr;${tr} TEST ${i};${sale + i * 8};TRY;Satıcı ${i};;;;${100 + i * 60};4.4;${tr};https://www.trendyol.com/test-${w}-${i}`);
}
(async () => {
  const browser = await chromium.launch({ executablePath: process.env.CHROMIUM || undefined });
  const post = async (page, path, body, raw) => page.evaluate(async ([p, b, r]) => { const x = await fetch(p, { method: "POST", headers: { "X-ALODBE": "1", "Content-Type": "application/json" }, body: r ? b : JSON.stringify(b) }); return [x.status, await x.json()]; }, [path, body, raw]);
  for (const [label, options] of [["masaustu", { viewport: { width: 1440, height: 900 } }], ["mobil", devices["iPhone 13"]]]) {
    const context = await browser.newContext({ ...options });
    const page = await context.newPage(), errors = [];
    page.setDefaultTimeout(8000);
    page.on("console", (m) => { if (m.type() === "error" && !/GPU|WebGL/i.test(m.text())) errors.push(m.text()); });
    page.on("pageerror", (e) => errors.push(e.message));
    await page.goto(base + "/");
    if (label === "masaustu") {
      check("USD kuru parametresi", (await post(page, "/api/commerce/params", { key: "fx.USD", value: 42, source: "e2e testi" }))[0] === 200);
      const [code, r] = await post(page, "/api/commerce/import?filename=test.csv&side=cn", csv.join("\n"), true);
      check("dosya içe aktarma", code === 200 && r.offers === 21 && r.products.length === 3, JSON.stringify(r).slice(0, 160));
    } else { await page.click("#menu-btn"); }
    await page.click('#tabs button[data-tab="commerce"]');
    await page.waitForSelector("#cx-tabs button");
    check(`${label}: 18 bölüm`, await page.locator("#cx-tabs button").count() === 18);
    for (const view of await page.$$eval("#cx-tabs button", (b) => b.map((x) => x.dataset.view))) {
      await page.click(`#cx-tabs button[data-view="${view}"]`);
      await page.waitForFunction(() => !/Yükleniyor/.test(document.querySelector("#cx-view").textContent), null, { timeout: 15000 });
      const wide = await page.evaluate(() => { const m = document.querySelector("main"); return m.scrollWidth - m.clientWidth; });
      check(`${label}: ${view}`, wide <= 1 && (await page.textContent("#cx-view")).length > 20, wide > 1 ? `yatay taşma ${wide}px` : "");
      if (shots && ["center", "top", "discover", "sources", "learning"].includes(view)) await page.screenshot({ path: `${shots}/${label}-${view}.png` });
    }
    await page.click('#cx-tabs button[data-view="top"]');
    await page.waitForSelector(".cx-link");
    await page.click(".cx-link");
    await page.waitForSelector("#cx-dialog[open]");
    const text = await page.textContent("#cx-dialog-body");
    check(`${label}: ürün ayrıntısı`, /KDV muhasebesi/.test(text) && /Nakit akışı/.test(text) && /Eksik/.test(text) && /Kötümser/.test(text));
    const over = await page.evaluate(() => { const d = document.querySelector("#cx-dialog"); return d.scrollWidth - d.clientWidth; });
    check(`${label}: ayrıntı taşması yok`, over <= 1, String(over));
    if (shots) await page.screenshot({ path: `${shots}/${label}-detail.png` });
    await page.click(".cx-head button");
    await page.click('#cx-tabs button[data-view="center"]');
    await page.fill("#cc-ask", "En az %5 marjlı ürünleri listele");
    await page.click(".cx-form button[type=submit]");
    await page.waitForSelector(".cx-answer:not(.hidden)");
    check(`${label}: Türkçe komut`, /ürün/.test(await page.textContent(".cx-answer")));
    await page.click('#cx-tabs button[data-view="profit"]');
    await page.fill("#ck-cost", "1,2"); await page.fill("#ck-sale", "450"); await page.fill("#ck-w", "0,2");
    await page.click(".cx-form button[type=submit]");
    await page.waitForSelector("#cx-view .cx-grid2");
    check(`${label}: kârlılık hesabı`, /Başabaş/.test(await page.textContent("#cx-view")));
    if (shots) await page.screenshot({ path: `${shots}/${label}-profit.png` });
    if (label === "masaustu") {
      const x = await page.request.get(base + "/api/commerce/export.xlsx");
      check("Excel dışa aktarma", x.status() === 200 && (await x.body()).subarray(0, 2).toString() === "PK");
      const e = await post(page, "/api/commerce/research", { categories: ["otomobil"] });
      check("izin olmadan araştırma başlamaz", e[1].task_id === null && /kapalı/.test(e[1].problem));
    }
    check(`${label}: konsol hatası yok`, errors.length === 0, errors.slice(0, 3).join(" | "));
    await context.close();
  }
  await browser.close();
  console.log(`${ok.length} PASS, ${fail.length} FAIL`);
  process.exit(fail.length ? 1 : 0);
})().catch((e) => { console.error(e); process.exit(1); });
