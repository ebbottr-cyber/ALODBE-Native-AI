"""Motor testleri.

- Sahte sunucu testi: llama-server yerine tests/fake_llama_server.py kullanılır; süreç başlatma,
  sağlık denetimi, düşünme metninin gizlenmesi, boşaltma ve hata yolları test edilir.
- Gerçek model testi: ALODBE_TEST_LLAMA_SERVER ve ALODBE_TEST_GGUF ortam değişkenleri verilirse
  gerçek llama-server ve gerçek GGUF dosyasıyla uçtan uca çalışır; verilmezse atlanır (NOT_RUN).
"""
import json
import os
import shutil
import sys
import unittest
from pathlib import Path

from alodbe.intelligence.engine import EngineError, estimate_model_bytes
from tests.helpers import TempRoot

FAKE = Path(__file__).with_name("fake_llama_server.py")


class EngineFakeServerTests(TempRoot):
    def setUp(self):
        super().setUp()
        if os.name == "nt":
            self.skipTest("Sahte sunucu betiği Windows'ta doğrudan çalıştırılamaz")
        runtime = self.tmp / "runtime"
        runtime.mkdir()
        launcher = runtime / "llama-server"
        launcher.write_text(f"#!/bin/sh\nexec {sys.executable} {FAKE} \"$@\"\n")
        launcher.chmod(0o755)
        (self.tmp / "models").mkdir()
        (self.tmp / "models" / "kucuk.gguf").write_bytes(b"GGUF" + b"\0" * 1024)
        self.write_config(f'[runtime]\nllama_server = "{launcher}"\n[model]\nload_timeout_seconds = 20\n')
        self.core = self.make_core()

    def test_lifecycle(self):
        engine = self.core.engine
        self.assertEqual(engine.default_model(), "kucuk.gguf")
        status = engine.load()
        self.assertEqual(status["state"], "ready")
        answer = engine.chat([{"role": "user", "content": "selam"}])
        self.assertTrue(answer["text"].startswith("Merhaba!"))
        self.assertNotIn("gizli", answer["text"])
        payload = json.loads(answer["text"].split(" ", 1)[1])
        self.assertEqual(payload["thinking"], {"enable_thinking": False})
        argv = payload["argv"]
        for flag in ("--load-mode", "--no-webui", "--reasoning", "--jinja"):
            self.assertIn(flag, argv)
        self.assertEqual(argv[argv.index("-c") + 1], "4096")
        self.assertEqual(argv[argv.index("--host") + 1], "127.0.0.1")
        self.assertEqual(engine.status()["requests"], 1)
        pid = engine.status()["pid"]
        self.assertIn(pid, [p.pid for p in self.core.guardian.process_tree()])
        engine.unload()
        self.assertEqual(engine.status()["state"], "unloaded")
        # Çıkarım isteği modeli yeniden yükler.
        self.assertTrue(engine.chat([{"role": "user", "content": "tekrar"}])["text"].startswith("Merhaba!"))

    def test_profile_reload_and_stream(self):
        engine = self.core.engine
        shutil.copy(self.tmp / "models" / "kucuk.gguf", self.tmp / "models" / "secili.gguf")
        engine.load("secili.gguf")
        engine.set_profile("fast")
        self.assertIsNone(engine.process)
        previews = []
        reply = engine.chat([{"role": "user", "content": "selam"}], preview=previews.append)
        self.assertEqual(reply["model"], "secili.gguf")
        self.assertIn("2048", reply["text"])
        self.assertEqual(previews, [reply["text"]])
        self.assertNotIn("gizli", reply["text"])
        self.assertEqual(engine.status()["last_metrics"]["tokens_per_second"], 8.25)

    def test_path_traversal_rejected(self):
        with self.assertRaises(EngineError):
            self.core.engine.load("../config/alodbe.toml")
        with self.assertRaises(EngineError):
            self.core.engine.load("yok.gguf")

    def test_crashing_server_reported(self):
        bad = self.tmp / "runtime" / "llama-server"
        bad.write_text("#!/bin/sh\ncase \"$*\" in *--help*) echo --port; exit 0;; esac\nexit 3\n")
        with self.assertRaises(EngineError) as ctx:
            self.core.engine.load()
        self.assertIn("kod 3", str(ctx.exception))
        self.assertEqual(self.core.engine.status()["state"], "error")

    def test_estimate(self):
        path = self.tmp / "models" / "kucuk.gguf"
        self.assertGreater(estimate_model_bytes(path, 8192), estimate_model_bytes(path, 4096))


@unittest.skipUnless(os.environ.get("ALODBE_TEST_LLAMA_SERVER") and os.environ.get("ALODBE_TEST_GGUF"),
                     "Gerçek llama-server/GGUF verilmedi (NOT_RUN)")
class EngineRealServerTests(TempRoot):
    def test_real_llama_server(self):
        server = Path(os.environ["ALODBE_TEST_LLAMA_SERVER"]).resolve()
        (self.tmp / "models").mkdir()
        shutil.copy(os.environ["ALODBE_TEST_GGUF"], self.tmp / "models" / "test.gguf")
        self.write_config(f'[runtime]\nllama_server = "{server.as_posix()}"\n'
                          "[model]\ncontext = 2048\nthreads = 2\nmax_tokens = 16\nload_timeout_seconds = 120\n")
        core = self.make_core()
        status = core.engine.load()
        self.assertEqual(status["state"], "ready")
        answer = core.engine.chat([{"role": "user", "content": "Merhaba"}], max_tokens=8)
        self.assertIsInstance(answer["text"], str)
        self.assertIn(answer["finish_reason"], ("stop", "length"))
        used = core.guardian.usage_bytes()
        self.assertLess(used, core.config.ram_budget_bytes)
        core.engine.unload()
        self.assertEqual(core.engine.status()["state"], "unloaded")


if __name__ == "__main__":
    unittest.main()
