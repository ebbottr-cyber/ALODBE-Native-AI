// ALODBE panel: tüm ekranlar gerçek backend API'lerine bağlıdır (sahte veri veya işlevsiz düğme yoktur).
import { Voice } from "/static/voice.js";
import { commerce } from "/static/commerce.js";
import { daily } from "/static/daily.js";

const $ = (id) => document.getElementById(id);
const GB = 1024 ** 3;
const STATE_TR = { idle: "Hazır", talking: "Konuşuyor", thinking: "Düşünüyor", working: "Çalışıyor", learning: "Öğreniyor",
  meeting: "Toplantıda", celebrating: "Kutluyor", resting: "Dinleniyor", waiting: "Onay bekliyor" };
const JOB_TR = { queued: "Kuyrukta", running: "Çalışıyor", paused: "Duraklatıldı", waiting_approval: "Onay bekliyor",
  done: "Tamamlandı", failed: "Başarısız", cancelled: "İptal" };
let employees = [];
let byId = {};
let conversationId = null;
let office = null;
let officeChat = { id: null, conversation: null };
let officeTimer = null;

function el(tag, attrs = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(attrs)) {
    if (value === undefined || value === null || value === false) continue;
    if (key === "class") node.className = value;
    else if (key.startsWith("on")) node.addEventListener(key.slice(2), value);
    else if (key === "checked" || key === "disabled" || key === "value") node[key] = value;
    else node.setAttribute(key, value);
  }
  for (const child of children.flat()) {
    if (child === null || child === undefined || child === false) continue;
    node.append(child instanceof Node ? child : document.createTextNode(String(child)));
  }
  return node;
}

function toast(text, error = false) {
  const box = $("toast");
  box.textContent = text;
  box.className = "toast" + (error ? " error" : "");
  clearTimeout(box.timer);
  box.timer = setTimeout(() => box.classList.add("hidden"), 7000);
}

async function api(path, method = "GET", body) {
  const options = { method, headers: {} };
  if (method !== "GET") {
    options.headers["X-ALODBE"] = "1";
    options.headers["Content-Type"] = "application/json";
    options.body = JSON.stringify(body ?? {});
  }
  const response = await fetch(path, options);
  if (response.status === 401) { location.href = "/login"; throw new Error("Giriş gerekli"); }
  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    const detail = Array.isArray(data.detail) ? data.detail.map((d) => d.msg).join("; ") : data.detail;
    throw new Error(detail || `Hata ${response.status}`);
  }
  return data;
}

async function run(button, task) {
  if (button) button.disabled = true;
  try { return await task(); } catch (err) { toast(err.message, true); return undefined; } finally { if (button) button.disabled = false; }
}
const act = (label, task, cls = "small secondary") => el("button", { class: cls, onclick: (e) => run(e.target, task) }, label);

const fmtTime = (t) => (t ? new Date(t * 1000).toLocaleString("tr-TR") : "—");
const fmtGB = (b) => (b / GB).toFixed(2) + " GB";
const name = (id) => (byId[id] ? byId[id].name : id || "—");
const swatch = (id) => el("span", { class: "swatch", title: name(id) }, "");

function table(id, headers, rows) {
  const node = $(id);
  node.replaceChildren(el("tr", {}, headers.map((h) => el("th", {}, h))),
    ...rows.map((cells) => el("tr", {}, cells.map((c) => el("td", {}, c)))));
  if (!rows.length) node.append(el("tr", {}, el("td", { class: "muted", colspan: String(headers.length) }, "Kayıt yok")));
}

function bar(value, warn = 85) {
  const outer = el("div", { class: "bar" });
  const inner = el("div");
  inner.style.width = Math.max(0, Math.min(100, value)).toFixed(1) + "%";
  if (value >= warn) inner.style.background = "var(--bad)";
  outer.append(inner);
  return outer;
}

function colorize(node, id) {
  const e = byId[id];
  if (e) { node.style.background = e.color; node.style.borderColor = e.accent; }
  return node;
}

function employeeOptions(select, { blank = null, specialistsOnly = false, value } = {}) {
  const list = specialistsOnly ? employees.filter((e) => e.level === "specialist") : employees;
  select.replaceChildren(...(blank !== null ? [el("option", { value: "" }, blank)] : []),
    ...list.map((e) => el("option", { value: e.id }, `${e.name} — ${e.title}`)));
  if (value !== undefined) select.value = value;
}

// -- ekranlar ---------------------------------------------------------------------
const loaders = {};
let current = "office";
function show(tab) {
  current = tab;
  document.querySelectorAll("#tabs button").forEach((b) => b.classList.toggle("active", b.dataset.tab === tab));
  document.querySelectorAll(".tab").forEach((t) => t.classList.toggle("active", t.id === "tab-" + tab));
  document.body.classList.remove("nav-open");
  if (office) office.setVisible(tab === "office");
  (loaders[tab] || (() => {}))();
}
document.querySelectorAll("#tabs button").forEach((button) => button.addEventListener("click", () => show(button.dataset.tab)));
$("menu-btn").addEventListener("click", () => document.body.classList.toggle("nav-open"));

loaders.commerce = commerce({ el, api, run, act, toast });
loaders.daily = daily({ el, api, run, act, toast, isOpen: () => current === "daily", notify: (r) => {
  toast("⏰ " + r.text);
  if ("Notification" in window && Notification.permission === "granted" && localStorage.getItem("alodbe.notify") === "yes") new Notification("ALODBE · Hatırlatıcı", { body: r.text, tag: "alodbe-r-" + r.id });
} });

// -- sağlık -----------------------------------------------------------------------
async function refreshHealth() {
  try {
    const h = await api("/api/health");
    $("version").textContent = "Native AI " + h.version;
    const model = h.model.state === "ready" ? `Model: ${h.model.model}` :
      h.model.runtime_available ? (h.model.default_model ? `Model hazır değil (${h.model.state})` : "Model kurulu değil") :
        "llama.cpp kurulu değil";
    $("health").textContent = `${h.status === "ok" ? "Çalışıyor" : "Sorunlu"} · ${model} · RAM ${fmtGB(h.ram.alodbe_bytes)}/${fmtGB(h.ram.budget_bytes)} · Sistem %${h.ram.system_percent.toFixed(0)}`;
    $("health").className = "pill " + (h.status === "ok" ? "ok" : "bad");
    $("model-note").textContent = h.model.state === "ready" ? "" : model;
    const pending = (await api("/api/approvals")).filter((a) => a.status === "pending").length;
    $("approval-count").textContent = pending;
    $("approval-count").classList.toggle("hidden", !pending);
  } catch (err) {
    $("health").textContent = "Bağlantı yok";
    $("health").className = "pill bad";
  }
}

