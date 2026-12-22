"""Yerel ses: metin kuralları, model indirici, motor kararları ve API. Gerçek model gerektiren test ayrıca işaretlidir."""
import datetime as dt
import hashlib
import importlib.util
import io
import json
import os
import tarfile
import types
import unittest
from pathlib import Path

from alodbe import config as config_module
from alodbe.guardian.guardian import Busy
from alodbe.voice import models, status, text as talk
from alodbe.voice.engine import RATE, VoiceEngine
from tests.helpers import TempRoot

NOW = dt.datetime(2026, 12, 22, 15)
NUMPY = importlib.util.find_spec("numpy") is not None
GUARD = types.SimpleNamespace(check_new_task=lambda: None, check_model_load=lambda size: None)


class TextTest(unittest.TestCase):
    def test_wake_word_tolerates_mishearing(self):
        for heard, rest in (("Alodbe, saat kaç", "saat kaç"), ("alogbe yarın", "yarın"), ("abo be saat kaç", "saat kaç"), ("alod'be bana", "bana"),
                            ("Hey Alodbe bugün", "bugün"), ("alobe sat", "sat"), ("aвo bе saat", "saat"), ("ALODBE", "")):
            self.assertEqual(talk.wake(talk.latin(heard)), (True, rest), heard)
        for heard in ("Alo bir şey diyeceğim", "aldım verdim", "abone oldum", "Allah'a şükür", "bugün hava güzel", "olabilir", "", "alışveriş listesi"):
            self.assertFalse(talk.wake(heard)[0], heard)

    def test_numbers_become_digits(self):
        for said, out in (("dört yüz elli lira harcadım", "450 lira harcadım"), ("yirmi dokuz ekime", "29 ekime"), ("yarın dokuzda", "yarın 9'da"),
                          ("bin iki yüz elli üç lira", "1253 lira"), ("iki yüz bin lira", "200000 lira"), ("bir şey sor", "bir şey sor"),
                          ("yüzü güzel", "yüzü güzel"), ("iki üç gün", "2 3 gün"), ("yüzde otuz", "yüzde 30")):
            self.assertEqual(talk.digits(said), out)

    def test_commands_are_repaired_but_not_invented(self):
        for heard, intent, part in (("bu ayne kadar harcadım", "money_report", "bu ay ne kadar"), ("bugün neğim var", "briefing", "neyim"),
                                    ("yarın dokuzda faturayı ödememi hatırlardı", "remind", "hatırlat"), ("markete dört yüz elli lira harcadım", "money", "450 lira"),
                                    ("alış verişlistesine süt ekmek ve zeytinekle", "list_add", "zeytin ekle"), ("en az yüzde otuz marcılı ürünleri listere", "list", "marjlı ürünleri listele")):
            found = talk.command(heard, NOW)
            self.assertEqual(found[1], intent, heard)
            self.assertIn(part, found[0])
        for heard in ("mutfakta gaz kokusu var ne yapmalıyım", "annem beni hep hatırlardı", "dün akşam ne kadar güldük", "bana kısa bir özür mesajı yaz"):
            self.assertIsNone(talk.command(heard, NOW), heard)
        self.assertNotIn("saat 2", talk.command("yarın iki ekmek almamı hatırlat", NOW)[0])  # sayı saate çevrilmez

    def test_stop_and_noise(self):
        self.assertTrue(all(talk.is_stop(t) for t in ("Dur.", "sus", "Tamam, dur", "yeter!")))
        self.assertFalse(talk.is_stop("durumu göster"))
        self.assertTrue(all(talk.empty(t) for t in ("2", "Altyazı M.K.", "İzlediğiniz için teşekkürler.", "...")))
        self.assertFalse(talk.empty("evet"))

    def test_spoken_text(self):
        for written, said in (("**Tamam** 14:30'da 👍", "Tamam on dört otuzda"), ("Gider 3.450,5 TL (%42)", "Gider üç bin dört yüz elli virgül beş lira (yüzde kırk iki)"),
                              ("Bak: https://a.b/c?d=1", "Bak: bağlantı"), ("- Süt\n- Ekmek", "Süt. Ekmek")):
            self.assertEqual(talk.spoken(written), said)
        self.assertNotIn("print", talk.spoken("Şöyle:\n```\nprint(1)\n```"))

    def test_brief_keeps_facts(self):
        self.assertEqual(talk.brief("saat kaç", "22 Aralık 2026 Salı, saat 03.54.\n(Sunucunun saati)"), "Saat 03.54.")
        self.assertEqual(talk.brief("bugün günlerden ne", "22 Aralık 2026 Salı. (Sunucunun saati)"), "22 Aralık 2026 Salı.")
        self.assertEqual(talk.brief("x", "Kuruldu: 23 Aralık 09.00.\nBildirim panelde görünür; açın."), "Kuruldu: 23 Aralık 09.00.")

    def test_understand(self):
        self.assertEqual(talk.understand("bugün hava güzel", False, False), {"kind": "ignored", "text": ""})  # duyulan metin dönmez
        self.assertEqual(talk.understand("saat kaç", True, False)["kind"], "command")
        self.assertEqual(talk.understand("saat kaç", True, True)["kind"], "ignored")
        self.assertEqual(talk.understand("alodbe", False, True)["kind"], "wake")
        self.assertEqual(talk.understand("alodbe dur", False, True)["kind"], "stop")


