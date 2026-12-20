"use strict";
const $ = (id) => document.getElementById(id);
const GB = 1024 ** 3;
let conversationId = null;

function el(tag, attrs = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(attrs)) {
    if (key === "class") node.className = value;
    else if (key.startsWith("on")) node.addEventListener(key.slice(2), value);
    else node.setAttribute(key, value);
  }
  for (const child of children.flat()) {
    if (child === null || child === undefined) continue;
    node.append(child instanceof Node ? child : document.createTextNode(String(child)));
  }
  return node;
}

function toast(text, error = false) {
  const box = $("toast");
  box.textContent = text;
  box.className = "toast" + (error ? " error" : "");
  clearTimeout(box.timer);
  box.timer = setTimeout(() => box.classList.add("hidden"), 6000);
}

async function api(path, method = "GET", body) {
  const options = { method, headers: {} };
  if (method !== "GET") {
    options.headers["X-ALODBE"] = "1";
    options.headers["Content-Type"] = "application/json";
    options.body = JSON.stringify(body ?? {});
  }
  const response = await fetch(path, options);
  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    const detail = Array.isArray(data.detail) ? data.detail.map((d) => d.msg).join("; ") : data.detail;
    throw new Error(detail || `Hata ${response.status}`);
  }
  return data;
}

async function run(button, task) {
  if (button) button.disabled = true;
  try { return await task(); } catch (err) { toast(err.message, true); } finally { if (button) button.disabled = false; }
}

const fmtTime = (t) => (t ? new Date(t * 1000).toLocaleString("tr-TR") : "—");
const fmtGB = (b) => (b / GB).toFixed(2) + " GB";

function table(id, headers, rows) {
  const node = $(id);
  node.replaceChildren(el("tr", {}, headers.map((h) => el("th", {}, h))),
    ...rows.map((cells) => el("tr", {}, cells.map((c) => el("td", {}, c)))));
  if (!rows.length) node.append(el("tr", {}, el("td", { class: "muted", colspan: String(headers.length) }, "Kayıt yok")));
}

// -- sekmeler -------------------------------------------------------------------
const loaders = {};
document.querySelectorAll("#tabs button").forEach((button) => {
  button.addEventListener("click", () => {
    document.querySelectorAll("#tabs button").forEach((b) => b.classList.toggle("active", b === button));
    document.querySelectorAll(".tab").forEach((t) => t.classList.toggle("active", t.id === "tab-" + button.dataset.tab));
    (loaders[button.dataset.tab] || (() => {}))();
  });
});

// -- sağlık ---------------------------------------------------------------------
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

// -- sohbet ----------------------------------------------------------------------
function addMessage(role, text, meta = {}) {
  const box = el("div", { class: "msg " + role }, text);
  if (role === "assistant" && meta.id) {
    const info = el("div", { class: "meta" },
      meta.latency ? `${(meta.latency / 1000).toFixed(1)} sn` : "",
      meta.memory && meta.memory.length ? `· hafıza: ${meta.memory.length}` : "",
      el("button", { title: "Faydalı", onclick: () => feedback(meta.id, true) }, "👍"),
      el("button", { title: "Faydalı değil", onclick: () => feedback(meta.id, false) }, "👎"));
    box.append(info);
  }
  $("messages").append(box);
  $("messages").scrollTop = $("messages").scrollHeight;
}

async function feedback(id, positive) {
  const note = positive ? "" : (prompt("Neyi yanlış yaptı? (isteğe bağlı, ders olarak kaydedilir)") || "");
  await run(null, async () => { await api("/api/feedback", "POST", { message_id: id, positive, note }); toast("Geri bildirim kaydedildi, Akademi'ye ders olarak eklendi."); });
}

$("chat-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const text = $("chat-input").value.trim();
  if (!text) return;
  $("chat-input").value = "";
  addMessage("user", text);
  await run($("send"), async () => {
    const r = await api("/api/chat", "POST", { message: text, conversation_id: conversationId, persona: $("persona").value });
    conversationId = r.conversation_id;
    addMessage("assistant", r.reply, { id: r.message_id, latency: r.latency_ms, memory: r.used_memory });
    if (r.learned && r.learned.length) toast("Öğrenilen tercih: " + r.learned.map((l) => `${l.key}=${l.value}`).join(", "));
    refreshHealth();
  });
});
$("chat-input").addEventListener("keydown", (event) => {
  if (event.key === "Enter" && !event.shiftKey) { event.preventDefault(); $("chat-form").requestSubmit(); }
});
$("new-chat").addEventListener("click", () => { conversationId = null; $("messages").replaceChildren(); });