// -- ses ----------------------------------------------------------------------------
const PHASES = { off: "🎙 Kapalı", warming: "🎙 Hazırlanıyor", waiting: "🎙 Hazır", hearing: "🎙 Duyuyor", awake: "🎙 Dinliyor", thinking: "🎙 Bakıyor", speaking: "🔊 Konuşuyor" };
async function voiceRequest(path, body, type) {
  const r = await fetch(path, { method: "POST", headers: { "X-ALODBE": "1", "Content-Type": type }, body });
  if (r.status === 401) location.href = "/login";
  if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail || `Yanıt alınamadı (${r.status})`);
  return r;
}
let voiceChat = { id: null, persona: null, at: 0 }, voiceStream = null;
const voice = new Voice({
  request: voiceRequest,
  onCommand: async (text) => {
    const persona = $("voice-persona").value || "emre";
    // Ardışık sorular aynı konuşmada kalır; on dakika sonra yeni konuşma açılır.
    if (voiceChat.persona !== persona || Date.now() - voiceChat.at > 600000) voiceChat = { id: null, persona, at: 0 };
    logVoice(`🎙 ${text}`);
    const spoken = voice.reply(persona, { ack: true });
    voiceStream = new AbortController();
    try {
      const r = await streamChat({ message: text, conversation_id: voiceChat.id, persona, voice: true }, $("voice-reply"), spoken.preview, voiceStream.signal);
      Object.assign(voiceChat, { id: r.conversation_id, at: Date.now() });
      logVoice(`${name(persona)}: ${r.reply}`);
      showHeard(`${name(persona)}: ${r.reply}`, true);
      spoken.finish(r.speech || r.reply);
    } catch (err) {
      spoken.cancel();
      if (err.name !== "AbortError") { toast(err.message, true); voice.speak("Şu anda cevap veremiyorum. Ayrıntı ekranda.", persona); }
    }
  },
  onStop: () => voiceStream?.abort(),
  onHeard: (text, final) => showHeard(text, final),
  onStatus: (s) => renderVoiceStatus(s),
});
let heardTimer = 0;
function showHeard(text, final) {
  const box = $("voice-live");
  box.textContent = text;
  box.classList.toggle("muted", !final);
  box.classList.remove("hidden");
  clearTimeout(heardTimer);
  heardTimer = setTimeout(() => box.classList.add("hidden"), final ? 12000 : 4000);
}
function logVoice(line) {
  const box = $("voice-log");
  box.textContent = (box.textContent + "\n" + line).trim().split("\n").slice(-30).join("\n");
}
function renderVoiceStatus(s) {
  if (!$("voice-status")) return;
  $("mic-btn").textContent = PHASES[s.phase];
  $("mic-btn").classList.toggle("live", !!s.listening);
  $("mic-btn").dataset.phase = s.phase;
  $("voice-consent").checked = s.consent;
  $("voice-consent-row").classList.toggle("hidden", s.mode !== "browser");
  $("voice-follow").checked = s.follow;
  $("wake-word").textContent = (s.wakeWord || "alodbe").toUpperCase();
  const listen = s.mode === "local" ? "yerel (ses bu sunucuda işlenir, saklanmaz)"
    : s.mode === "browser" ? `tarayıcı (ses buluta gidebilir) · Onay: ${s.consent ? "verildi" : "verilmedi"}${s.stt ? "" : " · bu tarayıcı desteklemiyor"}`
      : "kurulu değil. Sunucuda .\\UPDATE.ps1 -WithVoice çalıştırın";
  const mic = { off: "kapalı", warming: "ses modelleri yükleniyor, birkaç saniye bekleyin", waiting: `“${(s.wakeWord || "alodbe").toUpperCase()}” demenizi bekliyor`, hearing: "sizi duyuyor", awake: "komutunuzu bekliyor (ad söylemeden konuşun)", thinking: "cevap hazırlanıyor", speaking: "konuşuyor (“ALODBE, dur” diyerek kesebilirsiniz)" }[s.phase];
  $("voice-status").replaceChildren(
    el("div", {}, `Sesli komut: ${listen}`),
    el("div", {}, `Sesli cevap: ${s.tts ? s.turkishVoice || "Türkçe ses bulunamadı (Windows: Ayarlar → Saat ve dil → Konuşma → Türkçe ses ekleyin)" : "bu tarayıcıda yok"}`),
    el("div", {}, `Mikrofon: ${mic}`),
    s.error ? el("div", { class: "status-bad" }, s.error) : "");
}
const micTry = (fn) => fn().catch((err) => toast(err.message, true));
async function toggleMic() {
  if (voice.listening) voice.stop(); else await voice.start();
}
$("mic-btn").addEventListener("click", () => micTry(toggleMic));
$("voice-talk").addEventListener("click", () => micTry(() => voice.talk()));
$("voice-follow").addEventListener("change", (e) => { voice.follow = e.target.checked; });
$("voice-start").addEventListener("click", () => micTry(() => voice.start()));
$("voice-stop").addEventListener("click", () => { voice.stop(); voice.stopSpeaking(); });
$("voice-consent").addEventListener("change", (e) => { voice.consent = e.target.checked; if (!e.target.checked && voice.mode === "browser") voice.stop(); renderVoiceStatus(voice.status()); });
$("speak-replies").addEventListener("change", (e) => { voice.speakReplies = e.target.checked; });
$("voice-text-form").addEventListener("submit", (e) => { e.preventDefault(); const t = $("voice-text").value.trim(); if (t) { $("voice-text").value = ""; voice.stopSpeaking(); voice.command(t); } });
loaders.voice = async () => {
  const s = await api("/api/voice");
  voice.configure(s, employees);
  table("voice-profiles", ["Karakter", "Perde", "Hız", "Dil", ""], employees.map((e) => [e.name, e.voice.pitch, e.voice.rate, e.voice.lang,
    el("button", { class: "small secondary", onclick: () => { if (!voice.speak(`Merhaba, ben ${e.name}. ${e.title} olarak buradayım.`, e.id)) toast("Bu tarayıcıda ses sentezi yok", true); } }, "Dinle")]));
};

// -- sohbet -------------------------------------------------------------------------
function messageNode(role, text, meta = {}, persona) {
  const box = el("div", { class: "msg " + role }, role === "assistant" && persona ? el("div", { class: "who" }, name(persona)) : "", text);
  if (role === "assistant" && meta.id) {
    box.append(el("div", { class: "meta" },
      meta.latency ? `${(meta.latency / 1000).toFixed(1)} sn` : "",
      meta.rate ? "· " + meta.rate + " token/sn" : "",
      meta.memory && meta.memory.length ? `· hafıza: ${meta.memory.length}` : "",
      meta.feedback === 1 ? "· 👍" : meta.feedback === -1 ? "· 👎" : "",
      el("button", { title: "Faydalı", onclick: () => feedback(meta.id, true) }, "👍"),
      el("button", { title: "Faydalı değil", onclick: () => feedback(meta.id, false) }, "👎"),
      el("button", { title: "Yanlış cevabı düzelt (hata kaydı + ders)", onclick: () => correct(meta.id) }, "Düzelt"),
      el("button", { title: "Seslendir", onclick: () => voice.speak(text, persona) }, "🔊")));
  }
  return box;
}
function addMessage(container, role, text, meta, persona) {
  container.append(messageNode(role, text, meta, persona));
  container.scrollTop = container.scrollHeight;
}
async function feedback(id, positive) {
  const note = positive ? "" : (prompt("Neyi yanlış yaptı? (isteğe bağlı, ders olarak kaydedilir)") || "");
  await run(null, async () => { await api("/api/feedback", "POST", { message_id: id, positive, note }); toast("Geri bildirim kaydedildi."); });
}
async function correct(id) {
  const answer = prompt("Doğru cevap nedir? (hata kaydı, doğrulanmış bilgi ve ders oluşturulur)");
  if (!answer) return;
  await run(null, async () => { await api("/api/corrections", "POST", { message_id: id, correct_answer: answer }); toast("Düzeltme öğrenildi: benzer sorularda kullanılacak."); });
}
async function streamChat(body, container, onPreview = null, signal = undefined) {
  const response = await fetch("/api/chat/stream", { method: "POST",
    headers: { "X-ALODBE": "1", "Content-Type": "application/json" }, body: JSON.stringify(body), signal });
  if (response.status === 401) location.href = "/login";
  if (!response.ok) throw new Error("Yanıt alınamadı (" + response.status + ")");
  const preview = el("div", { class: "msg assistant muted" }, "Yanıt hazırlanıyor…");
  container.append(preview);
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  try {
    while (true) {
      const { value, done } = await reader.read();
      if (done) throw new Error("Yanıt akışı kesildi. Konuşma geçmişini kontrol edin.");
      buffer += decoder.decode(value, { stream: true });
      const lines = buffer.split("\n");
      buffer = lines.pop();
      for (const line of lines) {
        if (!line) continue;
        const event = JSON.parse(line);
        if (event.error) throw new Error(event.error);
        if (event.result) return event.result;
        preview.textContent = event.preview;
        onPreview?.(event.preview);
        container.scrollTop = container.scrollHeight;
      }
    }
  } finally { preview.remove(); reader.releaseLock(); }
}

async function sendChat(text, persona, convId, container, button) {
  addMessage(container, "user", text);
  return run(button, async () => {
    const aloud = voice.speakReplies && $("speak-replies").checked;
    if (aloud) voice.stopSpeaking();
    const spoken = aloud ? voice.reply(persona) : null;
    const r = await streamChat({ message: text, conversation_id: convId, persona }, container, spoken?.preview);
    addMessage(container, "assistant", r.reply, { id: r.message_id, latency: r.latency_ms, memory: r.used_memory, rate: r.metrics?.tokens_per_second }, persona);
    if (r.learned && r.learned.length) toast("Öğrenilen tercih: " + r.learned.map((l) => `${l.key}=${l.value}`).join(", "));
    if (r.errors_checked && r.errors_checked.some((x) => x.repeated)) toast("Uyarı: daha önce düzeltilmiş bir hata tekrarlandı (kaydedildi).", true);
    spoken?.finish(r.reply);
    refreshHealth();
    return r;
  });
}
$("chat-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const text = $("chat-input").value.trim();
  if (!text) return;
  $("chat-input").value = "";
  const r = await sendChat(text, $("persona").value, conversationId, $("messages"), $("send"));
  if (r) { conversationId = r.conversation_id; loadConversations(); }
});
$("chat-input").addEventListener("keydown", (event) => {
  if (event.key === "Enter" && !event.shiftKey) { event.preventDefault(); $("chat-form").requestSubmit(); }
});
$("new-chat").addEventListener("click", () => { conversationId = null; $("messages").replaceChildren(); });
$("persona").addEventListener("change", () => { conversationId = null; $("messages").replaceChildren(); });
async function loadConversations() {
  const list = await api("/api/conversations");
  $("conversations").replaceChildren(...(list.length ? list.map((c) => el("button", {
    class: "conv" + (c.id === conversationId ? " active" : ""),
    onclick: () => openConversation(c),
  }, el("strong", {}, name(c.persona)), " ", c.title, el("small", { class: "muted" }, ` · ${c.messages} mesaj`))) : [el("p", { class: "muted" }, "Henüz konuşma yok")]));
}
async function openConversation(c) {
  conversationId = c.id;
  if (byId[c.persona]) $("persona").value = c.persona;
  const history = await api(`/api/conversations/${c.id}`);
  $("messages").replaceChildren(...history.filter((m) => m.role === "user" || m.role === "assistant")
    .map((m) => messageNode(m.role, m.content, { id: m.id, feedback: m.feedback }, c.persona)));
  loadConversations();
}
loaders.chat = () => loadConversations();
function startChat(id) {
  $("persona").value = id;
  conversationId = null;
  $("messages").replaceChildren();
  show("chat");
}