class ModelTest(TempRoot):
    def archive(self, names):
        out = io.BytesIO()
        with tarfile.open(fileobj=out, mode="w:bz2") as tar:
            for name in names:
                info = tarfile.TarInfo(name)
                info.size = 3
                tar.addfile(info, io.BytesIO(b"abc"))
        return out.getvalue()

    def spec(self, data, **extra):
        return {"id": "m", "url": "https://x/m.tar.bz2", "size": len(data), "sha256": hashlib.sha256(data).hexdigest(), "files": ["a.onnx", "d/"]} | extra

    def test_install_keeps_only_listed_files(self):
        data, root = self.archive(["p/a.onnx", "p/big.onnx", "p/d/x"]), self.tmp / "v"
        models.install(root, lambda line: None, lambda url, timeout: io.BytesIO(data), [self.spec(data)])
        files = sorted(p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file())
        self.assertEqual(files, ["m/.ok", "m/a.onnx", "m/d/x"])

    def test_archive_cannot_write_outside(self):
        data, root = self.archive(["p/a.onnx", "p/d/../../../../kacak"]), self.tmp / "v"
        with self.assertRaises(tarfile.TarError):
            models.install(root, lambda line: None, lambda url, timeout: io.BytesIO(data), [self.spec(data)])
        self.assertEqual(list(self.tmp.rglob("kacak")), [])

    def test_wrong_hash_or_size_is_rejected(self):
        data = self.archive(["p/a.onnx", "p/d/x"])
        for bad in ({"sha256": "0" * 64}, {"size": len(data) - 1}, {"size": len(data) + 1}):
            with self.assertRaises(RuntimeError):
                models.install(self.tmp / "v", lambda line: None, lambda url, timeout: io.BytesIO(data), [self.spec(data, **bad)])
            self.assertEqual(list((self.tmp / "v").iterdir()), [])

    def test_catalog_is_pinned(self):
        for m in models.MODELS:
            self.assertRegex(m["sha256"], r"^[0-9a-f]{64}$")
            self.assertTrue(m["url"].startswith("https://github.com/k2-fsa/sherpa-onnx/releases/download/"))


class FakeEngine(VoiceEngine):
    """Çözücüler betiklidir: hızlı ve tam modelin duyduğu metin elle verilir."""
    def __init__(self, fast, full="", busy=False):
        super().__init__(Path("yok"), GUARD)
        self.answers, self.calls, self.busy = {models.FAST: fast, models.FULL: full}, [], busy

    def _require(self):
        pass

    def _speech(self, samples):
        return True

    def _decode(self, name, samples):
        self.calls.append((name, len(samples)))
        if self.busy and name == models.FULL:
            raise Busy("RAM")
        text = self.answers[name]
        return types.SimpleNamespace(text=text, tokens=list(text), timestamps=[i * 0.05 for i in range(len(text))])


