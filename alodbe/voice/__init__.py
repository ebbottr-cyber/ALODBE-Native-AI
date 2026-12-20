"""ALODBE Voice: tarayıcı tabanlı sesli asistan.

- Sesli cevap (TTS): tarayıcının speechSynthesis API'si. Panel sunucuda (RDP) açıldığında Windows'un yerel
  SAPI sesleri kullanılır ve çevrimdışı çalışır; Türkçe ses için Windows'ta Türkçe konuşma paketi gerekir.
- Sesli komut (STT): tarayıcının SpeechRecognition API'si. Chrome/Edge bu sesi işlemek için buluta (Google/
  Microsoft) gönderebilir; bu nedenle varsayılan KAPALIDIR ve yapılandırma + panelde açık onay gerektirir.
- Çevrimdışı konuşma tanıma (ör. whisper.cpp) bu sürümde YOKTUR (planned).
- Mikrofon yoksa: yazılı komut + sesli cevap kullanılabilir.
"""
from __future__ import annotations

STATUS = "partial"


def status(config=None) -> dict:
    voice = ((config.raw or {}).get("voice") if config is not None else None) or {}
    return {"status": STATUS, "tts": "browser speechSynthesis (sunucuda açıldığında yerel SAPI, çevrimdışı)",
            "stt": "browser SpeechRecognition (çevrimiçi olabilir; varsayılan kapalı)",
            "offline_stt": "planned", "browser_recognition_allowed": bool(voice.get("browser_recognition", False)),
            "wake_word": voice.get("wake_word", "alodbe")}