// -- 3D ofis -----------------------------------------------------------------------
async function initOffice() {
  const stage = $("office-stage");
  const quality = localStorage.getItem("alodbe.quality") || (matchMedia("(max-width: 800px)").matches ? "low" : "medium");
  $("quality").value = quality;
  $("daymode").value = localStorage.getItem("alodbe.daymode") || "auto";
  const mod = await import("/static/office3d.js").catch((err) => { console.error(err); return null; });
  const onSelect = (id) => openOfficeChat(id);
  if (office) office.dispose();
  if (mod && mod.webglAvailable()) {
    try {
      office = new mod.Office3D(stage, employees, { quality, onSelect });
      $("office-mode").textContent = "3D (WebGL) · sürükle: döndür · tekerlek/iki parmak: yakınlaştır · karaktere tıkla: özel sohbet";
      document.body.dataset.office = "webgl";
    } catch (err) {
      console.error(err);
      office = null;
    }
  }
  if (!office) {
    office = mod ? new mod.Office2D(stage, employees, { onSelect }) : null;
    $("office-mode").textContent = "WebGL kullanılamıyor: 2D yedek görünüm (aynı gerçek durum verisi)";
    document.body.dataset.office = "2d";
  }
  if (office) office.setDayMode($("daymode").value);
  window.ALODBE_OFFICE = {
    get mode() { return document.body.dataset.office; },
    screenPosition: (id) => office && office.screenPosition(id),
    frames: () => (office && office.frames) || 0,
    sampleColors: () => (office && office.sampleColors ? office.sampleColors() : 0),
    last: null,
  };
  pollOffice();
}
$("quality").addEventListener("change", (e) => { localStorage.setItem("alodbe.quality", e.target.value); initOffice(); });
$("daymode").addEventListener("change", (e) => { localStorage.setItem("alodbe.daymode", e.target.value); if (office) office.setDayMode(e.target.value); });

async function pollOffice() {
  clearTimeout(officeTimer);
  try {
    if (current === "office" && !document.hidden) {
      const state = await api("/api/office/state");
      if (office) office.update(state);
      window.ALODBE_OFFICE.last = state;
      renderRoster(state);
      const open = state.jobs.filter((j) => ["queued", "running", "waiting_approval"].includes(j.status)).length;
      $("task-count").textContent = open;
      $("task-count").classList.toggle("hidden", !open);
      if (officeChat.id) {
        const c = state.characters.find((x) => x.employee === officeChat.id);
        if (c) $("oc-state").textContent = `${STATE_TR[c.state] || c.state}${c.detail ? " — " + c.detail : ""}`;
      }
    }
  } catch (err) {
    $("office-mode").textContent = "Ofis durumu alınamadı: " + err.message;
  }
  officeTimer = setTimeout(pollOffice, 2000);
}

function renderRoster(state) {
  $("office-roster").replaceChildren(...state.characters.map((c) => {
    const chip = el("button", { class: "chip", "data-employee": c.employee, "data-state": c.state, title: c.detail || "",
      onclick: () => { if (office) office.focus(c.employee); openOfficeChat(c.employee); } },
    colorize(el("span", { class: "swatch" }), c.employee), `${c.name} · ${STATE_TR[c.state] || c.state}`);
    return chip;
  }));
}

async function openOfficeChat(id) {
  const e = byId[id];
  if (!e) return;
  if (officeChat.id !== id) { officeChat = { id, conversation: null }; $("oc-messages").replaceChildren(); }
  colorize($("oc-swatch"), id);
  $("oc-name").textContent = e.name;
  $("oc-title").textContent = e.title;
  $("oc-state").textContent = "";
  $("office-chat").classList.remove("hidden");
  $("office-chat").dataset.employee = id;
  $("oc-input").focus();
}
$("oc-close").addEventListener("click", () => { $("office-chat").classList.add("hidden"); officeChat = { id: null, conversation: null }; });
$("oc-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const text = $("oc-input").value.trim();
  if (!text || !officeChat.id) return;
  $("oc-input").value = "";
  const r = await sendChat(text, officeChat.id, officeChat.conversation, $("oc-messages"), $("oc-send"));
  if (r) officeChat.conversation = r.conversation_id;
  pollOffice();
});
$("oc-input").addEventListener("keydown", (event) => {
  if (event.key === "Enter" && !event.shiftKey) { event.preventDefault(); $("oc-form").requestSubmit(); }
});
loaders.office = () => pollOffice();

// -- çalışanlar ---------------------------------------------------------------------
loaders.staff = async () => {
  const staff = await api("/api/employees");
  $("staff").replaceChildren(...staff.map((e) => {
    const p = e.performance;
    return el("div", { class: "card staff-card" },
      el("div", { class: "row" }, colorize(el("span", { class: "swatch big" }), e.id),
        el("div", {}, el("h3", {}, e.name), el("small", { class: "muted" }, `${e.title} · ${e.gender} · ${e.level === "director" ? "Genel yönetici" : e.level === "deputy" ? "Yönetici yardımcısı" : "Uzman"}`))),
      el("p", {}, e.personality),
      el("p", { class: "muted" }, "Uzmanlık: " + e.expertise.join(", ")),
      el("p", {}, `Durum: ${STATE_TR[e.state.state] || e.state.state}${e.state.detail ? " — " + e.state.detail : ""}`),
      el("p", { class: "muted" }, `Cevap: ${p.answers} · Görev: ${p.jobs_done} tamam / ${p.jobs_failed} başarısız · Düzeltme: ${p.corrections} · Uzman hafızası: ${e.expert_facts} bilgi`),
      el("div", { class: "row" },
        el("button", { class: "small", onclick: () => startChat(e.id) }, "Sohbet"),
        el("button", { class: "small secondary", onclick: () => { show("office"); if (office) office.focus(e.id); openOfficeChat(e.id); } }, "Ofiste göster"),
        e.level === "specialist" ? el("button", { class: "small secondary", onclick: () => { $("t-assignee").value = e.id; show("tasks"); $("t-goal").focus(); } }, "Görev ver") : ""));
  }));
};

// -- toplantılar --------------------------------------------------------------------
let meetingTimer = null;
loaders.meetings = async () => {
  const list = await api("/api/meetings");
  table("meetings", ["#", "Konu", "Düzenleyen", "Katılımcılar", "Durum", ""], list.map((m) => [m.id, m.topic, name(m.organizer),
    m.participants.map(name).join(", "), m.status, el("button", { class: "small secondary", onclick: () => openMeeting(m.id) }, "Aç")]));
};
async function openMeeting(id) {
  clearTimeout(meetingTimer);
  const m = await api(`/api/meetings/${id}`);
  $("meeting-title").textContent = `Toplantı #${m.id}: ${m.topic}`;
  $("meeting-detail").className = "";
  $("meeting-detail").replaceChildren(
    el("p", { class: "muted" }, `Durum: ${m.status} · Düzenleyen: ${name(m.organizer)} · ${fmtTime(m.created_at)}`),
    ...m.messages.map((x) => el("div", { class: "msg assistant" }, el("div", { class: "who" }, name(x.employee)), x.content)),
    m.summary ? el("div", { class: "card" }, el("h3", {}, "Karar ve aksiyonlar"), el("pre", {}, m.summary)) : "",
    m.error ? el("p", { class: "status-bad" }, m.error) : "");
  if (m.status === "running" || m.status === "planned") meetingTimer = setTimeout(() => { if (current === "meetings") { openMeeting(id); loaders.meetings(); } }, 3000);
}
$("meeting-form").addEventListener("submit", (e) => { e.preventDefault(); run(e.submitter, async () => {
  const participants = [...document.querySelectorAll("#m-participants input:checked")].map((x) => x.value);
  const m = await api("/api/meetings", "POST", { topic: $("m-topic").value, participants, organizer: $("m-organizer").value });
  toast("Toplantı başladı; karakterler toplantı salonuna gidiyor.");
  $("m-topic").value = "";
  loaders.meetings();
  openMeeting(m.id);
}); });

