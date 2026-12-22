"""ALODBE Core: modülleri kurar, başlatır ve kapatır."""
from __future__ import annotations

import json
import logging
import time
from logging.handlers import RotatingFileHandler

from . import VERSION, voice
from .academy.academy import Academy
from .academy.training import Training
from .academy.practice import NightStudy
from .agent.agent import Agent
from .assistant.assistant import Assistant
from .agent.tools import Workspace, build_tools
from .autonomous.scheduler import Scheduler
from .autonomous.tasks import TaskManager
from .commerce.commerce import Commerce
from .config import Config
from .guardian.guardian import Guardian
from .intelligence.catalog import Downloader
from .intelligence.engine import LlamaEngine
from .memory.store import Memory
from .modellab import datasets
from .office.meetings import MeetingManager
from .office.registry import Office
from .office.state import StateTracker
from .voice.engine import VoiceEngine

log = logging.getLogger("alodbe")


def setup_logging(config: Config):
    logs = config.data_dir / "logs"
    logs.mkdir(parents=True, exist_ok=True)
    handler = RotatingFileHandler(logs / "alodbe.log", maxBytes=2_000_000, backupCount=3, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    root = logging.getLogger()
    if not any(isinstance(h, RotatingFileHandler) for h in root.handlers):
        root.addHandler(handler)
    root.setLevel(logging.INFO)


def expected_rules_digest(config: Config) -> str | None:
    """Kurulum kaydındaki rules.py özeti; geliştirme ortamında kayıt yoksa denetim atlanır."""
    manifest = config.root / "install.json"
    if not manifest.exists():
        return None
    try:
        return json.loads(manifest.read_text(encoding="utf-8-sig")).get("RulesSha256")
    except (OSError, ValueError):
        raise RuntimeError("install.json okunamadı; güvenlik kuralları doğrulanamıyor") from None


class Core:
    def __init__(self, config: Config, apply_job_limit: bool = False):
        self.config = config
        self.started_at = time.time()
        config.data_dir.mkdir(parents=True, exist_ok=True)
        config.models_dir.mkdir(parents=True, exist_ok=True)
        self.memory = Memory(config.database)
        self.guardian = Guardian(self.memory, config.ram_budget_bytes, config.system_ram_limit_percent,
                                 config.internet_enabled, expected_rules_digest(config))
        if apply_job_limit and not self.guardian.apply_job_limit() and self.guardian.job.supported:
            raise RuntimeError(f"Job Object bellek sınırı uygulanamadı: {self.guardian.job.error}")
        self.engine = LlamaEngine(config, self.guardian)
        self.office = Office()
        self.states = StateTracker(self.memory, self.office)
        self.academy = Academy(self.memory, self.engine, config.data_dir / "reports")
        self.academy.office = self.office
        self.workspace = Workspace(config.workspace)
        self.commerce = Commerce(self.memory, self.guardian, self.engine, config)
        self.assistant = Assistant(self.memory, self.guardian, self.engine, self.academy, self.commerce)
        self.tools = build_tools(self.memory, self.workspace, self.academy, self.commerce, self.assistant)
        self.agent = Agent(self.memory, self.guardian, self.engine, self.academy, self.tools, self.office, self.states)
        self.tasks = TaskManager(self.memory, self.guardian, self.engine, self.office, self.agent, self.academy,
                                 self.states, config)
        self.agent.tasks = self.tasks
        self.agent.commerce = self.commerce
        self.agent.assistant = self.assistant
        self.meetings = MeetingManager(self.memory, self.engine, self.office, self.states)
        self.training = Training(self.memory, self.engine, self.guardian, self.office, self.agent, self.academy)
        self.scheduler = Scheduler(self.memory, config, self.academy, self.guardian)
        self.scheduler.office = self.office
        self.scheduler.night = NightStudy(self.training)
        self.scheduler.study = self.assistant.study
        self.downloader = Downloader(config.models_dir)
        self.voice = VoiceEngine(config.models_dir / "voice", self.guardian, config.raw["voice"]["wake_word"])
        self.memory.event("sistem", "başlangıç", {"surum": VERSION})

    def start_background(self):
        self.training.start()
        self.tasks.start()
        self.scheduler.start()
        self.commerce.start()

    def close(self):
        self.assistant.study.stop(5)
        self.commerce.stop()
        self.scheduler.stop()
        self.tasks.stop()
        self.training.stop()
        self.voice.close()
        self.engine.close()
        self.memory.close()

    def health(self) -> dict:
        res = self.guardian.resources()
        try:
            db = self.memory.integrity()
        except Exception as exc:  # Sağlık uç noktası hata vermemeli; durumu raporlamalı.
            db = f"hata: {exc}"
        engine = self.engine.status()
        ok = db == "ok" and res["within_budget"]
        return {
            "status": "ok" if ok else "degraded", "name": "ALODBE", "version": VERSION,
            "uptime_seconds": int(time.time() - self.started_at),
            "model": {"state": engine["state"], "model": engine["model"], "default_model": engine["default_model"],
                      "runtime_available": engine["runtime_available"]},
            "memory_db": db, "ram": {"alodbe_bytes": res["alodbe_ram_bytes"], "budget_bytes": res["alodbe_ram_budget_bytes"],
                                     "system_percent": res["system_ram_percent"], "system_ok": res["system_ok"]},
            "job_object": res["job_object"].get("active", False),
            "commerce": {"worker_alive": self.commerce.queue.status()["worker_alive"], "network": self.commerce.fetcher.enabled},
            "internet_enabled": self.config.internet_enabled, "autonomous_enabled": self.config.autonomous_enabled,
        }

    def modules(self) -> dict:
        return {
            "core": "active", "intelligence": "active", "memory": "active (v2: kapsam, çelişki, düzeltme)",
            "agent": "active", "academy": "active", "guardian": "active", "web": "active",
            "tasks": "active (kuyruk, uzman dağıtımı, yeniden deneme)",
            "model_lab": "dataset_export_only (fine-tuning planned)",
            "academy_v2": "active (eğitim paketleri, onay merkezi, seviye sınavları; hafıza tabanlı, fine-tuning değil)",
            "autonomous": "enabled" if self.config.autonomous_enabled else
                          "disabled (kullanıcı görevleri, gece programı ve bakım yedeği bağımsızdır)",
            "commerce": f"active (15 araç; ağ erişimi {'açık' if self.commerce.fetcher.enabled else 'kapalı'}; satın alma yok)",
            "assistant": f"active (günlük araçlar, Türkçe denetimi; kendi kendine eğitim {'açık' if self.assistant.study.enabled() else 'kapalı'})",
            "voice": voice.status(self.config, self.voice)["status"], "office": "active (10 karakter, 3D ofis tarayıcıda)",
            "datasets": datasets.status(self.memory)["verified_pairs"],
        }
