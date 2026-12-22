"""Testler için ortak yardımcılar. Sahte motor yalnızca birim testlerinde kullanılır;
gerçek motor testi tests/test_engine_real.py içindedir."""
from __future__ import annotations

import shutil
import tempfile
import unittest
from pathlib import Path

from alodbe import config as config_mod
from alodbe.core import Core

ROOT = Path(__file__).resolve().parents[1]


class FakeEngine:
    """Önceden verilen cevapları sırayla döndüren motor (birim testleri için)."""

    def __init__(self, replies=None, available=True):
        self.replies = list(replies or [])
        self.available = available
        self.calls: list[list[dict]] = []
        self.model_file = "sahte.gguf" if available else None
        self.settings = {"context": 4096}
        self.fail_next = None

    def runtime_available(self):
        return self.available

    def default_model(self):
        return self.model_file

    def chat(self, messages, max_tokens=None, temperature=None):
        self.calls.append(messages)
        if self.fail_next is not None:
            exc, self.fail_next = self.fail_next, None
            raise exc
        text = self.replies.pop(0) if self.replies else "Tamam."
        return {"text": text, "latency_ms": 5, "model": self.model_file, "finish_reason": "stop", "tokens": 3}

    def close(self):
        pass

    def status(self):
        return {"state": "ready" if self.available else "unloaded", "model": self.model_file,
                "default_model": self.model_file}


class TempRoot(unittest.TestCase):
    """Her test için geçici bir ALODBE kökü (config kopyası, boş data/models)."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="alodbe-test-"))
        (self.tmp / "config").mkdir()
        shutil.copy(ROOT / "config" / "alodbe.toml", self.tmp / "config" / "alodbe.toml")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def write_config(self, text: str):
        (self.tmp / "config" / "alodbe.toml").write_text(text, encoding="utf-8")

    def load_config(self):
        return config_mod.load(root=self.tmp)

    def make_core(self, **kwargs) -> Core:
        core = Core(self.load_config(), **kwargs)
        self.addCleanup(core.close)
        return core

    def fake_core(self, replies=None, available=True, internet=False, autonomous=False) -> Core:
        """Gerçek Core; yalnızca dil modeli sahte motorla değiştirilir (birim testleri için)."""
        extra = ""
        if internet:
            extra += "[internet]\nenabled = true\n"
        if autonomous:
            extra += "[autonomous]\nenabled = true\n"
        if extra:
            self.write_config(extra)
        core = self.make_core()
        core.engine.close()
        engine = FakeEngine(replies, available)
        for part in (core, core.academy, core.agent, core.tasks, core.meetings, core.training, core.assistant):
            part.engine = engine
        return core