async function loadOfficeSelect() {
  const office = await api("/api/office");
  $("persona").replaceChildren(...office.employees.map((e) => el("option", { value: e.id }, e.name)));
  $("persona").value = "assistant";
  $("office").replaceChildren(...office.employees.map((e) => el("div", { class: "card" },
    el("h3", {}, `${e.name} (${e.title})`), el("p", {}, e.prompt),
    el("button", { class: "secondary", onclick: () => { $("persona").value = e.id; conversationId = null;
      $("messages").replaceChildren(); document.querySelector('[data-tab="chat"]').click(); } }, "Sohbet başlat"))));
}

// -- hafıza ----------------------------------------------------------------------
loaders.memory = async () => {
  const q = $("fact-search").value.trim();
  const facts = await api("/api/memory/facts" + (q ? "?q=" + encodeURIComponent(q) : ""));
  table("facts", ["#", "Bilgi", "Kaynak", ""], facts.map((f) => [f.id, f.content, `${f.source} (${f.source_type}${f.verified ? ", doğrulandı" : ""})`,
    el("button", { class: "small secondary", onclick: () => run(null, async () => { await api(`/api/memory/facts/${f.id}`, "DELETE"); loaders.memory(); }) }, "Unut")]));
  const prefs = await api("/api/preferences");
  table("prefs", ["Anahtar", "Değer", "Kaynak"], prefs.map((p) => [p.key, p.value, p.source]));
};
$("fact-search-btn").addEventListener("click", loaders.memory);
$("fact-form").addEventListener("submit", (e) => { e.preventDefault(); run(null, async () => {
  await api("/api/memory/facts", "POST", { content: $("fact-content").value, source: $("fact-source").value });
  $("fact-content").value = ""; toast("Bilgi kaydedildi"); loaders.memory(); }); });
$("pref-form").addEventListener("submit", (e) => { e.preventDefault(); run(null, async () => {
  await api("/api/preferences", "POST", { key: $("pref-key").value, value: $("pref-value").value });
  toast("Tercih kaydedildi"); loaders.memory(); }); });

// -- akademi ---------------------------------------------------------------------
const skillButtons = (s) => {
  const act = (action) => run(null, async () => { const r = await api(`/api/academy/skills/${s.id}/${action}`, "POST"); toast(`Beceri durumu: ${r.status}`); loaders.academy(); });
  const buttons = [];
  if (["draft", "failed", "tested"].includes(s.status)) buttons.push(el("button", { class: "small secondary", onclick: () => act("test") }, "İzole test"));
  if (s.status === "tested") buttons.push(el("button", { class: "small", onclick: () => act("approve") }, "Onayla"));
  if (s.status === "approved") buttons.push(el("button", { class: "small", onclick: () => act("activate") }, "Kullanıma al"));
  if (s.status === "active") buttons.push(el("button", { class: "small secondary", onclick: () => run(null, async () => {
    await api(`/api/academy/skills/rollback/${encodeURIComponent(s.name)}`, "POST"); toast("Geri alındı"); loaders.academy(); }) }, "Geri al"));
  return buttons;
};
loaders.academy = async () => {
  const a = await api("/api/academy");
  table("research", ["#", "Konu", "Kaynak", "Durum", ""], a.research.map((r) => [r.id, r.topic, r.source, r.status,
    r.status === "collected" ? [el("button", { class: "small", onclick: () => run(null, async () => { await api(`/api/academy/research/${r.id}/verify`, "POST", { verified: true, note: "Panelden doğrulandı" }); loaders.academy(); }) }, "Doğrula"),
      el("button", { class: "small secondary", onclick: () => run(null, async () => { await api(`/api/academy/research/${r.id}/verify`, "POST", { verified: false, note: "Panelden reddedildi" }); loaders.academy(); }) }, "Reddet")] : ""]));
  table("skills", ["Ad", "Sürüm", "Durum", "Test", ""], a.skills.map((s) => [s.name, s.version, s.status,
    s.evaluation ? `${s.evaluation.gecen}/${s.evaluation.toplam}` : "—", skillButtons(s)]));
  table("lessons", ["Tür", "Görev", "Ders"], a.lessons.map((l) => [l.kind === "success" ? "Başarı" : "Hata", l.task, l.lesson]));
  table("events", ["Zaman", "Aşama", "Konu"], a.events.map((e) => [fmtTime(e.created_at), e.stage, e.subject]));
};
$("knowledge-form").addEventListener("submit", (e) => { e.preventDefault(); run(null, async () => {
  const r = await api("/api/academy/knowledge", "POST", { topic: $("k-topic").value, content: $("k-content").value, source: $("k-source").value });
  toast(`Kayıt #${r.id}: ${r.status}`); loaders.academy(); }); });
