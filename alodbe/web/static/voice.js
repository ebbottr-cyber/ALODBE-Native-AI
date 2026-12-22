// ALODBE sesli asistan.
// Yerel yol: ses bu panelin sunucusuna gider, orada yazıya çevrilir, saklanmaz. Cevap cümle cümle seslendirilir.
// Yedek yol: tarayıcının SpeechRecognition / speechSynthesis özellikleri. Chrome ve Edge tanımada sesi buluta
// gönderebilir; bu yüzden yalnızca yapılandırma izin verdiğinde VE kullanıcı panelde onay verdiğinde çalışır.

const CONSENT_KEY = "alodbe.voice.consent";
const SPEAK_KEY = "alodbe.voice.speak";
const FOLLOW_KEY = "alodbe.voice.follow";
const RATE = 16000;
const AWAKE_MS = 8000;

// Konuşmanın başını ve sonunu ses düzeyinden bulur; ortam gürültüsüne uyum sağlar.
export class Endpointer {
  constructor({ silence = 550, preroll = 320, longest = 15000 } = {}) {
    Object.assign(this, { silence, preroll, longest, noise: 0.004, loud: 1 });
    this.reset();
  }
  reset() { this.chunks = []; this.talking = false; this.voiced = 0; this.quiet = 0; this.length = 0; }
  // Dönen değer: null | {start:true} | {pcm:Float32Array}
  push(chunk) {
    const ms = chunk.length / RATE * 1000;
    let sum = 0;
    for (const x of chunk) sum += x * x;
    const level = Math.sqrt(sum / chunk.length);
    const loud = level > Math.max(0.01, this.noise * 3) * this.loud;
    this.level = level;
    this.chunks.push(chunk);
    if (!this.talking) {
      this.noise = Math.min(0.05, this.noise * 0.97 + level * 0.03);
      this.voiced = loud ? this.voiced + ms : Math.max(0, this.voiced - ms / 2);
      while (this.chunks.length * ms > this.preroll + this.voiced) this.chunks.shift();
      if (this.voiced < 90) return null;
      this.talking = true; this.quiet = 0; this.length = this.chunks.length * ms;
      return { start: true };
    }
    this.length += ms;
    this.quiet = loud ? 0 : this.quiet + ms;
    if (this.quiet < this.silence && this.length < this.longest) return null;
    const pcm = new Float32Array(this.chunks.reduce((n, c) => n + c.length, 0));
    let at = 0;
    for (const c of this.chunks) { pcm.set(c, at); at += c.length; }
    this.reset();
    return { pcm };
  }
}

// Akan metinden tamamlanan cümleleri bir kez verir; son metin değiştiyse kalanını verir.
export class Sentences {
  constructor(emit) { this.emit = emit; this.done = []; }
  static split(text) {
    return (text.match(/[^\n]+?(?:[.!?…]+["”’)]*(?=\s+["“(]?[A-ZÇĞİÖŞÜ0-9])|(?=\n)|$)/g) || []).map((s) => s.trim()).filter((s) => /[\p{L}\p{N}]/u.test(s));
  }
  preview(text) {
    const parts = Sentences.split(text).slice(0, -1);
    while (this.done.length < parts.length) { const s = parts[this.done.length]; this.done.push(s); this.emit(s); }
  }
  finish(text) {
    const parts = Sentences.split(text), key = (s) => (s || "").toLocaleLowerCase("tr").replace(/[^\p{L}\p{N}]/gu, "");
    let from = this.done.length;
    // Denetim cevabı baştan değiştirdiyse duyulan yanlış kalmasın diye doğrusu tümüyle okunur.
    if (from && key(parts[0]).slice(0, 12) !== key(this.done[0]).slice(0, 12)) { from = 0; this.emit("Düzeltiyorum."); }
    for (const s of parts.slice(from)) this.emit(s);
    this.done = parts;
  }
}

