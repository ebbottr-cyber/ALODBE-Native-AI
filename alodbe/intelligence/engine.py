"""ALODBE Intelligence: llama.cpp (llama-server) ile doğrudan GGUF çıkarımı.

Ollama, Hermes veya Codex kullanılmaz. ALODBE, llama.cpp'nin llama-server programını kendi alt
süreci olarak yalnızca 127.0.0.1 üzerinde, rastgele boş bir portta başlatır, Job Object bütçesi
içinde tutar, boşta kalınca kapatır ve zaman aşımlarını yönetir. Aynı anda tek model yüklüdür.
"""
from __future__ import annotations

import json
import logging
import os
import re
import socket
import subprocess
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

from ..guardian.guardian import GB, Busy, Guardian
from .profiles import PROFILES, settings_for
from .textutil import strip_thinking

log = logging.getLogger("alodbe.intelligence")

# Context başına KV önbelleği ve süreç ek yükü için muhafazakâr tahmin (4B'ye kadar modeller).
KV_PER_1K_CONTEXT = 160 * 1024 ** 2
PROCESS_OVERHEAD = 400 * 1024 ** 2


# Yerel llama-server isteklerinde sistem/ortam vekil sunucusu (proxy) kullanılmaz.
LOCAL = urllib.request.build_opener(urllib.request.ProxyHandler({}))


class EngineError(RuntimeError):
    pass


