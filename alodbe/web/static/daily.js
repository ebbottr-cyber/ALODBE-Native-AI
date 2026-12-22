// Günlük yaşam ve kendi kendine eğitim ekranı. Bütün kayıtlar API'den gelir; örnek veri gösterilmez.
export function daily({ el, api, run, act, toast, isOpen, notify }) {
  const $ = (id) => document.getElementById(id);
  const root = $("dy-view");
  const nf = (v, d = 2) => Number(v).toLocaleString("tr-TR", { maximumFractionDigits: d });
  const when = (t) => new Date(t * 1000).toLocaleString("tr-TR", { dateStyle: "short", timeStyle: "short" });
  const card = (title, ...body) => el("div", { class: "cx-card" }, el("h3", {}, title), ...body);
  const empty = (text) => el("p", { class: "cx-empty" }, text);
  const field = (label, input) => el("label", { class: "cx-field" }, el("span", {}, label), input);
  const form = (fields, label, task) => el("form", { class: "cx-form", onsubmit: (e) => { e.preventDefault(); run(e.submitter, task); } }, ...fields, el("button", { type: "submit" }, label));
  const line = (text, small, ...buttons) => el("li", {}, el("div", {}, text, small && el("small", {}, small)), el("span", { class: "dy-actions" }, buttons));
  const send = async (path, body, message) => { await api("/api/assistant" + path, "POST", body); if (message) toast(message); await load(); };
  const VIEWS = [["today", "☀️ Bugün"], ["lists", "📝 Listeler"], ["money", "💳 Harcama"], ["study", "🎓 Kendi kendine eğitim"], ["turkish", "🔤 Türkçe"]];
  let view = "today", timer = null, data = null, study = null;

  function today() {
    return [
      card("Asistana söyleyin", form([field("Komut", el("input", { id: "dy-ask", maxlength: 1500, required: true, placeholder: "yarın 9'da faturayı ödememi hatırlat" }))], "Gönder", async () => {
        const r = await api("/api/assistant/command", "POST", { text: $("dy-ask").value });
        await load(); $("dy-answer").textContent = r.text; $("dy-answer").classList.remove("hidden");
      }), el("p", { id: "dy-answer", class: "dy-text hidden", role: "status" })),
      card("Gün özeti", el("p", { class: "dy-text" }, data.briefing)),
      card("Hatırlatıcılar", data.reminders.length ? el("ul", { class: "dy-list" }, data.reminders.map((r) => line(r.text, r.when + (r.repeat_label ? " · " + r.repeat_label : ""),
        act("Tamam", () => send(`/reminders/${r.id}/done`)), act("İptal", () => send(`/reminders/${r.id}/cancel`))))) : empty("Bekleyen hatırlatıcı yok."),
      form([field("Ne", el("input", { id: "dy-r-text", maxlength: 300, required: true })), field("Ne zaman", el("input", { id: "dy-r-due", type: "datetime-local", required: true })),
        field("Tekrar", el("select", { id: "dy-r-repeat" }, [["", "Yok"], ["gun", "Her gün"], ["hafta", "Her hafta"], ["ay", "Her ay"]].map(([v, t]) => el("option", { value: v }, t))))],
      "Ekle", () => send("/reminders", { text: $("dy-r-text").value, due: $("dy-r-due").value, repeat: $("dy-r-repeat").value || null }, "Hatırlatıcı eklendi")),
      el("p", { class: "cx-note" }, "Hatırlatıcılar panel açıkken bildirilir. Panel kapalıyken zamanı gelenler ilk açılışta gösterilir."))];
  }

  function lists() {
    return data.lists.map((l) => card(l.name, l.items.length ? el("ul", { class: "dy-list" }, l.items.map((i) => line(i.text, "", act("Tamam", () => send(`/items/${i.id}`, { on: true }))))) : empty("Liste boş."),
      form([field("Eklenecekler (virgülle ayırın)", el("input", { id: "dy-i-" + l.id, maxlength: 500, required: true }))], "Ekle", () => send("/items", { list: l.id, text: $("dy-i-" + l.id).value }))));
  }

  function money() {
    const m = data.money, top = Math.max(1, ...m.categories.map((c) => c.total));
    return [
      el("div", { class: "cx-kpis" }, [["Bu ay gider", m.expense], ["Bu ay gelir", m.income], ["Fark", m.income - m.expense]].map(([t, v]) => el("div", { class: "cx-kpi" }, el("span", {}, t), el("strong", {}, nf(v) + " TL")))),
      card("Kategoriler", m.categories.length ? el("div", {}, m.categories.map((c) => { const bar = el("i"); bar.style.width = 100 * c.total / top + "%"; return el("div", { class: "dy-bar" }, el("span", {}, c.category), el("b", {}, bar), el("span", {}, nf(c.total) + " TL")); })) : empty("Bu ay kayıtlı harcama yok.")),
      card("Yeni kayıt", form([field("Tür", el("select", { id: "dy-m-kind" }, el("option", { value: "gider" }, "Gider"), el("option", { value: "gelir" }, "Gelir"))),
        field("Tutar (TL)", el("input", { id: "dy-m-amount", inputmode: "decimal", required: true })), field("Kategori", el("input", { id: "dy-m-cat", maxlength: 40, placeholder: "market" })), field("Not", el("input", { id: "dy-m-note", maxlength: 200 }))],
      "Kaydet", () => { const raw = $("dy-m-amount").value.trim(); const amount = Number(/^\d{1,3}(\.\d{3})+(,\d+)?$/.test(raw) ? raw.replaceAll(".", "").replace(",", ".") : raw.replace(",", "."));
        if (!(amount > 0)) throw new Error("Tutarı 1.250,50 biçiminde yazın");
        return send("/money", { kind: $("dy-m-kind").value, amount, category: $("dy-m-cat").value || "diğer", note: $("dy-m-note").value }, "Kaydedildi"); })),
      card("Bu ayın kayıtları", m.rows.length ? el("ul", { class: "dy-list" }, m.rows.map((r) => line(`${r.kind === "gelir" ? "+" : "−"}${nf(r.amount)} TL · ${r.category}`, `${r.day} ${r.note}`,
        act("Sil", async () => { if (!confirm("Bu kayıt silinsin mi?")) return; await api("/api/assistant/money/" + r.id, "DELETE"); await load(); })))) : empty("Kayıt yok."))];
  }

  function studyView() {
    const s = study, STATUS = { etkin: "Etkin", kapali: "Kapalı", reddedildi: "Reddedildi" };
    return [
      card("Nasıl çalışır?", el("p", { class: "dy-text" }, "Asistan kendine soru sorar ve cevabını ölçer. Yanlışsa bilgi bankasından doğru bölümü bulup yeniden dener. Dersi, başka bir soruyu bozmadığını sınadıktan sonra kullanmaya başlar. Modelin ağırlıkları, kaynak kodu ve güvenlik kuralları değişmez."),
        el("p", {}, s.running ? `Çalışıyor: ${s.running.done}/${s.running.total} · ${s.running.question}` : s.enabled ? `Gece çalışması açık: 01.00–06.00, en çok ${s.night_limit} soru.` : "Gece çalışması kapalı."),
        !s.model_ready && el("p", { class: "cx-warn" }, "Dil modeli kurulu değil; eğitim başlayamaz."), s.last_error && el("p", { class: "cx-warn" }, s.last_error),
        el("div", { class: "cx-row" }, s.running ? act("Durdur", () => send("/study/stop", {}, "Bu sorudan sonra duracak")) : act("Şimdi 5 soru çalış", () => send("/study/start", { count: 5 }, "Çalışma başladı")),
          act(s.enabled ? "Gece çalışmasını kapat" : "Gece çalışmasını aç", () => send("/study/enabled", { on: !s.enabled })))),
      el("div", { class: "cx-kpis" }, s.areas.map((a) => el("div", { class: "cx-kpi" }, el("span", {}, a.name), el("strong", {}, a.practised ? `${a.correct_now}/${a.practised}` : "—"),
        el("small", {}, a.practised ? `yardımsız doğru · ${a.questions} sorudan ${a.practised} çalışıldı` : `${a.questions} soru, henüz çalışılmadı`),
        a.repeated > 0 && el("small", {}, `Tekrar edilen ${a.repeated} soruda ilk ${a.repeated_first}, son ${a.repeated_now} doğru`)))),
      card("Öğrenilen dersler", s.lessons.length ? el("ul", { class: "dy-list" }, s.lessons.map((l) => line(`${l.title}: ${l.chunk.slice(0, 160)}…`, `${l.area_name} · ${STATUS[l.status]} · ${when(l.created_at)} · kontrol sorusu: ${l.evidence.kontrol_sonucu ? "doğru" : "yanlış"}`,
        l.status !== "reddedildi" && act(l.status === "etkin" ? "Kapat" : "Aç", () => send("/study/lessons/" + l.id, { on: l.status !== "etkin" }))))) : empty("Henüz ders yok.")),
      card("Son çalışmalar", s.recent.length ? el("div", {}, s.recent.map((r) => el("details", {}, el("summary", {}, `${r.first_ok ? "✅" : r.final_ok ? "🟡" : "❌"} ${r.question}`), el("p", { class: "dy-text" }, r.answer), el("small", {}, `${r.detail} · ${r.area_name} · ${when(r.at)}`)))) : empty("Henüz çalışma yok."))];
  }

  function turkish() {
    const l = data.language;
    return [
      card("Yazım denetimi", form([field("Metin", el("textarea", { id: "dy-t-text", rows: 4, maxlength: 1500, required: true }))], "Denetle", async () => {
        const r = await api("/api/assistant/check-text", "POST", { text: $("dy-t-text").value }); $("dy-t-out").textContent = r.text; $("dy-t-out").classList.remove("hidden"); }),
      el("p", { id: "dy-t-out", class: "dy-text hidden", role: "status" })),
      card("Asistanın Türkçesi (son 30 gün)", l.replies || l.issues.length ? el("div", {}, el("p", {}, `${l.replies} cevap denetlendi.`), el("ul", { class: "dy-list" }, l.issues.map((i) => line(i.name, `${i.n} kez`))), l.hints && el("p", { class: "cx-note" }, l.hints)) : empty("Henüz denetlenen cevap yok.")),
      card("Kişisel sözlük", l.spelling.length ? el("ul", { class: "dy-list" }, l.spelling.map((w) => line(`${w.wrong} → ${w.right}`, "", act("Sil", async () => { await api("/api/assistant/spelling?wrong=" + encodeURIComponent(w.wrong), "DELETE"); await load(); })))) : empty("Öğrettiğiniz yazım yok."),
        form([field("Yanlış", el("input", { id: "dy-w", maxlength: 40, required: true })), field("Doğru", el("input", { id: "dy-r", maxlength: 60, required: true }))], "Öğret", () => send("/spelling", { wrong: $("dy-w").value, right: $("dy-r").value }, "Öğrendim"))),
      card("Bilgi bankası", el("ul", { class: "dy-list" }, data.topics.map((t) => line(t.title, t.source))))];
  }

  async function load() {
    clearTimeout(timer);
    [data, study] = await Promise.all([api("/api/assistant/overview"), view === "study" ? api("/api/assistant/study") : null]);
    $("dy-tabs").replaceChildren(...VIEWS.map(([id, name]) => el("button", { "data-view": id, class: id === view ? "active" : "", onclick: () => run(null, async () => { view = id; await load(); }) }, name)));
    root.replaceChildren(...{ today, lists, money, study: studyView, turkish }[view]());
    if (view === "study" && study.running) timer = setTimeout(() => { if (isOpen()) run(null, load); }, 4000);
    await poll();
  }

  async function poll() {
    const rows = await api("/api/assistant/due");
    $("reminder-banner").classList.toggle("hidden", !rows.length);
    $("reminder-banner").replaceChildren(...rows.map((r) => el("div", { class: "dy-due" }, el("span", {}, `⏰ ${r.text} · ${r.when}`),
      el("button", { onclick: (e) => run(e.target, async () => { await api(`/api/assistant/reminders/${r.id}/done`, "POST"); await poll(); if (isOpen()) await load(); }) }, "Tamam"))));
    for (const r of rows.filter((x) => x.new)) notify(r);
  }
  const quiet = () => poll().catch(() => {});
  quiet(); setInterval(quiet, 30000);
  return () => run(null, load);
}