export class Voice {
  constructor({ onCommand = () => {}, onStatus = () => {}, onHeard = () => {}, onStop = () => {}, request = null } = {}) {
    Object.assign(this, { onCommand, onStatus, onHeard, onStop, request });
    this.profiles = {};
    this.serverAllows = false;
    this.local = { ready: false, missing: [] };
    this.wakeWord = "alodbe";
    this.listening = false;
    this.recognition = null;
    this.awakeUntil = 0;
    this.busy = false;
    this.pending = null;
    this.queue = [];
    this.playing = null;
    this.turn = 0;
    this.lastReply = null;
    this.voices = [];
    if (this.ttsSupported) {
      const load = () => { this.voices = window.speechSynthesis.getVoices(); this.changed(); };
      load();
      window.speechSynthesis.addEventListener?.("voiceschanged", load);
    }
  }

  get ttsSupported() { return "speechSynthesis" in window; }
  get sttSupported() { return !!(window.SpeechRecognition || window.webkitSpeechRecognition); }
  get consent() { return localStorage.getItem(CONSENT_KEY) === "yes"; }
  set consent(v) { localStorage.setItem(CONSENT_KEY, v ? "yes" : "no"); }
  get speakReplies() { return localStorage.getItem(SPEAK_KEY) !== "no"; }
  set speakReplies(v) { localStorage.setItem(SPEAK_KEY, v ? "yes" : "no"); }
  get follow() { return localStorage.getItem(FOLLOW_KEY) !== "no"; }
  set follow(v) { localStorage.setItem(FOLLOW_KEY, v ? "yes" : "no"); }
  get awake() { return Date.now() < this.awakeUntil; }
  get speaking() { return !!this.playing || this.queue.length > 0; }
  get mode() { return this.local.ready ? "local" : this.serverAllows ? "browser" : "none"; }

  configure(serverStatus, employees) {
    this.serverAllows = !!serverStatus.browser_recognition_allowed;
    this.local = serverStatus.local || this.local;
    this.wakeWord = (serverStatus.wake_word || "alodbe").toLowerCase();
    for (const e of employees) this.profiles[e.id] = e.voice || { pitch: 1, rate: 1, lang: "tr-TR" };
    this.changed();
  }

  changed(extra = {}) { this.onStatus({ ...this.status(), ...extra }); }

  turkishVoice() {
    return this.voices.find((v) => v.lang && v.lang.toLowerCase().startsWith("tr")) || null;
  }

  status() {
    const tr = this.turkishVoice();
    const phase = this.speaking ? "speaking" : this.busy ? "thinking" : !this.listening ? "off" : this.warming ? "warming" : this.hearing ? "hearing" : this.awake ? "awake" : "waiting";
    return {
      phase, mode: this.mode, local: this.local, tts: this.ttsSupported || this.local.ready, stt: this.sttSupported, serverAllows: this.serverAllows,
      consent: this.consent, listening: this.listening, awake: this.awake, follow: this.follow,
      turkishVoice: this.local.ready ? "ALODBE (yerel)" : tr ? `${tr.name}${tr.localService ? " (yerel)" : " (çevrimiçi)"}` : null,
      voiceCount: this.voices.length, wakeWord: this.wakeWord, speakReplies: this.speakReplies,
    };
  }

  // -- konuşma ---------------------------------------------------------------------------
  audio() {
    if (!this.output) this.output = new AudioContext();
    if (this.output.state === "suspended") this.output.resume().catch(() => {});
    return this.output;
  }

  profile(employeeId) { return this.profiles[employeeId] || { pitch: 1, rate: 1, lang: "tr-TR" }; }

  // Metni susturup baştan okur (düğme, tek cümle).
  speak(text, employeeId) {
    if (!text || !(this.ttsSupported || this.local.ready)) return false;
    this.stopSpeaking();
    for (const s of Sentences.split(String(text).slice(0, 4000))) this.say(s, employeeId);
    return true;
  }