// -- görevler -----------------------------------------------------------------------
let taskTimer = null;
loaders.tasks = async () => {
  clearTimeout(taskTimer);
  const data = await api("/api/tasks" + ($("t-filter").value ? "?status=" + $("t-filter").value : ""));
  const s = data.status;
  $("task-status").replaceChildren(
    el("div", {}, `İşçi: ${s.worker_alive ? "çalışıyor" : "durmuş"} · Şu anki görev: ${s.current ? "#" + s.current : "yok"}`),
    el("div", {}, "Sayılar: " + (Object.entries(s.counts).map(([k, v]) => `${JOB_TR[k] || k}: ${v}`).join(" · ") || "görev yok")),
    s.blocked_reason ? el("div", { class: "status-warn" }, "Bekletme nedeni: " + s.blocked_reason) : "",
    el("div", { class: "muted" }, `Kendi oluşturduğu görevler: ${s.self_tasks_enabled ? "açık (otonom mod)" : "kapalı"}`));
  table("tasks", ["#", "Hedef", "Öncelik", "Durum", "Alt görevler", "Oluşturan", ""], data.jobs.map((j) => {
    const buttons = [el("button", { class: "small secondary", onclick: () => openTask(j.id) }, "Aç")];
    const action = (a, label) => act(label, async () => { await api(`/api/tasks/${j.id}/${a}`, "POST"); loaders.tasks(); });
    if (["queued", "running", "waiting_approval"].includes(j.status)) buttons.push(action("pause", "Duraklat"));
    if (j.status === "paused") buttons.push(action("resume", "Devam"));
    if (!["done", "failed", "cancelled"].includes(j.status)) buttons.push(action("cancel", "İptal"));
    if (["failed", "cancelled"].includes(j.status)) buttons.push(action("retry", "Yeniden dene"));
    return [j.id, j.title, j.priority, el("span", { class: "st st-" + j.status }, JOB_TR[j.status] || j.status),
      j.subtasks.map((x) => `${name(x.assignee)}: ${JOB_TR[x.status] || x.status}`).join(" · ") || "—", j.created_by, buttons];
  }));
  if (data.jobs.some((j) => ["queued", "running", "waiting_approval"].includes(j.status))) taskTimer = setTimeout(() => { if (current === "tasks") loaders.tasks(); }, 4000);
};
async function openTask(id) {
  const j = await api(`/api/tasks/${id}`);
  $("task-title").textContent = `Görev #${j.id}: ${j.title}`;
  $("task-detail").className = "";
  $("task-detail").replaceChildren(
    el("p", { class: "muted" }, `Durum: ${JOB_TR[j.status] || j.status} · Deneme: ${j.attempts}/${j.max_attempts} · Oluşturma: ${fmtTime(j.created_at)}${j.finished_at ? " · Bitiş: " + fmtTime(j.finished_at) : ""}${j.repeat_seconds ? ` · Tekrar: ${j.repeat_seconds / 3600} saatte bir` : ""}`),
    j.error ? el("p", { class: "status-bad" }, j.error) : "",
    el("table", {}, el("tr", {}, ["Uzman", "Alt görev", "Durum", "Sonuç"].map((h) => el("th", {}, h))),
      ...j.subtasks.map((x) => el("tr", {}, el("td", {}, name(x.assignee)), el("td", {}, x.title), el("td", {}, JOB_TR[x.status] || x.status),
        el("td", {}, el("pre", {}, x.result || x.error || "—"))))),
    j.status === "waiting_approval" ? el("p", { class: "status-warn" }, "Bu görev Güvenlik ekranında onayınızı bekliyor.") : "",
    j.result ? el("pre", {}, j.result) : "");
}
$("t-filter").addEventListener("change", () => loaders.tasks());
$("task-form").addEventListener("submit", (e) => { e.preventDefault(); run(e.submitter, async () => {
  const delay = $("t-delay").value ? Number($("t-delay").value) : null;
  const repeat = $("t-repeat").value ? Number($("t-repeat").value) : null;
  const j = await api("/api/tasks", "POST", { goal: $("t-goal").value, priority: Number($("t-priority").value),
    assignee: $("t-assignee").value || null, delay_minutes: delay, repeat_hours: repeat });
  toast(`Görev #${j.id} kuyruğa alındı.`);
  $("t-goal").value = "";
  loaders.tasks();
}); });

// -- hafıza -------------------------------------------------------------------------
loaders.memory = async () => {
  const q = $("fact-search").value.trim();
  const scope = $("fact-filter-scope").value;
  const facts = await api("/api/memory/facts" + (q ? "?q=" + encodeURIComponent(q) : scope ? "?scope=" + scope : ""));
  table("facts", ["#", "Bilgi", "Tür / kapsam", "Kaynak · güven", ""], facts.map((f) => [f.id, f.content,
    `${f.memory_type} · ${f.scope === "employee" ? "uzman: " + name(f.owner) : f.scope}${f.expires_at ? " · bitiş " + fmtTime(f.expires_at) : ""}`,
    `${f.source} · ${(f.confidence * 100).toFixed(0)}%${f.verified ? " · doğrulandı" : ""}`,
    [act("Düzelt", async () => {
      const text = prompt("Bilginin doğru hali:", f.content);
      if (!text || text === f.content) return;
      const r = await api(`/api/memory/facts/${f.id}`, "PUT", { content: text, source: "kullanıcı düzeltmesi (panel)" });
      toast(`Yeni sürüm #${r.id}; eski sürüm geçmişte saklandı.`); loaders.memory();
    }),
    act("Geçmiş", async () => {
      const h = await api(`/api/memory/facts/${f.id}/history`);
      alert(h.map((x) => `#${x.id} ${x.active ? "(etkin)" : "(eski)"} ${x.content}\n  kaynak: ${x.source} · ${fmtTime(x.created_at)}`).join("\n"));
    }),
    act("Sil", async () => { if (!confirm("Bu bilgi silinsin mi? (pasifleştirilir)")) return; await api(`/api/memory/facts/${f.id}`, "DELETE"); loaders.memory(); })]]));
  const prefs = await api("/api/preferences");
  table("prefs", ["Anahtar", "Değer", "Kaynak"], prefs.map((p) => [p.key, p.value, p.source]));
  const conflicts = await api("/api/memory/conflicts");
  table("conflicts", ["#", "Bilgi A", "Bilgi B", "Neden", ""], conflicts.map((c) => [c.id, `#${c.fact_a} ${c.a ? c.a.content : ""}`, `#${c.fact_b} ${c.b ? c.b.content : ""}`, c.reason,
    [act("A doğru", async () => { await api(`/api/memory/conflicts/${c.id}`, "POST", { keep: c.fact_a }); loaders.memory(); }),
      act("B doğru", async () => { await api(`/api/memory/conflicts/${c.id}`, "POST", { keep: c.fact_b }); loaders.memory(); }),
      act("İkisi de geçerli", async () => { await api(`/api/memory/conflicts/${c.id}`, "POST", { keep: null }); loaders.memory(); })]]));
  const stats = await api("/api/memory/stats");
  $("memory-stats").replaceChildren(
    el("div", {}, "Türler: " + (stats.by_type.map((x) => `${x.memory_type}: ${x.n}`).join(" · ") || "—")),
    el("div", {}, "Kapsamlar: " + (stats.by_scope.map((x) => `${x.scope}${x.owner ? "/" + name(x.owner) : ""}: ${x.n}`).join(" · ") || "—")),
    el("div", { class: "muted" }, `Mesaj: ${stats.counts.messages} · Ders: ${stats.counts.lessons} · Hata: ${stats.counts.errors ?? 0}`));
};
$("fact-search-btn").addEventListener("click", () => run(null, loaders.memory));
$("fact-form").addEventListener("submit", (e) => { e.preventDefault(); run(e.submitter, async () => {
  const hours = $("fact-hours").value ? Number($("fact-hours").value) : null;
  const scope = $("fact-scope").value;
  const r = await api("/api/memory/facts", "POST", { content: $("fact-content").value, source: $("fact-source").value,
    memory_type: $("fact-type").value, scope, owner: scope === "employee" ? $("fact-owner").value : null, short_term_hours: hours });
  $("fact-content").value = "";
  toast(r.conflicts.length ? `Bilgi kaydedildi; ${r.conflicts.length} olası çelişki bulundu (aşağıda).` : "Bilgi kaydedildi");
  loaders.memory();
}); });
$("pref-form").addEventListener("submit", (e) => { e.preventDefault(); run(e.submitter, async () => {
  await api("/api/preferences", "POST", { key: $("pref-key").value, value: $("pref-value").value });
  toast("Tercih kaydedildi"); loaders.memory(); }); });

