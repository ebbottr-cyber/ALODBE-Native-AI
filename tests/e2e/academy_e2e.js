// Akademi V2 tarayıcı testi (Playwright, Chromium). Kullanım: node tests/e2e/academy_e2e.js http://127.0.0.1:PORT ÇIKTI_KLASÖRÜ
// Sunucu: ALODBE_E2E_ACADEMY=<derlenmiş paket> python -m tests.e2e.serve_fake PORT
// Doğrular: paketler onay bekler, inceleme ve kayıt reddi çalışır, seçili paket onayı hafızaya yazar,
// sınav gerçekten çalışır ve (betikli cevaplarla) %85 altı kalır, tekrar eğitim planı ve haftalık rapor oluşur.
const { chromium } = require("playwright");
const path = require("path");

const base = process.argv[2] || "http://127.0.0.1:8799";
const out = process.argv[3] || ".";
const results = [];
const check = (name, ok, detail = "") => { results.push({ name, ok: !!ok, detail }); console.log(`${ok ? "PASS" : "FAIL"} ${name} ${detail}`); };

async function api(page, p) {
  return page.evaluate(async (p) => (await fetch(p)).json(), p);
}

(async () => {
  const browser = await chromium.launch();
  const errors = [];
  const page = await browser.newPage({ viewport: { width: 1440, height: 1000 } });
  page.on("pageerror", (e) => errors.push(String(e)));
  page.on("console", (m) => { if (m.type() === "error") errors.push(m.text()); });
  page.on("dialog", (d) => d.accept());
  await page.goto(base + "/");
  await page.click('#tabs button[data-tab="academy"]');
  await page.waitForSelector("#training-packs .pack-check", { timeout: 20000 });
  const rows = await page.locator("#training-packs tr").count();
  check("11 eğitim paketi listeleniyor", rows === 12, `satır=${rows}`);
  check("Paketler onay bekliyor", (await page.locator("#training-packs").innerText()).includes("Onay bekliyor"));
  const before = await api(page, "/api/memory/stats").catch(() => null);
  const st = await api(page, "/api/academy/v2/status");
  check("İçe aktarma hafızaya bir şey yazmadı", st.packs.pending === 11, JSON.stringify(st.packs));
  await page.screenshot({ path: path.join(out, "academy-approval.png"), fullPage: false });

  // İncele + tek kayıt reddi (ARIN paketi)
  const arinRow = page.locator("#training-packs tr", { hasText: "ARIN:" });
  await arinRow.getByText("İncele").click();
  await page.waitForSelector("#training-item-list tr td");
  const itemRows = await page.locator("#training-item-list tr").count();
  check("İnceleme kayıtları listeliyor", itemRows > 40, `satır=${itemRows}`);
  await page.locator("#training-item-list tr", { hasText: "Onay bekliyor" }).first().getByText("Reddet").click();
  await page.waitForFunction(() => document.querySelector("#training-item-list").innerText.includes("Reddedildi"), null, { timeout: 10000 });
  check("Tek kayıt reddedilebiliyor", true);

  // ARIN paketini seç ve onayla
  await arinRow.locator(".pack-check").check();
  await page.click("#training-approve");
  await page.waitForFunction(() => document.querySelector("#training-packs").innerText.includes("Onaylandı"), null, { timeout: 10000 });
  const packs = await api(page, "/api/academy/v2/packs");
  const arin = packs.find((p) => p.agent === "arin");
  check("Seçili paket onaylandı, diğerleri bekliyor", arin.status === "approved" && packs.filter((p) => p.status === "pending").length === 10,
    `arin=${arin.status}`);
  check("Reddedilen kayıt hafızaya geçmedi", arin.by_status.rejected === 1 && arin.by_status.approved === arin.item_count - 1,
    JSON.stringify(arin.by_status));

  // Seviye 1 sınavı (ARIN): betikli cevaplar anahtar kelime içermez → dürüstçe kalır
  await page.selectOption("#exam-agent", "arin");
  await page.selectOption("#exam-level", "1");
  await page.click('#exam-form button[type="submit"]');
  let run = null;
  for (let i = 0; i < 60; i++) {
    const ex = await api(page, "/api/academy/v2/exams");
    run = ex.runs.find((r) => r.agent === "arin");
    if (run && ["done", "failed"].includes(run.status)) break;
    await page.waitForTimeout(500);
  }
  check("Sınav gerçekten çalıştı ve bitti", run && run.status === "done" && run.answered === run.total, JSON.stringify(run));
  check("Eşik altı sonuç 'kaldı'", run && run.passed === 0 && run.score < 0.85, `puan=${run && run.score}`);
  await page.click('#tabs button[data-tab="tasks"]');
  await page.click('#tabs button[data-tab="academy"]');
  await page.waitForSelector("#exam-runs tr td");
  await page.locator("#exam-runs tr", { hasText: "ARIN" }).first().getByText("Cevaplar").click();
  await page.waitForSelector("#exam-answers tr td");
  check("Cevaplar ve eşleşmeler görünüyor", (await page.locator("#exam-answers tr").count()) === 5);
  const retr = await page.locator("#retraining tr").count();
  check("Tekrar eğitim planı oluştu", retr > 1, `satır=${retr}`);
  const summary = await page.locator("#exam-summary").innerText();
  check("Yapılmamış seviyeler 'yapılmadı' gösteriliyor (puan uydurulmuyor)", summary.includes("yapılmadı"));
  await page.click("#weekly-btn");
  await page.waitForSelector("#weekly-report:not(.hidden)");
  check("Haftalık rapor oluştu", (await page.locator("#weekly-report").innerText()).includes("Akademi V2"));
  await page.locator("#exam-center").screenshot({ path: path.join(out, "academy-exams.png") });

  // Mobil görünüm
  const phone = await browser.newPage({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true });
  phone.on("pageerror", (e) => errors.push(String(e)));
  await phone.goto(base + "/");
  await phone.click("#menu-btn");
  await phone.click('#tabs button[data-tab="academy"]');
  await phone.waitForSelector("#training-packs .pack-check", { timeout: 20000 });
  await phone.screenshot({ path: path.join(out, "academy-phone.png") });
  check("Telefonda onay merkezi açılıyor", true);

  check("Tarayıcıda JavaScript hatası yok", errors.length === 0, errors.join(" | ").slice(0, 300));
  void before;
  await browser.close();
  const failed = results.filter((r) => !r.ok).length;
  console.log(`\n${results.length - failed}/${results.length} kontrol geçti`);
  process.exit(failed ? 1 : 0);
})();