@unittest.skipUnless(NUMPY, "numpy yalnızca -WithVoice ile kurulur")
class EngineTest(unittest.TestCase):
    pcm = b"\x01\x00" * RATE * 3

    def test_background_talk_is_dropped_without_text(self):
        voice = FakeEngine("bugün hava çok güzel")
        heard = voice.hear(self.pcm)
        self.assertEqual((heard["kind"], heard["text"]), ("ignored", ""))
        self.assertEqual([c[0] for c in voice.calls], [models.FAST])

    def test_fixed_command_skips_big_model(self):
        voice = FakeEngine("alodbe bugün neğim var")
        self.assertEqual(voice.hear(self.pcm)["text"], "bugün neyim var")
        self.assertEqual(len(voice.calls), 1)

    def test_amount_is_checked_by_big_model_on_cut_audio(self):
        voice = FakeEngine("alodbe markete dört yüz lira harcadım", "Markete 450 lira harcadım.")
        self.assertIn("450 lira", voice.hear(self.pcm)["text"])
        self.assertLess(voice.calls[1][1], voice.calls[0][1])  # "Alodbe" sesi kesildi

    def test_broken_big_result_falls_back(self):
        voice = FakeEngine("alodbe alışveriş listesine süt ekle", "Alışveriş listesine sü")
        self.assertEqual(voice.hear(self.pcm)["text"], "alışveriş listesine süt ekle")
        self.assertEqual(FakeEngine("alodbe nasılsın", busy=True).hear(self.pcm)["text"], "nasılsın")
        self.assertEqual(FakeEngine("d", "2").hear(self.pcm, awake=True)["kind"], "silence")

    def test_wake_stop_and_speaking(self):
        self.assertEqual(FakeEngine("alodbe").hear(self.pcm)["kind"], "wake")
        self.assertEqual(FakeEngine("dur").hear(self.pcm, only_wake=True)["kind"], "stop")
        self.assertEqual(FakeEngine("дој").hear(self.pcm, only_wake=True)["kind"], "stop")
        self.assertEqual(FakeEngine("dor").hear(self.pcm)["kind"], "ignored")
        self.assertEqual(FakeEngine("saat kaç").hear(self.pcm, awake=True, only_wake=True)["kind"], "ignored")

    def test_audio_limits(self):
        for bad in (b"", b"\x00" * 100, b"\x00" * 32001, b"\x00\x00" * RATE * 21):
            with self.assertRaises(ValueError):
                FakeEngine("x").hear(bad)


class ApiTest(TempRoot):
    def setUp(self):
        super().setUp()
        self.core = self.fake_core(["Tamam."])
        self.addCleanup(self.core.close)

    def test_status_without_install(self):
        info = status(self.core.config, self.core.voice)
        self.assertEqual((info["status"], info["offline_stt"], info["local"]["ready"]), ("partial", "not_installed", False))
        self.assertIn("omnilingual-300m-int8", info["local"]["missing"])
        with self.assertRaisesRegex(RuntimeError, "WithVoice"):
            self.core.voice.warm()

    def test_spoken_reply_gets_short_answer_rule(self):
        seen = []
        chat = self.core.engine.chat
        self.core.engine.chat = lambda messages, **k: seen.append(messages[0]["content"]) or chat(messages, **k)
        self.core.agent.chat("nasıl daha iyi uyurum", spoken=True)
        self.core.agent.chat("nasıl daha iyi uyurum")
        self.assertIn("sesli okunacak", seen[0])
        self.assertNotIn("sesli okunacak", seen[-1])

    def test_browser_switch(self):
        path = self.tmp / "config" / "alodbe.toml"
        path.write_text('[server]\nport = 8765\n\n[voice]\nbrowser_recognition = false  # not\nwake_word = "alodbe"\n', encoding="utf-8")
        config_module.write_switches(path, "voice", {"browser_recognition": True})
        self.assertIn("browser_recognition = true  # not", path.read_text(encoding="utf-8"))
        self.assertTrue(config_module.load(root=self.tmp).raw["voice"]["browser_recognition"])


@unittest.skipUnless(os.environ.get("ALODBE_TEST_VOICE") and VoiceEngine.library(), "gerçek ses modelleri yok (ALODBE_TEST_VOICE=klasör)")
class RealVoiceTest(unittest.TestCase):
    def test_round_trip(self):
        from alodbe.voice.check import self_check
        voice = VoiceEngine(Path(os.environ["ALODBE_TEST_VOICE"]), GUARD)
        self.addCleanup(voice.close)
        result = self_check(voice)
        self.assertTrue(result["ok"], json.dumps(result, ensure_ascii=False))
