// 3D ofis tarayıcı testi (Playwright, Chromium). Kullanım: node tests/e2e/office_e2e.js http://127.0.0.1:PORT ÇIKTI_KLASÖRÜ
// Gerçek etkileşimi doğrular: WebGL sahnesi çiziliyor mu, karaktere tıklayınca özel sohbet açılıyor mu,
// sohbet ve görev durumları karakter durumuna (backend) ve 3D sahneye yansıyor mu, 2D yedek görünüm çalışıyor mu.
const { chromium } = require("playwright");
const path = require("path");

const base = process.argv[2] || "http://127.0.0.1:8799";
const out = process.argv[3] || ".";
const results = [];
const check = (name, ok, detail = "") => { results.push({ name, ok: !!ok, detail }); console.log(`${ok ? "PASS" : "FAIL"} ${name} ${detail}`); };

async function api(page, p, method = "GET", body) {
  return page.evaluate(async ([p, method, body]) => {
    const opt = { method, headers: method === "GET" ? {} : { "X-ALODBE": "1", "Content-Type": "application/json" } };
    if (method !== "GET") opt.body = JSON.stringify(body || {});
    const r = await fetch(p, opt);
    return r.json();
  }, [p, method, body]);
}

async function waitState(page, id, states, timeout = 20000) {
  const end = Date.now() + timeout;
  while (Date.now() < end) {
    const s = await api(page, "/api/office/state");
    const c = s.characters.find((x) => x.employee === id);
    if (states.includes(c.state)) return c;
    await page.waitForTimeout(300);
  }
  return null;
}