// -- akademi v2: eğitim onay merkezi ve seviye sınavları --------------------------------
const PACK_TR = { pending: "Onay bekliyor", approved: "Onaylandı", rejected: "Reddedildi", rolled_back: "Geri alındı" };
const RUN_TR = { queued: "Sırada", running: "Çalışıyor", done: "Bitti", failed: "Başarısız", cancelled: "İptal" };
const KIND_TR = { fact: "bilgi", qa: "soru-cevap", scenario: "senaryo", error: "hata", decision: "karar" };
const agentName = (id) => (id === "ortak" ? "Ortak eğitim" : name(id));
const pct = (v) => (v === null || v === undefined ? "—" : `%${Math.round(v * 100)}`);

const modeNotes = {
  fast: "Kısa yanıtlar, son 4 mesaj ve 2 hafıza kaydı.",
  balanced: "Mevcut model ayarları, son 10 mesaj ve 5 hafıza kaydı.",
  training: "Konu araması, son 14 mesaj ve 8 hafıza kaydı."
};
let modeTimer;
async function loadModes() {
  clearTimeout(modeTimer);
  const data = await api("/api/work-mode");
  if (current !== "modes") return;
  const { active, night, next, metrics: m } = data;
  $("mode-cards").replaceChildren(...Object.entries(data.profiles).map(([key, profile]) => {
    const selected = key === data.profile;
    return el("button", { class: "mode-card", "aria-pressed": String(selected),
      disabled: !!active, onclick: e => run(e.currentTarget, async () => {
        if (selected) return;
        await api("/api/work-mode/profile", "POST", { profile: key });
        await loadModes(); refreshHealth(); toast("Profil kaydedildi.");
      }) }, el("strong", {}, profile.name, selected ? "  ✓" : ""),
      el("span", {}, modeNotes[key]),
      el("small", {}, "En fazla " + profile.threads + " iş parçacığı · " + profile.context + " bağlam · " + profile.max_tokens + " yanıt tokeni"));
  }));
  $("mode-metrics").replaceChildren(
    el("strong", {}, m.tokens_per_second ? m.tokens_per_second + " token/sn" : "Henüz hız ölçümü yok"),
    el("p", {}, m.model ? m.model + " · " + (m.latency_ms / 1000).toFixed(2) + " sn · " +
      (m.rate_type === "generation" ? "üretim hızı" : "istek ortalaması") : "İlk model yanıtından sonra burada görünür."));
  $("mode-cache").textContent = "Hafıza aramaları · " + data.cache_hits + " önbellekten / " +
    (data.cache_hits + data.cache_misses) + " toplam";
  $("mode-night").checked = night.enabled;
  $("mode-night-info").textContent = "30 günlük plan · Her uzman için gecede bir çalışma ve seviye sınavı. Başlangıçlar arasında en az 15 dakika var. Son sınav " + (night.last_day || "yok") + ".";
  notifyState();
  $("mode-practice").disabled = !!active || !next;
  $("mode-next").textContent = active ? agentName(active.agent) + " · Seviye " + active.level +
    " · " + active.answered + "/" + active.total + " soru"
    : next ? agentName(next.agent) + " · Seviye " + next.level +
      (next.previous_score == null ? " · İlk sınav" : " · Tekrar (önceki " + pct(next.previous_score) + ")") :
      "Çalışılacak seviye yok. Akademi ekranından paket onaylarını kontrol edin.";
  table("mode-results", ["Ajan", "Seviye", "Önceki", "Sonuç", "Değişim", "Bitiş"],
    data.comparisons.map(r => [agentName(r.agent), r.level, pct(r.before_score), pct(r.score),
      r.delta == null ? "—" : (r.delta > 0 ? "+" : "") + r.delta + " puan", fmtTime(r.finished_at)]));
  if (active) modeTimer = setTimeout(() => loaders.modes(), 3500);
}
loaders.modes = () => run(null, async () => { await loadModes(); await showReports(); });
$("mode-night").addEventListener("change", e => run(e.target, async () => {
  try { await api("/api/work-mode/night", "POST", { enabled: e.target.checked }); }
  finally { await loadModes(); }
}));
$("mode-practice").addEventListener("click", () => run(null, async () => {
  $("mode-practice").disabled = true;
  try { await api("/api/work-mode/practice", "POST"); toast("Çalışma sıraya alındı."); }
  finally { await loadModes(); }
}));
$("mode-refresh").addEventListener("click", loaders.modes);
$("mode-academy").addEventListener("click", () => show("academy"));
$("mode-bench").addEventListener("click", () => show("models"));

async function loadTraining() {
  const [st, packs, exams, plans] = await Promise.all([api("/api/academy/v2/status"), api("/api/academy/v2/packs"),
    api("/api/academy/v2/exams"), api("/api/academy/v2/retraining")]);
  $("training-status").textContent = `Paketler: ${Object.entries(st.packs).map(([k, n]) => `${PACK_TR[k] || k}: ${n}`).join(" · ") || "yok"}` +
    ` · Sınav sorusu: ${st.questions} · Açık tekrar planı: ${st.open_retraining} · Öğrenme: ${st.fine_tuning}`;
  table("training-packs", ["", "Ajan", "Konu", "Yeni kayıt", "Türler", "Kaynaklar", "Çelişki", "Sınav", "Durum", ""], packs.map((p) => [
    p.new_items ? el("input", { type: "checkbox", class: "pack-check", value: p.id, "aria-label": p.id }) : "",
    p.agent_name, p.title, String(p.new_items),
    Object.entries(p.by_kind).filter(([, n]) => n).map(([k, n]) => `${KIND_TR[k]} ${n}`).join(" · "),
    el("details", {}, el("summary", {}, `${p.sources.length} kaynak`), el("ul", {}, p.sources.map((s) => el("li", {}, s)))),
    String(p.conflicts),
    p.exam ? `Seviye ${p.exam.reached_level}/5` : "—",
    PACK_TR[p.status] || p.status,
    act("İncele", () => openPack(p))]));
  const chosen = $("exam-agent").value;
  employeeOptions($("exam-agent"));
  $("exam-agent").prepend(el("option", { value: "ortak" }, "Ortak eğitim (EMRE cevaplar)"));
  $("exam-agent").value = chosen || "ortak";
  table("exam-summary", ["Ajan", "Ulaşılan seviye", "S1", "S2", "S3", "S4", "S5"], exams.summary.map((s) => [s.name, `${s.reached_level}/5`,
    ...[1, 2, 3, 4, 5].map((lv) => { const l = s.levels[lv]; return l.score === null ? `${l.questions} soru · yapılmadı` : `${pct(l.score)} ${l.passed ? "✓ geçti" : "✗ kaldı"}`; })]));
  table("exam-runs", ["#", "Ajan", "Seviye", "Durum", "Cevaplanan", "Doğru", "Puan", "Sonuç", "Bitiş", ""], exams.runs.map((r) => [r.id, agentName(r.agent), r.level,
    RUN_TR[r.status] || r.status, `${r.answered}/${r.total}`, r.correct, r.status === "done" ? pct(r.score) : "—",
    r.status === "done" ? (r.passed ? "Geçti" : "Kaldı") : (r.error || "—"), fmtTime(r.finished_at),
    ["queued", "running"].includes(r.status) ? act("İptal", async () => { await api(`/api/academy/v2/exams/${r.id}/cancel`, "POST"); loadTraining(); })
      : act("Cevaplar", () => openRun(r.id))]));
  table("retraining", ["Ajan", "Seviye", "Konu", "Kalınan soru", "İlgili eğitim kaydı", "Oluşturma"], plans.map((p) => [agentName(p.agent), p.level, p.topic,
    p.items.sorular.length, p.items.egitim_kayitlari.length, fmtTime(p.created_at)]));
}

