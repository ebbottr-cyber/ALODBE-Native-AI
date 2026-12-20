// ALODBE sesli asistan (tarayıcı tabanlı, ücretsiz).
// - Sesli cevap: speechSynthesis. Panel sunucuda (RDP) açıldığında Windows'un yerel sesleri kullanılır.
// - Sesli komut: SpeechRecognition. Chrome/Edge sesi işlemek için buluta gönderebilir; bu yüzden yalnızca
//   yapılandırma izin verdiğinde VE kullanıcı panelde açıkça onay verdiğinde etkinleşir.
// - Mikrofon yoksa: yazılı komut + sesli cevap.

const CONSENT_KEY = "alodbe.voice.consent";
const SPEAK_KEY = "alodbe.voice.speak";

export class Voice {
  constructor({ onCommand = () => {}, onStatus = () => {} } = {}) {
    this.onCommand = onCommand;
    this.onStatus = onStatus;
    this.profiles = {};
    this.serverAllows = false;
    this.wakeWord = "alodbe";
    this.listening = false;
    this.recognition = null;
    this.awake = false;
    this.voices = [];
    if (this.ttsSupported) {
      const load = () => { this.voices = window.speechSynthesis.getVoices(); this.onStatus(this.status()); };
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

  configure(serverStatus, employees) {
    this.serverAllows = !!serverStatus.browser_recognition_allowed;
    this.wakeWord = (serverStatus.wake_word || "alodbe").toLowerCase();
    for (const e of employees) this.profiles[e.id] = e.voice || { pitch: 1, rate: 1, lang: "tr-TR" };
    this.onStatus(this.status());
  }

  turkishVoice() {
    return this.voices.find((v) => v.lang && v.lang.toLowerCase().startsWith("tr")) || null;
  }

  status() {
    const tr = this.turkishVoice();
    return {
      tts: this.ttsSupported, stt: this.sttSupported, serverAllows: this.serverAllows, consent: this.consent,
      listening: this.listening, turkishVoice: tr ? `${tr.name}${tr.localService ? " (yerel)" : " (çevrimiçi)"}` : null,
      voiceCount: this.voices.length, wakeWord: this.wakeWord, speakReplies: this.speakReplies,
    };
  }

  speak(text, employeeId) {
    if (!this.ttsSupported || !text) return false;
    const profile = this.profiles[employeeId] || { pitch: 1, rate: 1, lang: "tr-TR" };
    const utter = new SpeechSynthesisUtterance(String(text).slice(0, 1200));
    utter.lang = profile.lang || "tr-TR";
    const voice = this.turkishVoice();
    if (voice) utter.voice = voice;
    utter.pitch = Math.max(0, Math.min(2, profile.pitch || 1));
    utter.rate = Math.max(0.5, Math.min(1.6, profile.rate || 1));
    window.speechSynthesis.cancel();
    window.speechSynthesis.speak(utter);
    return true;
  }

  stopSpeaking() {
    if (this.ttsSupported) window.speechSynthesis.cancel();
  }

  canListen() {
    return this.sttSupported && this.serverAllows && this.consent;
  }

  start() {
    if (!this.canListen()) {
      throw new Error(!this.sttSupported ? "Bu tarayıcı konuşma tanımayı desteklemiyor; yazılı komut kullanın."
        : !this.serverAllows ? "Sesli komut yapılandırmada kapalı (config: [voice] browser_recognition = true)."
          : "Önce Sesli asistan ekranında mikrofon onayını verin.");
    }
    if (this.listening) return;
    const Rec = window.SpeechRecognition || window.webkitSpeechRecognition;
    const rec = new Rec();
    rec.lang = "tr-TR";
    rec.continuous = true;
    rec.interimResults = false;
    rec.onresult = (event) => {
      for (let i = event.resultIndex; i < event.results.length; i += 1) {
        if (!event.results[i].isFinal) continue;
        this.handleTranscript(event.results[i][0].transcript || "");
      }
    };
    rec.onerror = (event) => {
      this.onStatus({ ...this.status(), error: event.error === "not-allowed" ? "Mikrofon izni verilmedi" :
        event.error === "no-speech" ? null : `Ses tanıma hatası: ${event.error}` });
    };
    rec.onend = () => {
      if (this.listening) {
        try { rec.start(); } catch (err) { this.listening = false; this.onStatus(this.status()); }
      }
    };
    this.recognition = rec;
    this.listening = true;
    rec.start();
    this.onStatus(this.status());
  }

  stop() {
    this.listening = false;
    this.awake = false;
    if (this.recognition) this.recognition.stop();
    this.recognition = null;
    this.onStatus(this.status());
  }

  // "ALODBE, ..." ile başlayan cümle komut olarak gönderilir; yalnızca "ALODBE" denirse sonraki cümle komuttur.
  handleTranscript(raw) {
    const text = raw.trim();
    const norm = text.toLocaleLowerCase("tr-TR").replace(/[.,!?]/g, "");
    const words = [this.wakeWord, "alodbe", "alo dbe", "alodbi", "alo db"];
    const hit = words.find((w) => norm.startsWith(w));
    if (hit) {
      const rest = text.slice(hit.length).replace(/^[\s,.:;!?-]+/, "");
      if (rest) { this.awake = false; this.onCommand(rest); } else { this.awake = true; this.onStatus({ ...this.status(), awake: true }); }
    } else if (this.awake) {
      this.awake = false;
      this.onCommand(text);
    }
    return hit || this.awake;
  }
}