  // Sıraya bir cümle ekler. Yerel seste cümle çalınırken sonraki hazırlanır.
  say(text, employeeId) {
    if (!(this.ttsSupported || this.local.ready)) return;
    for (const part of text.length > 600 ? text.match(/.{1,600}(?:\s|$)/gs) || [text] : [text]) this.queue.push({ text: part, employeeId });
    this.prepare();
    this.next();
  }

  prepare() {
    if (!this.local.ready || !this.request) return;
    for (const item of this.queue.slice(0, 2)) {
      item.sound ||= this.request("/api/voice/say", JSON.stringify({ text: item.text, persona: item.employeeId || "emre" }), "application/json")
        .then((r) => r.arrayBuffer()).then((b) => (b.byteLength ? this.audio().decodeAudioData(b) : null)).catch((err) => { this.changed({ error: `Yerel ses: ${err.message}` }); return undefined; });
    }
  }

  async next() {
    if (this.playing || !this.queue.length) return;
    const item = this.queue.shift(), turn = this.turn;
    this.playing = item;
    this.changed();
    const sound = await item.sound;
    if (turn !== this.turn) return;
    this.prepare();
    const done = () => {
      if (turn !== this.turn) return;
      this.playing = null;
      if (this.queue.length) this.next(); else this.finished();
    };
    const profile = this.profile(item.employeeId);
    if (sound) {
      const source = this.audio().createBufferSource();
      source.buffer = sound;
      source.playbackRate.value = Math.max(0.5, Math.min(1.6, profile.pitch || 1));
      source.connect(this.audio().destination);
      source.onended = done;
      item.stop = () => { source.onended = null; source.stop(); };
      source.start();
      this.onSpoken?.(item.text);
    } else if (sound === null || !this.ttsSupported) {
      done();
    } else {
      const utter = new SpeechSynthesisUtterance(item.text);
      utter.lang = profile.lang || "tr-TR";
      const voice = this.turkishVoice();
      if (voice) utter.voice = voice;
      utter.pitch = Math.max(0, Math.min(2, profile.pitch || 1));
      utter.rate = Math.max(0.5, Math.min(1.6, profile.rate || 1));
      utter.onend = done;
      utter.onerror = done;
      window.speechSynthesis.speak(utter);
      this.onSpoken?.(item.text);
    }
  }

  finished() {
    // Cevaptan sonra kısa süre ad söylenmeden devam sorusu alınır.
    if (this.listening && !this.busy && this.follow && this.answered) this.wakeFor(AWAKE_MS);
    this.answered = false;
    this.changed();
  }

  stopSpeaking() {
    this.turn += 1;
    this.queue = [];
    this.playing?.stop?.();
    this.playing = null;
    if (this.ttsSupported) window.speechSynthesis.cancel();
    this.changed();
  }

  chime() {
    try {
      const ctx = this.audio(), osc = ctx.createOscillator(), gain = ctx.createGain(), t = ctx.currentTime;
      osc.frequency.setValueAtTime(660, t); osc.frequency.setValueAtTime(880, t + 0.08);
      gain.gain.setValueAtTime(0.08, t); gain.gain.exponentialRampToValueAtTime(0.001, t + 0.18);
      osc.connect(gain).connect(ctx.destination); osc.start(t); osc.stop(t + 0.2);
    } catch { /* ses çıkışı yoksa görsel durum yeter */ }
  }

  // -- dinleme -----------------------------------------------------------------------------
  canListen() { return !this.reason(); }

  reason() {
    if (this.local.ready) return navigator.mediaDevices?.getUserMedia ? "" : "Mikrofon yalnızca güvenli adreste çalışır: http://127.0.0.1 veya Tailscale https adresi.";
    if (!this.serverAllows) return "Sesli komut kurulu değil. Sunucuda .\\UPDATE.ps1 -WithVoice çalıştırın; o zamana dek yazılı komut kullanın.";
    if (!this.sttSupported) return "Bu tarayıcı konuşma tanımayı desteklemiyor; yazılı komut kullanın.";
    return this.consent ? "" : "Önce Sesli asistan ekranında tarayıcı tanıma onayını verin.";
  }