async function openPack(p) {
  const items = await api(`/api/academy/v2/packs/${encodeURIComponent(p.id)}/items`);
  $("training-items").classList.remove("hidden");
  $("training-items-title").textContent = `${p.agent_name} · ${p.title} (${items.length} kayıt)`;
  table("training-item-list", ["Seviye", "Tür", "Konu", "İçerik", "Kaynak · doğrulama", "Çelişki", "Durum", ""], items.map((i) => [i.level, KIND_TR[i.kind], i.topic,
    i.content, `${i.source} · ${i.verification}`, i.conflict || "—", PACK_TR[i.status] || i.status,
    i.status === "pending" ? act("Reddet", async () => { await api(`/api/academy/v2/items/${encodeURIComponent(i.id)}/reject`, "POST"); await loadTraining(); openPack(p); }) : ""]));
  $("training-items").scrollIntoView({ behavior: "smooth" });
}

async function openRun(id) {
  const r = await api(`/api/academy/v2/exams/${id}`);
  $("exam-detail").classList.remove("hidden");
  $("exam-detail-title").textContent = `Sınav #${r.id} · ${agentName(r.agent)} · seviye ${r.level} · ${r.status === "done" ? pct(r.score) : RUN_TR[r.status]}`;
  table("exam-answers", ["Konu", "Soru", "Cevap", "Eşleşme", "Sonuç"], r.answers.map((a) => [a.topic, a.question, a.answer,
    `${a.hits}/${JSON.parse(a.keywords).length} (gereken ${a.min_hits})`, a.correct ? "Doğru" : "Yanlış"]));
}

const selectedPacks = () => [...document.querySelectorAll(".pack-check:checked")].map((c) => c.value);
$("training-all").addEventListener("click", () => document.querySelectorAll(".pack-check").forEach((c) => { c.checked = true; }));
$("training-approve").addEventListener("click", (e) => run(e.target, async () => {
  const packs = selectedPacks();
  if (!packs.length) throw new Error("Önce paket seçin");
  if (!confirm(`${packs.length} paketteki onay bekleyen kayıtlar ilgili ajanların etkin hafızasına yazılacak. Onaylıyor musunuz?`)) return;
  const r = await api("/api/academy/v2/approve", "POST", { packs });
  toast(`Onaylandı: ${r.facts_written} kayıt hafızaya yazıldı`); loadTraining();
}));
$("training-reject").addEventListener("click", (e) => run(e.target, async () => {
  const packs = selectedPacks();
  if (!packs.length) throw new Error("Önce paket seçin");
  if (!confirm(`${packs.length} paketteki onay bekleyen kayıtlar reddedilecek. Emin misiniz?`)) return;
  await api("/api/academy/v2/reject", "POST", { packs }); toast("Reddedildi"); loadTraining();
}));
$("training-items-close").addEventListener("click", () => $("training-items").classList.add("hidden"));
$("exam-form").addEventListener("submit", (e) => { e.preventDefault(); run(e.submitter, async () => {
  const level = $("exam-level").value ? Number($("exam-level").value) : null;
  const runs = await api("/api/academy/v2/exams", "POST", { agent: $("exam-agent").value, level });
  toast(`${runs.length} sınav sıraya alındı`); loadTraining();
}); });
$("weekly-btn").addEventListener("click", (e) => run(e.target, async () => {
  const r = await api("/api/academy/v2/weekly-report", "POST");
  $("weekly-report").textContent = r.content; $("weekly-report").classList.remove("hidden");
}));

// -- akademi ------------------------------------------------------------------------
loaders.academy = async () => {
  loadTraining().catch((err) => toast(err.message, true));
  const a = await api("/api/academy");
  table("research", ["#", "Konu", "Kaynak", "Güvenilirlik", "Uzman", "Durum", ""], a.research.map((r) => [r.id, r.topic, r.source,
    r.reliability != null ? `${Math.round(r.reliability * 100)}%` : "—", name(r.employee), r.status,
    r.status === "collected" ? [act("Doğrula", async () => { await api(`/api/academy/research/${r.id}/verify`, "POST", { verified: true, note: "Panelden doğrulandı" }); loaders.academy(); }, "small"),
      act("Reddet", async () => { await api(`/api/academy/research/${r.id}/verify`, "POST", { verified: false, note: "Panelden reddedildi" }); loaders.academy(); })] : ""]));
  table("events", ["Zaman", "Aşama", "Konu"], a.events.map((e) => [fmtTime(e.created_at), e.stage, e.subject]));
  const programs = await api("/api/academy/programs");
  table("programs", ["Uzman", "Konu", "Hedef", "Doğrulanmış bilgi", "Bekleyen", "Durum", ""], programs.map((p) => [name(p.employee), p.topic, p.goal,
    p.verified_facts, p.pending_items, p.status,
    ["active", "paused", "done"].filter((s) => s !== p.status).map((s) => act({ active: "Etkinleştir", paused: "Duraklat", done: "Tamamla" }[s],
      async () => { await api(`/api/academy/programs/${p.id}/status`, "POST", { status: s }); loaders.academy(); }))]));
};
$("research-form").addEventListener("submit", (e) => { e.preventDefault(); run(e.submitter, async () => {
  const r = await api("/api/academy/research", "POST", { topic: $("r-topic").value, employee: $("r-employee").value });
  toast(r.status === "approval" ? "Araştırma Güvenlik ekranında onayınızı bekliyor." : r.output, r.status === "denied" || r.status === "error");
  loaders.academy(); refreshHealth();
}); });
$("doc-form").addEventListener("submit", (e) => { e.preventDefault(); run(e.submitter, async () => {
  const file = $("doc-file").files[0];
  if (!file) return;
  if (file.size > 300 * 1024) throw new Error("Doküman 300 KB sınırından büyük");
  const content = await file.text();
  const r = await api("/api/academy/documents", "POST", { filename: file.name, content, topic: $("doc-topic").value, employee: $("doc-employee").value || null });
  toast(`${r.chunks} parça alındı; doğrulama bekliyor.`);
  loaders.academy();
}); });
$("knowledge-form").addEventListener("submit", (e) => { e.preventDefault(); run(e.submitter, async () => {
  const r = await api("/api/academy/knowledge", "POST", { topic: $("k-topic").value, content: $("k-content").value, source: $("k-source").value });
  toast(`Kayıt #${r.id}: ${r.status}`); loaders.academy(); }); });
$("program-form").addEventListener("submit", (e) => { e.preventDefault(); run(e.submitter, async () => {
  await api("/api/academy/programs", "POST", { employee: $("p-employee").value, topic: $("p-topic").value, goal: $("p-goal").value });
  $("p-topic").value = ""; $("p-goal").value = ""; loaders.academy(); }); });
$("report-btn").addEventListener("click", (e) => run(e.target, async () => { $("report").textContent = (await api("/api/reports/daily")).content; }));
$("dataset-btn").addEventListener("click", (e) => run(e.target, async () => {
  const m = await api("/api/modellab/export", "POST"); toast(`Veri seti: ${m.train_rows} eğitim + ${m.holdout_rows} holdout satırı`); }));

// -- hatalar ve dersler ------------------------------------------------------------
loaders.errors = async () => {
  const data = await api("/api/errors");
  table("errors", ["#", "Uzman", "Soru", "Yanlış cevap", "Doğru cevap", "Önlendi", "Tekrarlandı"], data.errors.map((x) => [x.id, name(x.employee), x.question,
    x.wrong_answer.slice(0, 300), x.correct_answer, x.prevented_count, x.repeat_count]));
  table("lessons", ["Tür", "Uzman", "Görev", "Ders", "Zaman"], data.lessons.map((l) => [l.kind === "success" ? "Başarılı yöntem" : "Hata",
    name(l.employee), l.task, l.lesson, fmtTime(l.created_at)]));
};
$("improve-btn").addEventListener("click", (e) => run(e.target, async () => {
  const proposals = await api("/api/academy/improve", "POST");
  toast(proposals.length ? `${proposals.length} taslak beceri önerildi (Beceriler ekranında test edin).` : "Yeni öneri yok.");
}));

// -- beceriler ----------------------------------------------------------------------
const skillButtons = (s) => {
  const step = (action, label, cls) => act(label, async () => { const r = await api(`/api/academy/skills/${s.id}/${action}`, "POST"); toast(`Beceri durumu: ${r.status}`); loaders.skills(); }, cls);
  const buttons = [];
  if (["draft", "failed", "tested"].includes(s.status)) buttons.push(step("test", "İzole test"));
  if (s.status === "tested") buttons.push(step("approve", "Onayla", "small"));
  if (s.status === "approved") buttons.push(step("activate", "Kullanıma al", "small"));
  if (s.status === "active") buttons.push(act("Geri al", async () => { await api(`/api/academy/skills/rollback/${encodeURIComponent(s.name)}`, "POST"); toast("Geri alındı"); loaders.skills(); }));
  return buttons;
};
loaders.skills = async () => {
  const a = await api("/api/academy");
  table("skills", ["Ad", "Sürüm", "Kaynak", "Uzman", "Durum", "Test", ""], a.skills.map((s) => [s.name, s.version, s.origin || "user", name(s.employee), s.status,
    s.evaluation ? `${s.evaluation.gecen}/${s.evaluation.toplam}` : "—", skillButtons(s)]));
};
$("skill-form").addEventListener("submit", (e) => { e.preventDefault(); run(e.submitter, async () => {
  const split = (v) => v.split(",").map((s) => s.trim()).filter(Boolean);
  await api("/api/academy/skills", "POST", { name: $("s-name").value, description: $("s-desc").value, procedure: $("s-proc").value,
    triggers: split($("s-triggers").value), tests: [{ girdi: $("s-test-in").value, beklenen: split($("s-test-exp").value) }] });
  toast("Beceri taslağı oluşturuldu; izole testten geçmeden kullanılmaz."); loaders.skills(); }); });
