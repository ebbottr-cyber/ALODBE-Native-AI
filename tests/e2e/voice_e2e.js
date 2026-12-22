// Sesli asistan: gerçek sunucu, sahte dil modeli, betikli mikrofon ve ses çıkışı. Kullanım: node voice_e2e.js http://127.0.0.1:PORT [klasör]
// Gerçek tanıma burada denenmez; tests/test_voice.py RealVoiceTest onu ölçer.
const { chromium, devices } = require("playwright");
const fs = require("fs"), os = require("os"), path = require("path");
const header = (b, size) => { b.write("RIFF", 0); b.writeUInt32LE(36 + size, 4); b.write("WAVEfmt ", 8); b.writeUInt32LE(16, 16); b.writeUInt16LE(1, 20); b.writeUInt16LE(1, 22);
  b.writeUInt32LE(16000, 24); b.writeUInt32LE(32000, 28); b.writeUInt16LE(2, 32); b.writeUInt16LE(16, 34); b.write("data", 36); b.writeUInt32LE(size, 40); };
const base = process.argv[2], shots = process.argv[3], ok = [], fail = [];
const check = (name, cond, extra = "") => { (cond ? ok : fail).push(name); console.log(cond ? "PASS" : "FAIL", name, cond ? "" : JSON.stringify(extra)); };
const local = { ready: true, missing: [], loaded: [], error: "" }, off = { ready: false, missing: ["sherpa-onnx"], loaded: [], error: "" };
const setup = async (context, { mode }) => {
  const page = await context.newPage(), errors = [];
  page.setDefaultTimeout(8000);
  page.on("pageerror", (e) => errors.push(e.message));
  await page.route("**/api/voice", (r) => r.fulfill({ json: { wake_word: "alodbe", browser_recognition_allowed: mode === "browser", local: mode === "local" ? local : off } }));
  await page.addInitScript(() => {
    window.said = []; window.hold = 60;
    class Utter { constructor(t) { this.text = t; } }
    window.SpeechSynthesisUtterance = Utter;
    let current = null;
    Object.defineProperty(window, "speechSynthesis", { value: { getVoices: () => [{ name: "Tolga", lang: "tr-TR", localService: true }], addEventListener() {},
      speak(u) { window.said.push(u.text); current = u; setTimeout(() => { if (current === u) u.onend(); }, window.hold); }, cancel() { current = null; } } });
    window.webkitSpeechRecognition = window.SpeechRecognition = class { constructor() { window.rec = this; } start() { window.recOn = true; } stop() { window.recOn = false; } };
    window.hear = (text, final = true) => window.rec.onresult({ resultIndex: 0, results: [Object.assign([{ transcript: text }], { isFinal: final })] });
  });
  await page.goto(base + "/");
  return { page, errors };
};
(async () => {
  // Mikrofon kaydı: 1,5 sn sessizlik, 1,2 sn konuşmaya benzer ses, 2 sn sessizlik (döner).
  const N = 16000 * 4.7, wav = Buffer.alloc(44 + N * 2);
  header(wav, N * 2);
  for (let i = 0; i < N; i += 1) {
    const s = i / 16000, on = s > 1.5 && s < 2.7 ? 0.12 * (0.6 + 0.4 * Math.sin(25 * s)) : 0;
    wav.writeInt16LE(Math.round(32767 * (on * [1, 2, 3, 5, 8].reduce((n, k) => n + Math.sin(2 * Math.PI * 140 * k * s * (1 + 0.02 * Math.sin(9 * s))) / Math.sqrt(k), 0) + 0.001 * Math.random())), 44 + i * 2);
  }
  const mic = path.join(fs.mkdtempSync(path.join(os.tmpdir(), "alodbe-mic-")), "mic.wav"); fs.writeFileSync(mic, wav);
  const browser = await chromium.launch({ executablePath: process.env.CHROMIUM || undefined, args: ["--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream", `--use-file-for-fake-audio-capture=${mic}`] });
  const phase = (page) => page.getAttribute("#mic-btn", "data-phase");
  const until = (page, fn, arg) => page.waitForFunction(fn, arg).then(() => true, () => false);
  const wait = (page, value) => until(page, (v) => document.querySelector("#mic-btn").dataset.phase === v, value);
  {
    const { page, errors } = await setup(await browser.newContext({ viewport: { width: 1280, height: 850 } }), { mode: "browser" });
    await page.click("#mic-btn");
    check("onaysız tarayıcı tanıması açılmaz", /onayını/.test(await page.textContent("#toast")) && !(await page.evaluate(() => window.recOn)));
    await page.click('#tabs button[data-tab="voice"]');
    await page.check("#voice-consent"); await page.click("#mic-btn");
    check("onayla dinler", await wait(page, "waiting"));
    await page.evaluate(() => window.hear("alodbe sa", false));
    check("söylenirken yazı görünür", /alodbe sa/.test(await page.textContent("#voice-live")));
    await page.evaluate(() => window.hear("bugün hava çok güzel")); await page.waitForTimeout(400);
    check("adsız konuşma yok sayılır", (await page.textContent("#voice-log")) === "" && (await phase(page)) === "waiting");
    await page.evaluate(() => window.hear("alodbe saat kaç"));
    check("sabit komut anında cevaplanır", await until(page, () => window.said.length === 1) && !/Bakıyorum/.test(await page.evaluate(() => window.said[0])));
    check("cevaptan sonra adsız dinler", await wait(page, "awake"));
    await page.evaluate(() => window.hear("bugün günlerden ne"));
    check("adsız devam sorusu", await until(page, () => window.said.length === 2));
    await wait(page, "awake"); const before = await page.evaluate(() => window.said.length); await page.evaluate(() => window.hear("tekrar et"));
    check("tekrar et", await until(page, (n) => window.said.length > n && /2026|20\d\d/.test(window.said[n]), before) && !/🎙 tekrar/.test(await page.textContent("#voice-log")));
    await wait(page, "awake"); await page.uncheck("#voice-follow"); await page.evaluate(() => { window.said = []; window.hear("alodbe"); });
    check("yalnız ad: komut bekler", await wait(page, "awake"));
    await page.evaluate(() => { window.hold = 5000; window.hear("bana güzel bir şey söyle"); });
    check("model geç kalınca haber verir", await until(page, () => window.said[0] === "Bakıyorum."));
    check("konuşurken durum", await wait(page, "speaking"));
    await page.evaluate(() => window.hear("saat kaç")); await page.waitForTimeout(300);
    check("konuşurken adsız söz kesmez", (await phase(page)) === "speaking");
    await page.evaluate(() => window.hear("alodbe dur"));
    check("dur susturur", await wait(page, "waiting"));
    await page.waitForTimeout(1500);
    check("durdurulan cevap sonradan okunmaz", (await page.evaluate(() => window.said.length)) <= 2, await page.evaluate(() => window.said));
    await page.evaluate(() => { window.rec.onerror({ error: "not-allowed" }); });
    check("izin hatası gösterilir ve kapanır", /izni/.test(await page.textContent("#voice-status")) && (await phase(page)) === "off");
    const parts = await page.evaluate(async () => {
      const { Sentences, Endpointer } = await import("/static/voice.js"), a = [], b = [];
      const s = new Sentences((x) => a.push(x)); s.preview("Vanayı kapatın. Pencereyi"); s.preview("Vanayı kapatın. Pencereyi açın. 187"); s.finish("Vanayı kapatın. Pencereyi açın. 187'yi arayın.");
      const c = new Sentences((x) => b.push(x)); c.preview("Saat üç buçuk. Peki"); c.finish("Bunu bilmiyorum. Kaynak yok.");
      const ears = new Endpointer(), tone = (v) => new Float32Array(512).fill(v), got = [];
      for (let i = 0; i < 40; i += 1) got.push(ears.push(tone(0.002)));
      for (let i = 0; i < 1; i += 1) got.push(ears.push(tone(0.2)));
      for (let i = 0; i < 20; i += 1) got.push(ears.push(tone(0.002)));
      const click = got.filter(Boolean).length;
      for (let i = 0; i < 30; i += 1) got.push(ears.push(tone(0.1)));
      for (let i = 0; i < 25; i += 1) got.push(ears.push(tone(0.002)));
      const events = got.filter(Boolean);
      return { a, b, click, start: !!events[0]?.start, seconds: events[1]?.pcm.length / 16000, count: events.length, split: Sentences.split("Saat 14.30'da. Dr. notu\n- süt 3,5 TL\n- ekmek") };
    });
    check("akan cevap cümle cümle, tekrarsız", parts.a.join("|") === "Vanayı kapatın.|Pencereyi açın.|187'yi arayın.", parts.a);
    check("değişen cevap düzeltilir", parts.b.join("|") === "Saat üç buçuk.|Düzeltiyorum.|Bunu bilmiyorum.|Kaynak yok.", parts.b);
    check("tıklama sesi konuşma sayılmaz", parts.click === 0, parts);
    check("konuşma sonu bulunur", parts.start && parts.count === 2 && parts.seconds > 1.3 && parts.seconds < 2.2, parts);
    check("saat bölünmez", parts.split[0] === "Saat 14.30'da." && parts.split.at(-1) === "- ekmek", parts.split);
    check("sayfa hatası yok", !errors.length, errors);
  }
  {
    const { page, errors } = await setup(await browser.newContext({ viewport: { width: 1280, height: 850 } }), { mode: "local" });
    const reply = Buffer.alloc(44 + 3200); header(reply, 3200);
    const says = [], hears = [];
    await page.route("**/api/voice/warm", async (r) => { await new Promise((d) => setTimeout(d, 700)); r.fulfill({ json: {} }); });
    await page.route("**/api/voice/say", (r) => { says.push(r.request().postDataJSON().text); r.fulfill({ body: reply, contentType: "audio/wav" }); });
    await page.route("**/api/voice/hear**", (r) => { hears.push([r.request().url(), r.request().postDataBuffer().length]); r.fulfill({ json: hears.length === 1 ? { kind: "command", text: "saat kaç" } : { kind: "ignored", text: "" } }); });
    await page.click('#tabs button[data-tab="voice"]');
    check("yerel seste bulut onayı istenmez", !(await page.isVisible("#voice-consent")) && /yerel/.test(await page.textContent("#voice-status")));
    await page.click("#voice-talk");
    check("yüklenirken haber verir", await wait(page, "warming"));
    check("mikrofon sesi sunucuya gider", await (async () => { for (let i = 0; i < 60 && !hears.length; i += 1) await page.waitForTimeout(150); return hears.length > 0; })());
    check("PCM ve uyanık bilgisi", hears[0]?.[0].includes("awake=true") && hears[0][1] > 6000 && hears[0][1] <= 640000, hears[0]);
    check("cevap yerel sesle okunur", await until(page, () => /saat \d/.test(document.querySelector("#voice-log").textContent)) && /^Saat \d\d\.\d\d\.$/.test(says[0]) && (await page.evaluate(() => window.said.length)) === 0, says);
    if (shots) await page.screenshot({ path: `${shots}/ses-masaustu.png` });
    await page.click("#voice-stop"); check("kapatınca durur", await wait(page, "off"));
    check("yerel: sayfa hatası yok", !errors.length, errors);
  }
  {
    const { page } = await setup(await browser.newContext({ ...devices["iPhone 13"] }), { mode: "none" });
    await page.click("#menu-btn"); await page.click('#tabs button[data-tab="voice"]');
    await page.click("#voice-talk");
    check("mobil: kurulum yolu gösterilir", /WithVoice/.test(await page.textContent("#toast")));
    const wide = await page.evaluate(() => { const m = document.querySelector("main"); return m.scrollWidth - m.clientWidth; });
    check("mobil: taşma yok", wide <= 1, wide);
    await page.fill("#voice-text", "saat kaç"); await page.press("#voice-text", "Enter");
    check("mobil: yazılı komut sesli okunur", await until(page, () => window.said.length > 0));
    if (shots) await page.screenshot({ path: `${shots}/ses-mobil.png` });
  }
  await browser.close();
  fs.rmSync(path.dirname(mic), { recursive: true, force: true });
  console.log(`${ok.length}/${ok.length + fail.length} PASS`);
  process.exit(fail.length ? 1 : 0);
})().catch((e) => { console.error(e); process.exit(1); });
