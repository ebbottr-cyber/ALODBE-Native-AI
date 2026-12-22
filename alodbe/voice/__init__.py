"""ALODBE Voice: yerel sesli komut ve sesli cevap.

- Yerel yol (önerilen): ses panelden bu sunucuya gelir, burada yazıya çevrilir ve saklanmaz. Buluta gitmez.
  İsteğe bağlı kurulur (-WithVoice). Hızlı model "ALODBE" adını ve komutu, Whisper serbest cümleyi tanır.
- Yedek yol: tarayıcının SpeechRecognition / speechSynthesis özellikleri. Chrome ve Edge tanımada sesi buluta
  gönderebilir; bu yüzden yapılandırma ve panelde açık onay ister.
"""
from __future__ import annotations


def status(config=None, engine=None) -> dict:
    voice = ((config.raw or {}).get("voice") if config is not None else None) or {}
    local = engine.status() if engine else {"ready": False, "missing": ["motor"], "loaded": [], "error": ""}
    return {"status": "active" if local["ready"] else "partial", "local": local, "offline_stt": "active" if local["ready"] else "not_installed",
            "tts": "yerel Türkçe ses" if local["ready"] else "browser speechSynthesis (sunucuda açıldığında yerel SAPI, çevrimdışı)",
            "stt": "yerel" if local["ready"] else "browser SpeechRecognition (çevrimiçi olabilir; varsayılan kapalı)",
            "browser_recognition_allowed": bool(voice.get("browser_recognition", False)),
            "wake_word": voice.get("wake_word", "alodbe")}