$("skill-draft-form").addEventListener("submit", (e) => { e.preventDefault(); run(e.submitter, async () => {
  await api("/api/academy/skills/draft", "POST", { topic: $("sd-topic").value }); toast("Model taslağı oluşturuldu"); loaders.skills(); }); });

// -- performans ----------------------------------------------------------------------
loaders.performance = async () => {
  const rows = await api("/api/performance");
  table("performance", ["Uzman", "Cevap", "Ort. süre", "👍/👎", "Görev (tamam/başarısız/açık)", "Düzeltme", "Önlenen/tekrar hata", "Toplantı", "Başarı"], rows.map((p) => [
    el("span", {}, colorize(el("span", { class: "swatch" }), p.employee), " ", p.name), p.answers,
    p.avg_latency_ms ? `${(p.avg_latency_ms / 1000).toFixed(1)} sn` : "—", `${p.positive}/${p.negative}`,
    `${p.jobs_done}/${p.jobs_failed}/${p.jobs_open}`, p.corrections, `${p.prevented_errors}/${p.repeated_errors}`, p.meetings,
    p.success_rate === null ? "veri yok" : el("div", {}, `${Math.round(p.success_rate * 100)}%`, bar(p.success_rate * 100, 101))]));
  const reports = await api("/api/reports");
  table("reports", ["Gün", "Rapor"], reports.map((r) => [r.day, el("pre", {}, r.content)]));
};

// -- modeller ------------------------------------------------------------------------
loaders.models = async () => {
  const m = await api("/api/models");
  const e = m.engine;
  $("engine").replaceChildren(el("p", {}, `Durum: ${e.state} · Model: ${e.model || "—"} · Context: ${e.context} · İş parçacığı: ${e.threads_used ?? e.threads}/${e.threads} · İstek: ${e.requests}` +
    (e.avg_latency_ms ? ` · Ort. süre: ${(e.avg_latency_ms / 1000).toFixed(1)} sn` : "")), e.error ? el("p", { class: "status-bad" }, e.error) : "",
    el("p", { class: "muted" }, `Çalışma zamanı: ${e.runtime}${e.runtime_available ? "" : " (bulunamadı)"} · On karakter bu tek modeli sırayla kullanır.`));
  $("model-file").replaceChildren(...(m.installed.length ? m.installed.map((i) => el("option", { value: i.file }, `${i.file} (${fmtGB(i.size_bytes)})`)) :
    [el("option", { value: "" }, "Kurulu model yok")]));
  table("catalog", ["Model", "Lisans", "Boyut", "Not", ""], m.catalog.map((c) => [c.name, el("a", { href: c.license_url, target: "_blank", rel: "noopener" }, c.license),
    `~${c.approx_size_gb} GB`, c.notes, el("button", { class: "small", onclick: () => download(c) }, "İndir")]));
  const d = m.download;
  $("download").textContent = d.status === "idle" ? "" : `İndirme: ${d.model || ""} · ${d.status}` +
    (d.total ? ` · %${((100 * d.downloaded) / d.total).toFixed(1)}` : d.downloaded ? ` · ${fmtGB(d.downloaded)}` : "") + (d.error ? ` · ${d.error}` : "");
  table("evals", ["Zaman", "Model", "Profil", "Ortalama puan", "Ort. süre", "Düşünme sızıntısı"], m.evaluations.map((v) => [fmtTime(v.created_at), v.model,
    ({fast:"Hızlı",balanced:"Dengeli",training:"Eğitim"})[v.summary.profile] || "—", v.summary.average_score, `${(v.summary.average_latency_ms / 1000).toFixed(1)} sn`, v.summary.thinking_leaks]));
  if (d.status === "downloading" || d.status === "starting") setTimeout(() => { if (current === "models") loaders.models(); }, 3000);
};
async function download(c) {
  const ok = confirm(`${c.name}\nKaynak: ${c.url}\nLisans: ${c.license}\nBoyut: ~${c.approx_size_gb} GB\n\nLisansı okudum ve kabul ediyorum. İndirme başlasın mı?`);
  if (!ok) return;
  await run(null, async () => { await api("/api/models/download", "POST", { id: c.id, accept_license: c.license }); toast("İndirme başladı"); loaders.models(); });
}
$("load-btn").addEventListener("click", (e) => run(e.target, async () => { await api("/api/models/load", "POST", { file: $("model-file").value || null }); toast("Model yüklendi"); loaders.models(); refreshHealth(); }));
$("unload-btn").addEventListener("click", (e) => run(e.target, async () => { await api("/api/models/unload", "POST"); toast("Model boşaltıldı"); loaders.models(); refreshHealth(); }));
$("bench-btn").addEventListener("click", (e) => run(e.target, async () => { toast("Ölçüm sürüyor; birkaç dakika sürebilir…"); const r = await api("/api/models/benchmark", "POST"); toast(`Ortalama puan: ${r.average_score}`); loaders.models(); }));

// -- kaynak yönetimi ------------------------------------------------------------------
loaders.resources = async () => {
  const s = await api("/api/status");
  const g = await api("/api/guardian");
  const r = g.resources;
  const e = s.engine;
  $("resources").replaceChildren(
    el("div", {}, `ALODBE RAM: ${fmtGB(r.alodbe_ram_bytes)} / ${fmtGB(r.alodbe_ram_budget_bytes)} (en fazla 10 GB)`), bar(100 * r.alodbe_ram_bytes / r.alodbe_ram_budget_bytes),
    el("div", {}, `Sistem RAM: %${r.system_ram_percent.toFixed(1)} (yeni ağır görev sınırı %${r.system_ram_limit_percent})`), bar(r.system_ram_percent, r.system_ram_limit_percent),
    el("div", {}, `CPU: %${r.cpu_percent} · Mantıksal işlemci: ${r.logical_cpus} · Model iş parçacığı: ${e.threads_used ?? e.threads}/${e.threads} (boşta çekirdeğe göre dinamik)`),
    el("div", {}, `Job Object: ${r.job_object.active ? "etkin, sert sınır " + fmtGB(r.job_object.limit_bytes) : r.job_object.supported ? "etkin değil" : "bu işletim sisteminde yok"}`),
    el("div", {}, `Model: ${e.state}${e.model ? " · " + e.model : ""} · Boşta kalınca otomatik boşaltma: ${e.idle_unload_minutes ? e.idle_unload_minutes + " dk" : "kapalı"}`),
    el("div", { class: "muted" }, "3D ofis kullanıcının tarayıcısında işlenir; sunucuya grafik yükü bindirmez."));
  const t = s.tasks;
  const sch = s.scheduler;
  $("queue-info").replaceChildren(
    el("div", {}, `Görev işçisi: ${t.worker_alive ? "çalışıyor" : "durmuş"} · Şu an: ${t.current ? "#" + t.current : "boşta"}`),
    el("div", {}, "Kuyruk: " + (Object.entries(t.counts).map(([k, v]) => `${JOB_TR[k] || k}: ${v}`).join(" · ") || "boş")),
    t.blocked_reason ? el("div", { class: "status-warn" }, t.blocked_reason) : "",
    el("div", {}, `Otonom mod: ${sch.autonomous_enabled ? "açık" : "kapalı"} · Son yedek: ${sch.last_backup || "—"} · Son rapor: ${sch.last_report || "—"}`),
    el("ul", {}, sch.jobs.map((j) => el("li", {}, `${j.name}: ${j.always_on ? "her zaman" : j.enabled ? "açık" : "kapalı"}${j.hour !== undefined ? ` (saat ${j.hour})` : ""}${j.note ? " — " + j.note : ""}`))));
};

