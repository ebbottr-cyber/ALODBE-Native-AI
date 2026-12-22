"""Yerel ses motoru. Ses yalnızca bellekte işlenir; diske ve günlüğe yazılmaz.

Hızlı model her konuşmada çalışır: "ALODBE" adını ve sabit komutları yakalar. Tutar, tarih ve liste gibi içerik
taşıyan ya da serbest cümlelerde Whisper aynı sesi ikinci kez çözer. Bellek izni Guardian'dan alınır.
"""
from __future__ import annotations

import io
import logging
import os
import threading
import time
import wave
from pathlib import Path

from ..guardian.guardian import Busy
from . import models, text as talk

log = logging.getLogger("alodbe.voice")
RATE = 16000
MAX_SECONDS = 20
LOAD_BYTES = {models.FAST: 700 << 20, models.FULL: 900 << 20, models.SAY: 200 << 20}
IDLE_SECONDS = 15 * 60


class VoiceEngine:
    def __init__(self, root: Path, guardian, wake_word: str = "alodbe", threads: int | None = None):
        self.root, self.guardian, self.wake_word = Path(root), guardian, wake_word
        self.threads = threads or max(2, min(4, (os.cpu_count() or 4) // 2))
        self.loaded: dict = {}
        self.error = ""
        self.used = 0.0
        self._timer = None
        self._listen, self._speak, self._load = threading.Lock(), threading.Lock(), threading.Lock()

    # -- durum ve bellek -----------------------------------------------------------------
    @staticmethod
    def library() -> bool:
        import importlib.util
        return all(importlib.util.find_spec(n) for n in ("sherpa_onnx", "numpy"))

    def status(self) -> dict:
        gaps = models.missing(self.root) + ([] if self.library() else ["sherpa-onnx"])
        return {"ready": not gaps, "missing": gaps, "loaded": sorted(self.loaded), "error": self.error}

    def _require(self):
        """numpy ve sherpa-onnx isteğe bağlıdır; kurulmadan içe aktarılmaz."""
        if gaps := self.status()["missing"]:
            raise RuntimeError(f"Yerel ses kurulu değil ({', '.join(gaps)}). Kurulum: .\\UPDATE.ps1 -WithVoice")

    def _model(self, name: str):
        with self._load:
            self.used = time.monotonic()
            if name not in self.loaded:
                self._require()
                self.guardian.check_model_load(LOAD_BYTES[name])
                self.loaded[name] = self._build(name)
                log.info("Ses modeli yüklendi: %s", name)
                self._watch()
            return self.loaded[name]

    def _build(self, name: str):
        import sherpa_onnx as so
        folder = self.root / name
        if name == models.FAST:
            return so.OfflineRecognizer.from_omnilingual_asr_ctc(model=str(folder / "model.int8.onnx"), tokens=str(folder / "tokens.txt"),
                                                                num_threads=self.threads)
        if name == models.FULL:
            return so.OfflineRecognizer.from_whisper(encoder=str(folder / "small-encoder.int8.onnx"), decoder=str(folder / "small-decoder.int8.onnx"),
                                                     tokens=str(folder / "small-tokens.txt"), language="tr", task="transcribe", num_threads=self.threads)
        vits = so.OfflineTtsVitsModelConfig(model=str(folder / "tr_TR-fahrettin-medium.onnx"), tokens=str(folder / "tokens.txt"),
                                            data_dir=str(folder / "espeak-ng-data"))
        return so.OfflineTts(so.OfflineTtsConfig(model=so.OfflineTtsModelConfig(vits=vits, num_threads=self.threads)))

    def _watch(self):
        if self._timer is None:
            self._timer = threading.Timer(60, self._idle)
            self._timer.daemon = True
            self._timer.start()

    def _idle(self):
        self._timer = None
        if self.loaded and time.monotonic() - self.used > IDLE_SECONDS:
            self.unload()
        elif self.loaded:
            self._watch()

    def unload(self):
        with self._listen, self._speak, self._load:
            self.loaded.clear()

    def close(self):
        if self._timer:
            self._timer.cancel()
        self.unload()

    def warm(self) -> None:
        """Mikrofon açılınca çağrılır: ilk komut model yüklemesini beklemez. Bellek yetmezse eldekiyle sürer."""
        self._model(models.FAST)
        for name in (models.SAY, models.FULL):
            try:
                self._model(name)
            except Busy as exc:
                self.error = str(exc)
                return
        self.error = ""

    # -- dinleme ---------------------------------------------------------------------------
    def _speech(self, samples) -> bool:
        import sherpa_onnx as so
        config = so.VadModelConfig()
        config.silero_vad.model = str(self.root / "silero-vad" / "silero_vad.onnx")
        config.silero_vad.min_speech_duration = 0.06
        config.silero_vad.threshold = 0.4
        config.sample_rate = RATE
        vad = so.VoiceActivityDetector(config, buffer_size_in_seconds=MAX_SECONDS + 5)
        for i in range(0, len(samples) - 511, 512):
            vad.accept_waveform(samples[i:i + 512])
        vad.flush()
        return not vad.empty()

    def _decode(self, name: str, samples):
        recognizer = self._model(name)
        stream = recognizer.create_stream()
        if name == models.FULL:
            # Motor, üretilecek parça sayısını sesin süresiyle sınırlar; kısa Türkçe cümlenin sonu kırpılmasın.
            import numpy as np
            samples = np.concatenate([samples, np.zeros(2 * RATE, dtype=np.float32)])
        stream.accept_waveform(RATE, samples)
        recognizer.decode_stream(stream)
        return stream.result

    def hear(self, pcm: bytes, awake: bool = False, only_wake: bool = False) -> dict:
        """16 kHz mono PCM16 -> komut. Uyandırma adı yoksa duyulan metin geri verilmez."""
        self._require()
        import numpy as np
        if len(pcm) % 2 or not RATE // 5 <= len(pcm) // 2 <= MAX_SECONDS * RATE:
            raise ValueError(f"Ses 0,2 ile {MAX_SECONDS} saniye arasında, 16 kHz PCM16 olmalı")
        self.guardian.check_new_task()
        started = time.monotonic()
        samples = np.frombuffer(pcm, dtype="<i2").astype(np.float32) / 32768

        def result(kind, text="", engine=""):
            return {"kind": kind, "text": text, "engine": engine, "ms": int((time.monotonic() - started) * 1000)}
        if not self._listen.acquire(timeout=10):
            raise Busy("Önceki ses hâlâ çözülüyor")
        try:
            if not self._speech(samples):
                return result("silence")
            first = self._decode(models.FAST, samples)
            heard = talk.latin(first.text).strip()
            woke, rest = talk.wake(heard, self.wake_word)
            # Konuşurken söylenen tek kısa "dur" sıkça "do", "dor" diye duyulur; susmak zararsızdır.
            if talk.is_stop(rest) or (only_wake and len(rest) <= 4 and rest.lower().startswith("d") and " " not in rest):
                return result("stop", rest, "hızlı")
            if not woke and (only_wake or not awake):
                return result("ignored")
            if not rest:
                return result("wake" if woke else "silence")
            quick = talk.command(rest)
            if quick and quick[1] not in talk.CONTENT and quick[0] in talk.PHRASES:
                return result("command", quick[0], "hızlı")
            try:
                full = self._decode(models.FULL, self._after_wake(samples, first, rest) if woke else samples).text.strip()
            except Busy as exc:  # bellek yetmiyorsa hızlı modelin duyduğu kullanılır
                self.error, full = str(exc), ""
            if talk.is_stop(full):
                return result("stop", full, "tam")
            if full and talk.empty(full):
                if not quick:
                    return result("silence")
                full = ""
            full = talk.wake(full, self.wake_word)[1] or rest
            exact = talk.command(full)
            if quick and not exact:  # tam model komutu bozduysa hızlı modelin eksiksiz komutu geçerlidir
                return result("command", quick[0], "hızlı")
            return result("command", exact[0] if exact else full, "tam" if full != rest else "hızlı")
        finally:
            self._listen.release()

    def _after_wake(self, samples, first, rest: str):
        """Uyandırma adını sesten keser: Whisper bu adı tanımadığı için cümlenin başını bozar."""
        tokens, times = list(first.tokens), list(first.timestamps)
        if len(tokens) != len(times):
            return samples
        size = len("".join(tokens).strip()) - len(rest)
        count = 0
        for token, at in zip(tokens, times):
            if count >= size and token.strip():
                return samples[max(0, int((at - 0.12) * RATE)):]
            count += len(token)
        return samples

    # -- konuşma -----------------------------------------------------------------------------
    def say(self, text: str, speed: float = 1.0) -> bytes:
        self._require()
        import numpy as np
        line = talk.spoken(text)
        if not line:
            return b""
        self.guardian.check_new_task()
        with self._speak:
            audio = self._model(models.SAY).generate(line, sid=0, speed=max(0.6, min(1.6, speed)))
        data = (np.clip(np.array(audio.samples, dtype=np.float32), -1, 1) * 32767).astype("<i2").tobytes()
        out = io.BytesIO()
        with wave.open(out, "wb") as handle:
            handle.setnchannels(1)
            handle.setsampwidth(2)
            handle.setframerate(audio.sample_rate)
            handle.writeframes(data)
        return out.getvalue()