$("skill-form").addEventListener("submit", (e) => { e.preventDefault(); run(null, async () => {
  const split = (v) => v.split(",").map((s) => s.trim()).filter(Boolean);
  await api("/api/academy/skills", "POST", { name: $("s-name").value, description: $("s-desc").value, procedure: $("s-proc").value,
    triggers: split($("s-triggers").value), tests: [{ girdi: $("s-test-in").value, beklenen: split($("s-test-exp").value) }] });
  toast("Beceri taslağı oluşturuldu; izole testten geçmeden kullanılmaz."); loaders.academy(); }); });
$("report-btn").addEventListener("click", (e) => run(e.target, async () => { $("report").textContent = (await api("/api/reports/daily")).content; }));
$("dataset-btn").addEventListener("click", (e) => run(e.target, async () => {
  const m = await api("/api/modellab/export", "POST"); toast(`Veri seti: ${m.train_rows} eğitim + ${m.holdout_rows} holdout satırı`); }));

// -- modeller --------------------------------------------------------------------
loaders.models = async () => {
  const m = await api("/api/models");
  const e = m.engine;
  $("engine").replaceChildren(el("p", {}, `Durum: ${e.state} · Model: ${e.model || "—"} · Context: ${e.context} · İş parçacığı: ${e.threads} · İstek: ${e.requests}` +
    (e.avg_latency_ms ? ` · Ort. süre: ${(e.avg_latency_ms / 1000).toFixed(1)} sn` : "")), e.error ? el("p", { class: "status-bad" }, e.error) : "",
    el("p", { class: "muted" }, `Çalışma zamanı: ${e.runtime}${e.runtime_available ? "" : " (bulunamadı)"}`));
  $("model-file").replaceChildren(...(m.installed.length ? m.installed.map((i) => el("option", { value: i.file }, `${i.file} (${fmtGB(i.size_bytes)})`)) :
    [el("option", { value: "" }, "Kurulu model yok")]));
  table("catalog", ["Model", "Lisans", "Boyut", "Not", ""], m.catalog.map((c) => [c.name, el("a", { href: c.license_url, target: "_blank", rel: "noopener" }, c.license),
    `~${c.approx_size_gb} GB`, c.notes, el("button", { class: "small", onclick: () => download(c) }, "İndir")]));
  const d = m.download;
  $("download").textContent = d.status === "idle" ? "" : `İndirme: ${d.model || ""} · ${d.status}` +
    (d.total ? ` · %${((100 * d.downloaded) / d.total).toFixed(1)}` : d.downloaded ? ` · ${fmtGB(d.downloaded)}` : "") + (d.error ? ` · ${d.error}` : "");
  table("evals", ["Zaman", "Model", "Ortalama puan", "Ort. süre", "Düşünme sızıntısı"], m.evaluations.map((v) => [fmtTime(v.created_at), v.model,
    v.summary.average_score, `${(v.summary.average_latency_ms / 1000).toFixed(1)} sn`, v.summary.thinking_leaks]));
  if (d.status === "downloading" || d.status === "starting") setTimeout(loaders.models, 3000);
};
async function download(c) {
  const ok = confirm(`${c.name}\nKaynak: ${c.url}\nLisans: ${c.license}\nBoyut: ~${c.approx_size_gb} GB\n\nLisansı okudum ve kabul ediyorum. İndirme başlasın mı?`);
  if (!ok) return;
  await run(null, async () => { await api("/api/models/download", "POST", { id: c.id, accept_license: c.license }); toast("İndirme başladı"); loaders.models(); });
}
$("load-btn").addEventListener("click", (e) => run(e.target, async () => { await api("/api/models/load", "POST", { file: $("model-file").value || null }); toast("Model yüklendi"); loaders.models(); refreshHealth(); }));
$("unload-btn").addEventListener("click", (e) => run(e.target, async () => { await api("/api/models/unload", "POST"); toast("Model boşaltıldı"); loaders.models(); refreshHealth(); }));
$("bench-btn").addEventListener("click", (e) => run(e.target, async () => { toast("Ölçüm sürüyor; birkaç dakika sürebilir…"); const r = await api("/api/models/benchmark", "POST"); toast(`Ortalama puan: ${r.average_score}`); loaders.models(); }));