// -- güvenlik -------------------------------------------------------------------------
loaders.security = async () => {
  const rows = await api("/api/approvals");
  table("approvals", ["#", "Araç", "Girdi", "Neden", "Durum", "Sonuç", ""], rows.map((a) => [a.id, a.tool, a.arguments, a.reason || "", a.status, a.result || "",
    a.status === "pending" ? [act("Onayla", async () => { await api(`/api/approvals/${a.id}`, "POST", { approve: true }); loaders.security(); }, "small"),
      act("Reddet", async () => { await api(`/api/approvals/${a.id}`, "POST", { approve: false }); loaders.security(); })] :
      a.status === "approved" ? act("Çalıştır", async () => { const r = await api(`/api/approvals/${a.id}/execute`, "POST"); toast(r.output); loaders.security(); }, "small") : ""]));
  const g = await api("/api/guardian");
  $("rules").replaceChildren(...g.rules.map((rule) => el("li", {}, rule)));
  $("rules-hash").textContent = "rules.py SHA256: " + g.rules_sha256 + " · İnternet: " + (g.internet_enabled ? "açık (onaylı)" : "kapalı");
  table("gevents", ["Zaman", "Tür", "Ayrıntı"], g.recent_events.map((e) => [fmtTime(e.created_at), e.kind, e.detail]));
  const r = await api("/api/remote");
  table("remote-info", ["Öğe", "Değer"], [["Durum", r.enabled ? "Açık" : "Kapalı"],
    ["Adres", r.enabled && r.hosts.length ? r.hosts.map((h) => "https://" + h + ":8765").join(", ") : "—"],
    ["Bu bağlantı", r.this_request_remote ? "Uzaktan (Tailscale, şifreli oturum)" : "Yerel (sunucunun kendisi)"],
    ["Herkese açık internet (Funnel)", r.funnel]]);
  refreshHealth();
};

// -- günlükler ------------------------------------------------------------------------
loaders.logs = async () => {
  const log = await api("/api/logs?name=" + $("log-name").value + "&lines=300");
  $("log-text").textContent = log.lines.length ? log.lines.join("\n") : "Günlük boş veya henüz oluşmadı.";
  $("log-text").scrollTop = $("log-text").scrollHeight;
  const s = await api("/api/status");
  table("modules", ["Modül", "Durum"], Object.entries(s.modules).map(([k, v]) => [k, v]));
  $("health-json").textContent = JSON.stringify(s.health, null, 2);
  const b = await api("/api/backups");
  table("backups", ["Dosya", "Boyut", "Zaman"], b.map((x) => [x.file, (x.size_bytes / 1024).toFixed(0) + " KB", fmtTime(x.modified)]));
};
$("log-refresh").addEventListener("click", () => run(null, loaders.logs));
$("log-name").addEventListener("change", () => run(null, loaders.logs));
$("backup-btn").addEventListener("click", (e) => run(e.target, async () => { const r = await api("/api/backup", "POST"); toast("Yedek: " + r.path); loaders.logs(); }));

$("logout-btn").addEventListener("click", () => run(null, async () => { await api("/api/logout", "POST"); location.href = "/login"; }));

// -- sunucu saatine göre sabah özeti
let morningDay = null;
function summaryText(r) {
  if (!r.runs.length) return r.day + " · Sınav yapılmadı. " + r.reason;
  const topics = r.lessons.slice(0, 2).join(", ");
  return r.day + " · " + r.completed + " sınav tamamlandı, " + r.passed + " geçildi" +
    (r.runs.length > r.completed ? ", " + (r.runs.length - r.completed) + " yarım kaldı" : "") +
    (topics ? " · Çalışılan dersler: " + topics + (r.lessons.length > 2 ? "…" : "") : "");
}
async function showReports() {
  const rows = await api("/api/work-mode/morning");
  $("morning-list").replaceChildren(...rows.map((r,i) => el("details", {open: i === 0 ? "open" : false},
    el("summary", {}, summaryText(r)), r.runs.map(x => el("article", {},
      el("strong", {}, agentName(x.agent) + " · Seviye " + x.level + " · " + (x.status === "done"
        ? pct(x.score) + (x.passed ? " geçti" : " tekrar gerekli") : RUN_TR[x.status])),
      el("div", {}, "Doğru " + x.correct + " / " + x.total + " · Yanıtlanan " + x.answered),
      x.exercise ? el("details", {}, el("summary", {}, "30 günlük plan · Gün " + x.exercise.step + " · " + x.exercise.topic),
        el("p", {}, x.exercise.task), el("p", {}, "Kontrol edilmemiş taslak · " + x.exercise.answer)) : "",
      x.topics.length ? el("div", {}, "Sınav konuları: " + x.topics.join(", ")) : "",
      el("div", {}, "Kullanılan dersler: " + (x.lessons.join(", ") || "yok")),
      x.repeat.length ? el("div", {}, "Tekrar planı: " + x.repeat.join(", ")) : "",
      x.error ? el("div", {class:"status-bad"}, x.error) : "")))));
  if (!rows.length) $("morning-list").textContent = "İlk gece çalışmasından sonra sınavlar ve kullanılan dersler burada listelenir.";
}
function notifyState() {
  const available = "Notification" in window && window.isSecureContext;
  const enabled = available && Notification.permission === "granted" && localStorage.getItem("alodbe.notify") === "yes";
  $("mode-notify").disabled = !available;
  $("mode-notify").textContent = enabled ? "Tarayıcı bildirimini kapat" : "Tarayıcı bildirimini aç";
  $("notify-state").textContent = !available ? "Bu tarayıcıda panel içi bildirim kullanılabilir."
    : Notification.permission === "denied" ? "Bildirim için tarayıcı site ayarlarından izin verin."
    : "Tarayıcı bildirimi için panel açık kalmalı. Okunmamış özetler tekrar girişte görünür.";
  return enabled;
}
$("mode-notify").addEventListener("click", e => run(e.target, async () => {
  if (notifyState()) localStorage.removeItem("alodbe.notify");
  else if (await Notification.requestPermission() === "granted") localStorage.setItem("alodbe.notify", "yes");
  notifyState();
}));
async function checkMorning() {
  const [r] = await api("/api/work-mode/morning?unread=true");
  morningDay = r?.day || null;
  $("morning-banner").classList.toggle("hidden", !r);
  if (!r) return;
  $("morning-head").textContent = "Günaydın · " + summaryText(r);
  if (current === "modes" && $("morning-list").dataset.day !== r.day) {
    await showReports();
    $("morning-list").dataset.day = r.day;
  }
  if (notifyState() && (localStorage.getItem("alodbe.notified") || "") < r.day) {
    const notification = new Notification("ALODBE · Sabah özeti", {body: summaryText(r), tag:"alodbe-" + r.day});
    notification.onclick = () => { window.focus(); $("morning-open").click(); };
    localStorage.setItem("alodbe.notified", r.day);
  }
}
$("morning-open").addEventListener("click", () => {
  show("modes"); $("morning-heading").scrollIntoView({block:"center"});
});
$("morning-read").addEventListener("click", e => run(e.target, async () => {
  if (morningDay) await api("/api/work-mode/morning/" + morningDay + "/read", "POST");
  await checkMorning();
}));
const pollMorning = () => checkMorning().catch(() => {});
pollMorning();
setInterval(pollMorning, 30000);
document.addEventListener("visibilitychange", () => { if (!document.hidden) pollMorning(); });

// -- başlangıç -------------------------------------------------------------------------
async function boot() {
  const info = await api("/api/office");
  employees = info.employees;
  byId = Object.fromEntries(employees.map((e) => [e.id, e]));
  employeeOptions($("persona"), { value: "emre" });
  employeeOptions($("voice-persona"), { value: "emre" });
  employeeOptions($("t-assignee"), { blank: "Otomatik (EMRE planlar)", specialistsOnly: true, value: "" });
  employeeOptions($("fact-owner"), { specialistsOnly: true });
  employeeOptions($("r-employee"), { specialistsOnly: true, value: "berna" });
  employeeOptions($("doc-employee"), { blank: "Ortak", specialistsOnly: true, value: "" });
  employeeOptions($("p-employee"), { specialistsOnly: true });
  $("m-participants").replaceChildren(...employees.filter((e) => e.level === "specialist").map((e) =>
    el("label", { class: "check" }, el("input", { type: "checkbox", value: e.id }), e.name)));
  $("speak-replies").checked = voice.speakReplies && localStorage.getItem("alodbe.voice.speak") === "yes";
  api("/api/voice").then((s) => voice.configure(s, employees)).catch(() => {});
  api("/api/remote").then((r) => { if (r.this_request_remote) $("logout-btn").classList.remove("hidden"); }).catch(() => {});
  await initOffice();
}
boot().catch((err) => toast(err.message, true));
refreshHealth();
setInterval(refreshHealth, 15000);