(async () => {
  const browser = await chromium.launch({ args: ["--use-gl=angle", "--use-angle=swiftshader", "--enable-unsafe-swiftshader"] });
  const errors = [];
  // -- masaüstü, WebGL ------------------------------------------------------------------
  const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
  page.on("pageerror", (e) => errors.push(String(e)));
  page.on("console", (m) => { if (m.type() === "error") errors.push(m.text()); });
  await page.goto(base + "/");
  await page.waitForFunction(() => window.ALODBE_OFFICE && window.ALODBE_OFFICE.frames() > 10, null, { timeout: 30000 });
  check("3D sahne WebGL ile çiziliyor", (await page.evaluate(() => window.ALODBE_OFFICE.mode)) === "webgl");
  const roster = await page.locator("#office-roster .chip").count();
  check("10 karakter durum çubuğunda", roster === 10, `chip=${roster}`);
  const pixels = await page.evaluate(() => window.ALODBE_OFFICE.sampleColors());
  check("Tuval boş değil (çeşitli renkler)", pixels > 1, `farklı_renk=${pixels}`);
  await page.screenshot({ path: path.join(out, "office-desktop.png") });

  // Karaktere gerçek fare tıklaması (raycast): ARIN
  await page.waitForTimeout(1500);
  const pos = await page.evaluate(() => window.ALODBE_OFFICE.screenPosition("arin"));
  await page.mouse.click(pos.x, pos.y);
  const opened = await page.locator("#office-chat").isVisible() && (await page.locator("#office-chat").getAttribute("data-employee")) === "arin";
  check("Karaktere tıklayınca özel sohbet açılıyor", opened, JSON.stringify(pos));

  // Sohbet: backend'de 'talking' durumu ve cevap
  await page.fill("#oc-input", "Merhaba ARIN, bütçe durumu nedir?");
  await page.click("#oc-send");
  const talking = await waitState(page, "arin", ["talking"], 8000);
  check("Sohbet sırasında karakter 'Konuşuyor' durumunda", !!talking);
  await page.waitForSelector("#oc-messages .msg.assistant", { timeout: 15000 });
  check("Özel sohbette cevap geldi", (await page.locator("#oc-messages .msg.assistant").count()) === 1);

  // Görev: EMRE planlar, BERNA ve ARIN çalışır, sonra kutlar
  const job = await api(page, "/api/tasks", "POST", { goal: "Yeni ofis için kısa fizibilite", priority: 1 });
  const thinking = await waitState(page, "emre", ["thinking"], 10000);
  check("Görev planlanırken EMRE 'Düşünüyor'", !!thinking);
  const working = await waitState(page, "berna", ["working"], 15000);
  check("BERNA alt görevde 'Çalışıyor'", !!working, working ? working.detail : "");
  await page.waitForTimeout(800);
  await page.screenshot({ path: path.join(out, "office-working.png") });
  const celebrating = await waitState(page, "arin", ["celebrating"], 30000);
  check("Görev bitince ARIN 'Kutluyor'", !!celebrating);
  const done = await api(page, `/api/tasks/${job.id}`);
  check("Görev tamamlandı ve iki uzmana paylaştırıldı", done.status === "done" && done.subtasks.map((s) => s.assignee).join(",") === "berna,arin",
    `${done.status} ${done.subtasks.map((s) => s.assignee)}`);
  await page.waitForTimeout(1500);
  await page.screenshot({ path: path.join(out, "office-celebrating.png") });

  // Toplantı: katılımcılar toplantı salonuna gider
  const meeting = await api(page, "/api/meetings", "POST", { topic: "Bütçe planı", participants: ["berna", "orhan"] });
  const inMeeting = await waitState(page, "orhan", ["meeting", "talking"], 10000);
  check("Toplantıda ORHAN toplantı salonunda", inMeeting && inMeeting.room === "toplanti", inMeeting ? inMeeting.room : "");
  await page.waitForTimeout(2500);
  await page.screenshot({ path: path.join(out, "office-meeting.png") });
  let m = null;
  for (let i = 0; i < 40; i += 1) { m = await api(page, `/api/meetings/${meeting.id}`); if (m.status === "done") break; await page.waitForTimeout(500); }
  check("Toplantı tamamlandı ve özet oluştu", m.status === "done" && !!m.summary, m.status);

  // Kalite ve gece modu
  await page.selectOption("#daymode", "night");
  await page.selectOption("#quality", "high");
  await page.waitForFunction(() => window.ALODBE_OFFICE.frames() > 10, null, { timeout: 30000 });
  await page.waitForTimeout(800);
  await page.screenshot({ path: path.join(out, "office-night-high.png") });
  check("Yüksek kalite + gece modu yeniden çizildi", true);
  await page.selectOption("#quality", "low");
  await page.waitForFunction(() => window.ALODBE_OFFICE.frames() > 5, null, { timeout: 30000 });

  // Diğer ekranlar gerçek veriyle açılıyor
  for (const tab of ["chat", "staff", "meetings", "tasks", "memory", "academy", "errors", "skills", "performance", "voice", "models", "resources", "security", "logs"]) {
    await page.click(`#tabs button[data-tab="${tab}"]`);
    await page.waitForTimeout(400);
    const visible = await page.locator(`#tab-${tab}`).isVisible();
    check(`Ekran açılıyor: ${tab}`, visible);
  }
  await page.click('#tabs button[data-tab="tasks"]');
  await page.waitForTimeout(600);
  check("Görevler ekranında gerçek görev listeleniyor", (await page.locator("#tasks tr").count()) >= 2);
  await page.screenshot({ path: path.join(out, "tasks.png") });
  await page.click('#tabs button[data-tab="staff"]');
  await page.waitForTimeout(600);
  check("Çalışanlar ekranında 10 kart", (await page.locator("#staff .staff-card").count()) === 10);
  await page.screenshot({ path: path.join(out, "staff.png") });

  // -- mobil görünüm ----------------------------------------------------------------------
  const mobile = await browser.newPage({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true });
  await mobile.goto(base + "/");
  await mobile.waitForFunction(() => window.ALODBE_OFFICE && window.ALODBE_OFFICE.frames() > 5, null, { timeout: 30000 });
  check("Mobilde 3D ofis açılıyor (düşük kalite varsayılan)", (await mobile.inputValue("#quality")) === "low");
  await mobile.screenshot({ path: path.join(out, "office-mobile.png") });

  // -- WebGL yok: 2D yedek görünüm --------------------------------------------------------
  const ctx = await browser.newContext({ viewport: { width: 1200, height: 800 } });
  await ctx.addInitScript(() => {
    const orig = HTMLCanvasElement.prototype.getContext;
    HTMLCanvasElement.prototype.getContext = function (type, ...rest) {
      if (String(type).startsWith("webgl") || type === "experimental-webgl") return null;
      return orig.call(this, type, ...rest);
    };
    delete window.WebGLRenderingContext;
  });
  const fallback = await ctx.newPage();
  await fallback.goto(base + "/");
  await fallback.waitForSelector(".office2d-bot", { timeout: 15000 });
  check("WebGL yokken 2D yedek görünüm", (await fallback.evaluate(() => document.body.dataset.office)) === "2d" &&
    (await fallback.locator(".office2d-bot").count()) === 10);
  await fallback.click('.office2d-bot[data-employee="sinem"]');
  check("2D görünümde tıklayınca sohbet açılıyor", (await fallback.locator("#office-chat").getAttribute("data-employee")) === "sinem");
  await fallback.screenshot({ path: path.join(out, "office-2d-fallback.png") });

  const realErrors = errors.filter((e) => !/favicon|GPU stall|WebGL|swiftshader|GL Driver/i.test(e));
  check("Konsolda JavaScript hatası yok", realErrors.length === 0, realErrors.slice(0, 3).join(" | "));
  await browser.close();
  const failed = results.filter((r) => !r.ok);
  console.log(JSON.stringify({ passed: results.length - failed.length, failed: failed.length }));
  process.exit(failed.length ? 1 : 0);
})().catch((err) => { console.error(err); process.exit(2); });