  async start() {
    const reason = this.reason();
    if (reason) throw new Error(reason);
    if (this.listening) return;
    this.audio();
    this.listening = true;
    try {
      if (this.local.ready) await this.startLocal(); else this.startBrowser();
    } catch (err) {
      this.stop();
      throw new Error(err.name === "NotAllowedError" ? "Mikrofon izni verilmedi." : err.name === "NotFoundError" ? "Bu cihazda mikrofon bulunamadı." : err.message);
    }
    this.changed();
  }

  async startLocal() {
    const stream = await navigator.mediaDevices.getUserMedia({ audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true, autoGainControl: true } });
    if (!this.listening) { stream.getTracks().forEach((t) => t.stop()); return; }
    this.stream = stream;
    this.input = new AudioContext({ sampleRate: RATE });
    await this.input.audioWorklet.addModule("/static/voice-worklet.js");
    if (!this.listening) return;
    const node = new AudioWorkletNode(this.input, "alodbe-capture", { numberOfOutputs: 0 });
    this.input.createMediaStreamSource(stream).connect(node);
    this.ears = new Endpointer();
    node.port.onmessage = (e) => this.chunk(e.data);
    stream.getAudioTracks()[0].onended = () => { this.stop(); this.changed({ error: "Mikrofon bağlantısı kesildi." }); };
    // Modeller ilk açılışta yüklenir; o sırada söylenen de işlenir ama cevap gecikir.
    this.warming = true;
    let error;
    this.request("/api/voice/warm", "{}", "application/json").then((r) => r.json()).then((s) => { error = s.local?.error; }, (err) => { error = err.message; })
      .finally(() => { this.warming = false; this.changed(error ? { error } : {}); });
  }

  chunk(samples) {
    if (!this.listening) return;
    this.ears.loud = this.speaking ? 2 : 1;  // kendi sesinin yankısı eşiği aşmasın
    const event = this.ears.push(samples);
    if (event?.start) { this.hearing = true; this.wasAwake = this.awake; this.changed(); }
    if (event?.pcm) { this.hearing = false; this.changed(); this.hear(event.pcm); }
  }

  async hear(samples) {
    const pcm = new Int16Array(samples.length);
    for (let i = 0; i < samples.length; i += 1) pcm[i] = Math.max(-1, Math.min(1, samples[i])) * 32767;
    const during = this.speaking || this.busy;
    try {
      const reply = await this.request(`/api/voice/hear?awake=${!!this.wasAwake}&only_wake=${during}`, pcm.buffer, "application/octet-stream");
      if (this.listening) this.decide(await reply.json(), during);
    } catch (err) { this.changed({ error: err.message }); }
  }

  startBrowser() {
    const Rec = window.SpeechRecognition || window.webkitSpeechRecognition;
    const rec = new Rec();
    rec.lang = "tr-TR";
    rec.continuous = true;
    rec.interimResults = true;
    let fails = 0;
    rec.onresult = (event) => {
      fails = 0;
      for (let i = event.resultIndex; i < event.results.length; i += 1) {
        const text = event.results[i][0].transcript || "";
        if (event.results[i].isFinal) this.handleTranscript(text); else this.onHeard(text, false);
      }
    };
    rec.onerror = (event) => {
      if (event.error === "no-speech" || event.error === "aborted") return;
      if (["not-allowed", "service-not-allowed", "audio-capture"].includes(event.error)) this.stop();
      else fails += 1;
      this.changed({ error: event.error === "not-allowed" ? "Mikrofon izni verilmedi." : event.error === "network" ? "Tarayıcının ses tanıma hizmetine ulaşılamadı." : `Ses tanıma hatası: ${event.error}` });
    };
    rec.onend = () => {
      if (this.recognition !== rec) return;
      if (fails > 5) { this.stop(); this.changed({ error: "Ses tanıma art arda kesildi; mikrofon kapatıldı." }); return; }
      setTimeout(() => { if (this.recognition === rec) try { rec.start(); } catch { this.stop(); } }, fails * 1000);
    };
    this.recognition = rec;
    rec.start();
  }

  async handleTranscript(raw) {
    const text = raw.trim(), during = this.speaking || this.busy;
    if (!text) return;
    try {
      const reply = await this.request("/api/voice/understand", JSON.stringify({ text: text.slice(0, 1000), awake: this.awake, only_wake: during }), "application/json");
      this.decide(await reply.json(), during);
    } catch (err) { this.changed({ error: err.message }); }
  }

  // Sunucunun kararı: silence | ignored | stop | wake | command
  decide(heard, during) {
    if (heard.kind === "silence" || heard.kind === "ignored") { this.changed(); return; }
    // Hoparlörden gelen kendi adı komut sayılmaz.
    if (during && heard.kind !== "stop" && this.playing && new RegExp(this.wakeWord, "i").test(this.playing.text)) return;
    this.stopSpeaking();
    if (heard.kind === "stop") {
      this.awakeUntil = 0; this.pending = null; this.answered = false;
      this.onHeard("Durduruldu", true); this.onStop(); this.changed();
    } else if (heard.kind === "wake") {
      this.chime(); this.wakeFor(AWAKE_MS); this.onHeard("Dinliyorum…", true);
    } else {
      this.awakeUntil = 0;
      this.onHeard(heard.text, true);
      if (/^(tekrar(la| et| söyle)?|bir daha söyle|ne dedin)[.?!]*$/i.test(heard.text) && this.lastReply) { this.answered = true; this.speak(...this.lastReply); } else this.command(heard.text);
    }
  }

  wakeFor(ms) {
    this.awakeUntil = Date.now() + ms;
    clearTimeout(this.awakeTimer);
    this.awakeTimer = setTimeout(() => this.changed(), ms + 50);
    this.changed();
  }

  // "Konuş" düğmesi: ad söylemeden tek komut.
  async talk() {
    this.stopSpeaking();
    if (!this.listening) await this.start();
    this.chime();
    this.wakeFor(AWAKE_MS);
  }

  // Aynı anda tek komut çalışır; beklerken gelen son komut sıraya alınır.
  async command(text) {
    if (this.busy) { this.pending = text; return; }
    this.busy = true;
    this.changed();
    try { await this.onCommand(text); } finally {
      this.busy = false;
      const next = this.pending;
      this.pending = null;
      if (next) this.command(next); else if (!this.speaking) this.finished(); else this.changed();
    }
  }

  // Akan cevabı seslendirir. İlk cümle gecikirse kısa bir "Bakıyorum" denir.
  reply(employeeId, { ack = false } = {}) {
    const turn = this.turn;
    const live = () => this.turn === turn;
    let started = false;
    const timer = ack ? setTimeout(() => { if (!started && live()) this.say("Bakıyorum.", employeeId); }, 1200) : 0;
    const lines = new Sentences((s) => { started = true; clearTimeout(timer); if (live()) this.say(s, employeeId); });
    return {
      preview: (text) => lines.preview(text),
      finish: (text) => { clearTimeout(timer); this.lastReply = [text, employeeId]; if (live()) { this.answered = true; lines.finish(text); } },
      cancel: () => clearTimeout(timer),
    };
  }

  stop() {
    this.listening = false;
    this.hearing = false;
    this.awakeUntil = 0;
    const rec = this.recognition;
    this.recognition = null;
    rec?.stop();
    this.stream?.getTracks().forEach((t) => t.stop());
    this.input?.close().catch(() => {});
    this.stream = this.input = null;
    this.changed();
  }
}