def free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def estimate_model_bytes(model_path: Path, context: int) -> int:
    return int(model_path.stat().st_size * 1.05) + KV_PER_1K_CONTEXT * (context // 1024) + PROCESS_OVERHEAD


def read_stream(response, preview, reasoning_off=False):
    """llama-server SSE yanıtını ayrıştır. Araç JSON'u ve düşünme bloklarını önizleme."""
    raw, finish, usage, timings = "", None, {}, {}
    last = 0.0
    for line in response:
        if not line.startswith(b"data:"):
            continue
        data = line[5:].strip()
        if data == b"[DONE]":
            break
        item = json.loads(data)
        if "error" in item:
            raise EngineError("Model akış sırasında hata döndürdü")
        usage = item.get("usage") or usage
        timings = item.get("timings") or timings
        choice = (item.get("choices") or [{}])[0]
        finish = choice.get("finish_reason") or finish
        delta = choice.get("delta") or {}
        raw += delta.get("content") or ""
        # Şablon açılış etiketini gizlemiş olabilir. Belirsiz çıktıyı bitene dek beklet.
        if not reasoning_off and not re.search(r"</(?:think|thinking|reasoning)>", raw, re.I):
            continue
        now = time.monotonic()
        if now - last < 0.08:
            continue
        visible = strip_thinking(re.sub(r"<[^>]*$", "", raw))
        if len(visible) > 24 and "{" not in visible[:24] and not visible.startswith("`"):
            preview(visible)
            last = now
    if not finish:
        raise EngineError("Model yanıt akışı tamamlanamadı")
    return {"choices": [{"message": {"content": raw}, "finish_reason": finish}],
            "usage": usage, "timings": timings}


class LlamaEngine:
    supports_preview = True

    def __init__(self, config, guardian: Guardian):
        self.config = config
        self.guardian = guardian
        self.server_path: Path = config.llama_server
        self.models_dir: Path = config.models_dir
        self.profile = guardian.memory.get_maintenance("model_profile") or "balanced"
        if self.profile not in PROFILES:
            self.profile = "balanced"
        self.settings = settings_for(config.model, self.profile)
        self.last_metrics = {}
        self._resume_model = None
        self.process: subprocess.Popen | None = None
        self.port: int | None = None
        self.model_file: str | None = None
        self.state = "unloaded"
        self.error = ""
        self.loaded_at: float | None = None
        self.last_used: float | None = None
        self.requests = 0
        self.total_latency_ms = 0
        self._flags: set[str] | None = None
        self.threads_used: int | None = None
        self._stop = threading.Event()
        self._watchdog = threading.Thread(target=self._idle_loop, name="alodbe-idle", daemon=True)
        self._watchdog.start()

    # -- keşif ---------------------------------------------------------------------
    def installed_models(self) -> list[dict]:
        if not self.models_dir.exists():
            return []
        result = []
        for path in sorted(self.models_dir.glob("*.gguf")):
            meta_path = path.with_suffix(path.suffix + ".json")
            meta = {}
            if meta_path.exists():
                try:
                    meta = json.loads(meta_path.read_text(encoding="utf-8"))
                except (OSError, ValueError):
                    meta = {"error": "meta okunamadı"}
            result.append({"file": path.name, "size_bytes": path.stat().st_size, "meta": meta})
        return result

    def runtime_available(self) -> bool:
        return self.server_path.is_file()

    def default_model(self) -> str | None:
        if self._resume_model:
            return self._resume_model
        configured = self.settings.get("file") or ""
        if configured:
            return configured
        models = self.installed_models()
        return models[0]["file"] if models else None

    def supported_flags(self) -> set[str]:
        """llama-server sürümleri arasında bayraklar değişir; desteklenenler --help'ten okunur."""
        if self._flags is None:
            try:
                out = subprocess.run([str(self.server_path), "--help"], capture_output=True, text=True,
                                     timeout=30, creationflags=_no_window(), errors="replace")
                self._flags = set(re.findall(r"(--[a-z0-9][a-z0-9-]*)", out.stdout + out.stderr))
            except (OSError, subprocess.SubprocessError) as exc:
                raise EngineError(f"llama-server çalıştırılamadı: {exc}") from exc
        return self._flags

    def dynamic_threads(self) -> int:
        """Dinamik CPU yönetimi: yapılandırılan iş parçacığı sayısı üst sınırdır; diğer servisler (ör. trading
        botları) çekirdekleri meşgul ediyorsa model daha az iş parçacığıyla başlatılır (en az 1)."""
        configured = int(self.settings["threads"])
        try:
            import psutil
            per_cpu = psutil.cpu_percent(interval=0.3, percpu=True)
        except Exception:
            return configured
        idle = sum(1 for value in per_cpu if value < 50)
        return min(configured, max(1, idle))

    def command(self, model_path: Path, port: int) -> list[str]:
        flags = self.supported_flags()
        self.threads_used = self.dynamic_threads()
        cmd = [str(self.server_path), "-m", str(model_path), "-c", str(self.settings["context"]),
               "-t", str(self.threads_used), "--host", "127.0.0.1", "--port", str(port), "-np", "1"]
        # Ağırlıklar özel belleğe yüklenir: Job Object bütçesi gerçek kullanımı kapsar.
        if "--load-mode" in flags:
            cmd += ["--load-mode", "none"]
        elif "--no-mmap" in flags:
            cmd += ["--no-mmap"]
        if "--no-webui" in flags:
            cmd += ["--no-webui"]
        if "--reasoning" in flags:
            cmd += ["--reasoning", "off"]
        elif "--reasoning-budget" in flags:
            cmd += ["--reasoning-budget", "0"]
        if "--jinja" in flags:
            cmd += ["--jinja"]
        return cmd

    # -- yaşam döngüsü ---------------------------------------------------------------
    def set_profile(self, profile: str) -> None:
        """Çıkarım sürerken çalışan modeli değiştirme. Yeni ayarları ilk istekte yükle."""
        settings = settings_for(self.config.model, profile)
        if not self.guardian.try_hold_inference():
            raise Busy("Model şu anda yanıt üretiyor. Yanıt bitince yeniden deneyin.")
        try:
            with self.guardian.model_slot(wait_seconds=0):
                if profile == self.profile:
                    return
                self.guardian.memory.set_maintenance("model_profile", profile)
                if self.state == "ready":
                    self._resume_model = self.model_file
                    self._stop_process()
                self.state, self.model_file, self.loaded_at = "unloaded", None, None
                self.settings, self.profile = settings, profile
                self.threads_used = self.last_used = None
                self.error, self.last_metrics = "", {}
                self.requests = self.total_latency_ms = 0
        finally:
            self.guardian.release_inference()

    def status(self) -> dict:
        alive = self.process is not None and self.process.poll() is None
        if self.state == "ready" and not alive:
            self.state, self.error = "error", "llama-server beklenmedik şekilde kapandı"
        avg = self.total_latency_ms // self.requests if self.requests else None
        return {
            "state": self.state if self.runtime_available() else "runtime_missing",
            "runtime": str(self.server_path), "runtime_available": self.runtime_available(),
            "model": self.model_file, "default_model": self.default_model(), "pid": self.process.pid if alive else None,
            "context": self.settings["context"], "threads": self.settings["threads"], "threads_used": self.threads_used,
            "loaded_at": self.loaded_at, "last_used": self.last_used, "requests": self.requests,
            "profile": self.profile, "last_metrics": self.last_metrics, "max_tokens": self.settings["max_tokens"],
            "avg_latency_ms": avg, "error": self.error,
            "idle_unload_minutes": self.settings["idle_unload_minutes"],
        }

    def load(self, model_file: str | None = None) -> dict:
        model_file = model_file or self._resume_model or self.default_model()
        if not self.runtime_available():
            raise EngineError("llama.cpp çalışma zamanı bulunamadı (runtime/llama). install.ps1 ile kurun.")
        if not model_file:
            raise EngineError("Kurulu GGUF model yok. Önce panelden veya 'models download' ile model indirin.")
        path = (self.models_dir / Path(model_file).name).resolve()
        if path.parent != self.models_dir.resolve() or path.suffix.lower() != ".gguf" or not path.is_file():
            raise EngineError(f"Model dosyası bulunamadı: {model_file}")
        with self.guardian.model_slot():
            if self.state == "ready" and self.model_file == path.name and self._alive():
                return self.status()
            self._stop_process()
            self.guardian.check_model_load(estimate_model_bytes(path, self.settings["context"]))
            port = free_port()
            cmd = self.command(path, port)
            log_path = self.config.data_dir / "logs" / "llama-server.log"
            log_path.parent.mkdir(parents=True, exist_ok=True)
            if log_path.exists() and log_path.stat().st_size > 5 * 1024 * 1024:
                log_path.replace(log_path.with_suffix(".log.1"))
            self.state, self.error, self.model_file = "loading", "", path.name
            log.info("Model yükleniyor: %s", path.name)
            with log_path.open("ab") as handle:
                self.process = subprocess.Popen(cmd, stdout=handle, stderr=subprocess.STDOUT,
                                                stdin=subprocess.DEVNULL, creationflags=_no_window(),
                                                cwd=str(self.server_path.parent))
            self.port = port
            deadline = time.monotonic() + self.settings["load_timeout_seconds"]
            while time.monotonic() < deadline:
                if self.process.poll() is not None:
                    self.state, self.error = "error", f"llama-server çıktı (kod {self.process.returncode}); " \
                                                     f"ayrıntı: {log_path}"
                    self.process = None
                    raise EngineError(self.error)
                if self._health():
                    self.state, self.loaded_at, self.last_used = "ready", time.time(), time.time()
                    self._resume_model = None
                    log.info("Model hazır: %s (port %s)", path.name, port)
                    return self.status()
                time.sleep(0.5)
            self._stop_process()
            self.state, self.error = "error", "Model yükleme zaman aşımına uğradı"
            raise EngineError(self.error)

    def unload(self) -> dict:
        with self.guardian.model_slot():
            self._stop_process()
            self._resume_model = None
            self.state, self.model_file, self.loaded_at = "unloaded", None, None
        return self.status()

    def close(self):
        self._stop.set()
        self._stop_process()

    def _alive(self) -> bool:
        return self.process is not None and self.process.poll() is None

    def _stop_process(self):
        proc, self.process, self.port = self.process, None, None
        if proc is None or proc.poll() is not None:
            return
        proc.terminate()
        try:
            proc.wait(timeout=15)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=15)
        log.info("llama-server durduruldu")

    def _health(self) -> bool:
        try:
            with LOCAL.open(f"http://127.0.0.1:{self.port}/health", timeout=2) as resp:
                return resp.status == 200
        except (urllib.error.URLError, OSError, ValueError):
            return False

    def _idle_loop(self):
        while not self._stop.wait(30):
            minutes = self.settings["idle_unload_minutes"]
            if minutes and self.state == "ready" and self.last_used and \
                    time.time() - self.last_used > minutes * 60:
                if not self.guardian.try_hold_inference():
                    continue  # Çıkarım sürüyor; model boşaltılmaz.
                try:
                    log.info("Model %d dakika boşta kaldı; boşaltılıyor", minutes)
                    self.unload()
                except Busy:
                    pass
                finally:
                    self.guardian.release_inference()

    # -- çıkarım --------------------------------------------------------------------
    def chat(self, messages: list[dict], max_tokens: int | None = None, temperature: float | None = None,
             preview=None) -> dict:
        with self.guardian.inference_slot():
            if not (self.state == "ready" and self._alive()):
                self.load()
            budget = int(max_tokens or self.settings["max_tokens"])
            if self.profile == "fast":
                budget = min(budget, self.settings["max_tokens"])
            body = {
                "messages": messages, "stream": preview is not None,
                "max_tokens": budget,
                "temperature": float(self.settings["temperature"] if temperature is None else temperature),
                # Tekrar cezası düşük tutulur: Türkçede ekler doğal olarak yinelenir.
                "top_p": 0.9, "top_k": 30, "min_p": 0.05, "repeat_penalty": 1.05,
                "chat_template_kwargs": {"enable_thinking": False},
                "cache_prompt": True,  # ortak sistem istemi önbelleği: cevap süresini kısaltır
            }
            if preview is not None:
                body["stream_options"] = {"include_usage": True}
            request = urllib.request.Request(
                f"http://127.0.0.1:{self.port}/v1/chat/completions", data=json.dumps(body).encode(),
                headers={"Content-Type": "application/json"}, method="POST")
            started = time.monotonic()
            try:
                with LOCAL.open(request, timeout=self.settings["request_timeout_seconds"]) as resp:
                    if preview is not None and resp.headers.get_content_type() == "text/event-stream":
                        payload = read_stream(resp, preview, "--reasoning" in self.supported_flags())
                    else:
                        payload = json.loads(resp.read().decode("utf-8"))
            except ValueError as exc:
                raise EngineError("Model yanıtı okunamadı") from exc
            except TimeoutError as exc:
                raise EngineError("Model cevabı zaman aşımına uğradı") from exc
            except urllib.error.HTTPError as exc:
                detail = exc.read().decode("utf-8", "replace")[:300]
                raise EngineError(f"llama-server hata döndürdü ({exc.code}): {detail}") from exc
            except (urllib.error.URLError, OSError) as exc:
                raise EngineError(f"llama-server'a ulaşılamadı: {exc}") from exc
            latency = int((time.monotonic() - started) * 1000)
            choice = (payload.get("choices") or [{}])[0]
            raw = (choice.get("message") or {}).get("content") or ""
            self.last_used = time.time()
            self.requests += 1
            self.total_latency_ms += latency
            usage = payload.get("usage") or {}
            tokens = usage.get("completion_tokens")
            rate = (payload.get("timings") or {}).get("predicted_per_second")
            measured = isinstance(rate, (float, int)) and 0 < rate < 1e6
            if not measured:
                rate = tokens * 1000 / latency if tokens and latency else None
            self.last_metrics = {"latency_ms": latency, "tokens": tokens, "model": self.model_file,
                                 "tokens_per_second": round(rate, 2) if rate else None,
                                 "rate_type": "generation" if measured else "request"}
            return {"metrics": self.last_metrics, "text": strip_thinking(raw), "latency_ms": latency, "model": self.model_file,
                    "finish_reason": choice.get("finish_reason"), "tokens": usage.get("completion_tokens")}


def _no_window() -> int:
    return 0x08000000 if os.name == "nt" else 0  # CREATE_NO_WINDOW


__all__ = ["LlamaEngine", "EngineError", "estimate_model_bytes", "GB"]