// -- guardian ve onaylar ---------------------------------------------------------
loaders.guardian = async () => {
  const g = await api("/api/guardian");
  const r = g.resources;
  const bar = (value) => { const outer = el("div", { class: "bar" }); const inner = el("div"); inner.style.width = Math.min(100, value).toFixed(1) + "%"; outer.append(inner); return outer; };
  $("resources").replaceChildren(
    el("div", {}, `ALODBE RAM: ${fmtGB(r.alodbe_ram_bytes)} / ${fmtGB(r.alodbe_ram_budget_bytes)}`), bar(100 * r.alodbe_ram_bytes / r.alodbe_ram_budget_bytes),
    el("div", {}, `Sistem RAM: %${r.system_ram_percent.toFixed(1)} (sınır %${r.system_ram_limit_percent})`), bar(r.system_ram_percent),
    el("div", {}, `CPU: %${r.cpu_percent} · Mantıksal işlemci: ${r.logical_cpus}`),
    el("div", {}, `Job Object: ${r.job_object.active ? "etkin, sınır " + fmtGB(r.job_object.limit_bytes) : r.job_object.supported ? "etkin değil" : "bu işletim sisteminde yok"}`),
    el("div", {}, `İnternet erişimi: ${g.internet_enabled ? "açık (onaylı)" : "kapalı"}`));
  $("rules").replaceChildren(...g.rules.map((rule) => el("li", {}, rule)));
  $("rules-hash").textContent = "rules.py SHA256: " + g.rules_sha256;
  table("gevents", ["Zaman", "Tür", "Ayrıntı"], g.recent_events.map((e) => [fmtTime(e.created_at), e.kind, e.detail]));
};
loaders.approvals = async () => {
  const rows = await api("/api/approvals");
  table("approvals", ["#", "Araç", "Girdi", "Durum", "Sonuç", ""], rows.map((a) => [a.id, a.tool, a.arguments, a.status, a.result || "",
    a.status === "pending" ? [el("button", { class: "small", onclick: () => run(null, async () => { await api(`/api/approvals/${a.id}`, "POST", { approve: true }); loaders.approvals(); }) }, "Onayla"),
      el("button", { class: "small secondary", onclick: () => run(null, async () => { await api(`/api/approvals/${a.id}`, "POST", { approve: false }); loaders.approvals(); }) }, "Reddet")] :
      a.status === "approved" ? el("button", { class: "small", onclick: () => run(null, async () => { const r = await api(`/api/approvals/${a.id}/execute`, "POST"); toast(r.output); loaders.approvals(); }) }, "Çalıştır") : ""]));
  refreshHealth();
};

// -- sistem ----------------------------------------------------------------------
loaders.system = async () => {
  const s = await api("/api/status");
  table("modules", ["Modül", "Durum"], Object.entries(s.modules).map(([k, v]) => [k, v]));
  $("health-json").textContent = JSON.stringify(s.health, null, 2);
  const b = await api("/api/backups");
  table("backups", ["Dosya", "Boyut", "Zaman"], b.map((x) => [x.file, (x.size_bytes / 1024).toFixed(0) + " KB", fmtTime(x.modified)]));
};
$("backup-btn").addEventListener("click", (e) => run(e.target, async () => { const r = await api("/api/backup", "POST"); toast("Yedek: " + r.path); loaders.system(); }));

loadOfficeSelect().catch((err) => toast(err.message, true));
refreshHealth();
setInterval(refreshHealth, 15000);
