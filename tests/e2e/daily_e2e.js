// Günlük yaşam ekranı: gerçek sunucu, sahte dil modeli. Kullanım: node daily_e2e.js http://127.0.0.1:PORT [ekran görüntüsü klasörü]
const { chromium, devices } = require("playwright");
const base = process.argv[2], shots = process.argv[3], ok = [], fail = [];
const check = (name, cond, extra = "") => { (cond ? ok : fail).push(name); console.log(cond ? "PASS" : "FAIL", name, cond ? "" : extra); };
(async () => {
  const browser = await chromium.launch({ executablePath: process.env.CHROMIUM || undefined });
  for (const [label, options] of [["masaustu", { viewport: { width: 1440, height: 900 } }], ["mobil", devices["iPhone 13"]]]) {
    const page = await (await browser.newContext({ ...options })).newPage(), errors = [];
    page.setDefaultTimeout(8000);
    page.on("console", (m) => { if (m.type() === "error" && !/GPU|WebGL/i.test(m.text())) errors.push(m.text()); });
    page.on("pageerror", (e) => errors.push(e.message));
    await page.goto(base + "/");
    if (label === "mobil") await page.click("#menu-btn");
    await page.click('#tabs button[data-tab="daily"]');
    const say = async (text) => { await page.fill("#dy-ask", text); await page.click("#dy-view form button >> nth=0"); await page.waitForSelector("#dy-answer:not(.hidden)"); const t = await page.textContent("#dy-answer"); await page.evaluate(() => document.querySelector("#dy-answer").classList.add("hidden")); return t; };
    const open = async (view) => { await page.click(`#dy-tabs button[data-view="${view}"]`); await page.waitForSelector(`#dy-tabs button.active[data-view="${view}"]`); };
    await page.waitForSelector("#dy-ask");
    check(`${label}: hatırlatıcı`, /kuruldu/.test(await say("yarın 9'da faturayı ödememi hatırlat")) && /Faturayı ödemek/.test(await page.textContent("#dy-view")));
    check(`${label}: liste komutu`, /eklendi|zaten var/.test(await say("alışveriş listesine süt ve ekmek ekle")));
    check(`${label}: harcama komutu`, /250 TL/.test(await say("markete 250 TL harcadım")));
    for (const view of ["today", "lists", "money", "study", "turkish"]) {
      await open(view);
      const wide = await page.evaluate(() => { const m = document.querySelector("main"); return m.scrollWidth - m.clientWidth; });
      check(`${label}: ${view} taşma yok`, wide <= 1, `${wide}px`);
      if (shots) await page.screenshot({ path: `${shots}/${label}-gunluk-${view}.png` });
    }
    await page.fill("#dy-t-text", "Herkez geldimi"); await page.click("#dy-view form button >> nth=0");
    await page.waitForSelector("#dy-t-out:not(.hidden)");
    check(`${label}: yazım denetimi`, /Herkes/.test(await page.textContent("#dy-t-out")));
    await open("money"); check(`${label}: harcama görünüyor`, /250 TL/.test(await page.textContent("#dy-view")));
    await open("study");
    const start = page.locator("#dy-view button", { hasText: "Şimdi 5 soru" });
    if (label === "masaustu" && await start.count()) {
      await start.click();
      await page.waitForFunction(() => document.querySelectorAll("#dy-view details").length >= 5, null, { timeout: 30000 });
      check("eğitim turu tamamlandı", true);
      if (shots) await page.screenshot({ path: `${shots}/masaustu-egitim-sonuc.png` });
    }
    if (label === "masaustu") {
      const due = await page.evaluate(async () => {
        const at = new Date(Date.now() + 1500 - new Date().getTimezoneOffset() * 60000).toISOString().slice(0, 19);
        return (await fetch("/api/assistant/reminders", { method: "POST", headers: { "X-ALODBE": "1", "Content-Type": "application/json" }, body: JSON.stringify({ text: "Çayı kapat", due: at }) })).status; });
      await page.waitForTimeout(2000); await page.reload(); await page.waitForSelector("#reminder-banner:not(.hidden)");
      check("zamanı gelen hatırlatıcı şeridi", due === 200 && /Çayı kapat/.test(await page.textContent("#reminder-banner")));
      await page.click("#reminder-banner button"); await page.waitForSelector("#reminder-banner", { state: "hidden" });
      check("hatırlatıcı kapanıyor", true);
    }
    check(`${label}: konsol hatası yok`, !errors.length, errors.slice(0, 3).join(" | "));
  }
  await browser.close();
  console.log(`${ok.length} PASS, ${fail.length} FAIL`); process.exit(fail.length ? 1 : 0);
})().catch((e) => { console.error(e); process.exit(1); });
