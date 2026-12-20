// Telefondan erişim testi (Playwright, telefon benzetimi). Tailscale benzeri HTTPS vekil üzerinden:
// giriş sayfasına yönlendirme, yanlış şifre, doğru şifreyle giriş, 3D ofis ve sohbet, çıkış.
// Kullanım: node tests/e2e/remote_e2e.js https://127.0.0.1:VEKIL_PORT ŞİFRE ÇIKTI_KLASÖRÜ
// (vekil: python -m tests.e2e.tailscale_like_proxy VEKIL_PORT SUNUCU_PORT cert key TS_ADI)
const { chromium, devices } = require("playwright");
const path = require("path");

const base = process.argv[2];
const password = process.argv[3];
const out = process.argv[4] || ".";
const results = [];
const check = (name, ok, detail = "") => { results.push({ name, ok: !!ok, detail }); console.log(`${ok ? "PASS" : "FAIL"} ${name} ${detail}`); };

(async () => {
  const browser = await chromium.launch({
    args: ["--use-gl=angle", "--use-angle=swiftshader", "--enable-unsafe-swiftshader", "--no-proxy-server"],
  });
  const errors = [];
  const context = await browser.newContext({ ...devices["Pixel 7"], ignoreHTTPSErrors: true });
  const page = await context.newPage();
  page.on("pageerror", (e) => errors.push(String(e)));
  page.on("console", (m) => { if (m.type() === "error" && !/401|Giriş gerekli/.test(m.text())) errors.push(m.text()); });

  await page.goto(base + "/");
  check("Girişsiz açılınca giriş sayfasına yönlendiriliyor", new URL(page.url()).pathname === "/login", page.url());
  await page.screenshot({ path: path.join(out, "remote-login.png") });

  const direct = await page.evaluate(async () => (await fetch("/api/health")).status);
  check("Girişsiz API isteği reddediliyor (401)", direct === 401, String(direct));

  await page.fill("#password", "yanlis-sifre-123");
  await page.click("#login-btn");
  await page.waitForSelector("#login-error:not(.hidden)");
  check("Yanlış şifre reddediliyor", (await page.textContent("#login-error")).includes("Şifre yanlış"));

  await page.fill("#password", password);
  await Promise.all([page.waitForURL(base + "/"), page.click("#login-btn")]);
  const cookies = await context.cookies();
  const c = cookies.find((x) => x.name === "alodbe_session");
  check("Oturum çerezi HttpOnly + Secure + SameSite=Strict", c && c.httpOnly && c.secure && c.sameSite === "Strict");

  await page.waitForFunction(() => window.ALODBE_OFFICE && window.ALODBE_OFFICE.frames() > 10, null, { timeout: 30000 });
  check("Telefonda 3D ofis açılıyor (WebGL)", (await page.evaluate(() => window.ALODBE_OFFICE.mode)) === "webgl");
  check("Mobilde düşük kalite varsayılan", (await page.inputValue("#quality")) === "low");
  check("Çıkış düğmesi görünüyor", await page.isVisible("#logout-btn"));
  await page.waitForTimeout(1500);
  await page.screenshot({ path: path.join(out, "remote-office.png") });

  // Karakter çipine dokunup özel sohbet
  await page.click("#office-roster .chip >> nth=2");
  await page.waitForSelector("#office-chat:not(.hidden)");
  await page.fill("#oc-input", "Merhaba, telefondan yazıyorum");
  await page.click("#oc-send");
  const replied = await page.waitForFunction(() => document.querySelectorAll("#oc-messages .msg").length >= 2, null, { timeout: 20000 })
    .then(() => true, () => false);
  check("Telefondan sohbet mesajı gönderilip cevap alınıyor", replied);
  await page.screenshot({ path: path.join(out, "remote-chat.png") });
  await page.click("#oc-close").catch(() => {});

  // Menüden Güvenlik ekranı: uzaktan erişim durumu
  await page.click("#menu-btn");
  await page.click('nav button[data-tab="security"]');
  await page.waitForFunction(() => document.querySelector("#remote-info") && document.querySelector("#remote-info").textContent.includes("Uzaktan"), null, { timeout: 10000 });
  check("Güvenlik ekranı bağlantıyı 'Uzaktan' gösteriyor", (await page.textContent("#remote-info")).includes("Tailscale"));
  await page.screenshot({ path: path.join(out, "remote-security.png") });

  await page.click("#menu-btn").catch(() => {});
  await Promise.all([page.waitForURL(base + "/login"), page.click("#logout-btn")]);
  const after = await page.evaluate(async () => (await fetch("/api/health")).status);
  check("Çıkıştan sonra oturum geçersiz", after === 401, String(after));

  check("Konsolda JavaScript hatası yok", errors.length === 0, errors.join(" | "));
  await browser.close();
  const passed = results.filter((r) => r.ok).length;
  console.log(JSON.stringify({ passed, failed: results.length - passed }));
  process.exit(results.every((r) => r.ok) ? 0 : 1);
})().catch((e) => { console.error(e); process.exit(2); });
