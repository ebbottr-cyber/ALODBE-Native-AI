"""1.2.2 profil, önbellek, çalışma sırası ve karşılaştırma testleri."""
import datetime as dt
import json
import time
from unittest.mock import patch

from alodbe.academy.practice import comparisons, next_lesson, schedule_practice
from alodbe.academy.recall import study_facts
from alodbe.guardian.guardian import Busy
from alodbe.intelligence.engine import EngineError, read_stream
from alodbe.intelligence.profiles import settings_for
from tests.helpers import TempRoot
from tests.test_academy_v2 import tiny_exam, tiny_pack


class ProfileTest(TempRoot):
    def test_profile_persist_and_lock(self):
        core = self.make_core()
        engine = core.engine
        with core.guardian.inference_slot():
            with self.assertRaises(Busy):
                engine.set_profile("fast")
        with self.assertRaises(ValueError):
            engine.set_profile("unknown")
        self.assertEqual(engine.profile, "balanced")
        engine.set_profile("fast")
        self.assertEqual(self.make_core().engine.settings["context"], 2048)
        self.assertEqual(engine.settings["max_tokens"], 256)
        engine.set_profile("training")
        self.assertEqual(engine.settings["context"], 8192)
        self.assertEqual(engine.settings["max_tokens"], 1024)
        self.assertEqual(engine.settings["threads"], 8)
        engine.set_profile("balanced")
        self.assertEqual(engine.settings, core.config.model)
        self.assertEqual(settings_for(core.config.model | {"threads": 1}, "fast")["threads"], 1)

    def test_fast_prompt_limits_context(self):
        core = self.fake_core()
        for n in range(7):
            core.memory.add_fact(f"güneş enerjisi {n}", "test")
        conversation = core.memory.new_conversation("Konu")
        for i in range(12):
            core.memory.add_message(conversation, "assistant" if i%2 else "user", str(i))
        core.engine.profile = "fast"
        result = core.agent.chat("güneş", conversation)
        self.assertEqual(len(core.engine.calls[-1]), 6)
        self.assertEqual(len(result["used_memory"]), 2)
        self.assertEqual(len(core.memory.history(conversation, 30)), 14)

    def test_cache_scope_expiry_and_external_write(self):
        core = self.make_core()
        db = core.memory
        fid = db.add_fact("Deniz kaplumbağası", "T", scope="employee", owner="arin")
        def lookup(agent="arin"):
            return db.recall("Deniz", agent, 2)
        lookup()[0]["content"] = "geçersiz"
        self.assertEqual(lookup()[0]["content"], "Deniz kaplumbağası")
        self.assertEqual(db.cache_hits, 1)
        self.assertEqual(lookup("sinem"), [])
        self.make_core().memory.deactivate_fact(fid)
        self.assertEqual(lookup(), [])
        db.add_fact("Deniz kıyısı", "T", memory_type="short", expires_at=time.time()+30)
        self.assertTrue(lookup())
        with patch("alodbe.memory.store.now", return_value=time.time()+90):
            self.assertFalse(lookup())

    def test_stream_previews(self):
        def lines(parts):
            for text in parts:
                yield b"data: " + json.dumps({"choices": [{"delta": {"content": text}}]}).encode()
            yield b'data: {"choices":[{"finish_reason":"stop"}],"usage":{"completion_tokens":9}}'
            yield b'data: [DONE]'
        out = []
        result = read_stream(lines(["<think>gizli</think>Şu an görünen Türkçe cevap metnidir."]), out.append)
        self.assertEqual(out, ["Şu an görünen Türkçe cevap metnidir."])
        self.assertEqual(result["usage"]["completion_tokens"], 9)
        out.clear()
        read_stream(lines(['{"arac":"hesap","girdi":{"deger":"123"}}']), out.append, True)
        self.assertFalse(out)
        with self.assertRaises(EngineError):
            read_stream([b'data: [DONE]'], out.append)


class StudyTest(TempRoot):
    def setup_classroom(self, autonomous=False):
        core = self.fake_core(["yanlış", "yanlış", "Giderler listelenir.", "Enflasyondan arındırılmış getiri."],
                              autonomous=autonomous)
        core.training.import_pack(tiny_pack())
        core.training.import_exam(tiny_exam())
        return core

    def test_approval_is_required(self):
        core = self.setup_classroom()
        search = lambda employee: study_facts(core.memory, employee, "masraf")
        self.assertFalse(search("arin"))
        with self.assertRaises(ValueError):
            schedule_practice(core.training)
        core.training.approve(["test.arin"])
        self.assertTrue(search("arin"))
        self.assertFalse(search("sinem"))
        core.training.rollback(["test.arin"])
        self.assertFalse(search("arin"))
        self.assertIsNone(next_lesson(core.memory))

    def test_retest_and_comparison(self):
        core = self.setup_classroom()
        training = core.training
        training.approve(["test.arin"])
        first = schedule_practice(training)
        with self.assertRaises(Busy):
            schedule_practice(training)
        training.execute_run(first["id"])
        self.assertEqual(len(training.retraining()), 2)
        self.assertIsNone(comparisons(core.memory)[0]["delta"])
        second = schedule_practice(training)
        training.execute_run(second["id"])
        self.assertFalse(training.retraining())
        self.assertIsNone(next_lesson(core.memory))
        self.assertEqual(comparisons(core.memory)[0]["delta"], 100)
        self.assertIn("+100.0 puan", core.academy.daily_report()["content"])
        self.assertNotIn("Giderler listelenir.", core.engine.calls[0][0]["content"])
        core.memory.execute("UPDATE exam_answers SET question_id='farkli' WHERE run_id=?", (first["id"],))
        self.assertIsNone(comparisons(core.memory)[0]["delta"])

    def test_night_default_and_opt_out(self):
        core = self.setup_classroom()
        night = core.scheduler.night
        self.assertFalse(core.config.autonomous_enabled)
        self.assertTrue(night.status()["enabled"])
        night.enable(False)
        self.assertFalse(self.make_core().scheduler.night.status()["enabled"])

    def test_night_window_and_limits(self):
        core = self.setup_classroom(True)
        core.training.approve(["test.arin"])
        night = core.scheduler.night
        now = dt.datetime.now().replace(hour=2)
        night.enable(False)
        self.assertIsNone(night.tick(now))
        night.enable(True)
        self.assertIsNone(night.tick(now.replace(hour=5)))
        with core.guardian.inference_slot():
            self.assertIsNone(night.tick(now))
        with patch.object(core.guardian, "resources", return_value={"cpu_percent": 87}):
            self.assertIsNone(night.tick(now))
        with patch.object(core.guardian, "resources", return_value={"cpu_percent": 5}):
            with patch.object(core.guardian, "check_new_task", side_effect=Busy("RAM")):
                self.assertIsNone(night.tick(now))
            run = night.tick(now)
            self.assertTrue(run)
            night.enable(False)
            self.assertEqual(core.training.run(run["id"])["status"], "cancelled")
            night.enable(True)
            self.assertIsNone(night.tick(now))
            self.assertIsNotNone(night.tick(now + dt.timedelta(days=1)))

    def test_night_report(self):
        core = self.setup_classroom(True)
        core.training.approve(["test.arin"])
        core.scheduler.night.enable(True)
        now = dt.datetime.now().replace(hour=2)
        with patch.object(core.guardian, "resources", return_value={"cpu_percent": 5}):
            run = core.scheduler.night.tick(now)
        with patch("alodbe.academy.training.dt") as clock:
            clock.datetime.now.return_value = now
            core.training.execute_run(run["id"])
        self.assertEqual(core.training.run(run["id"])["status"], "done")
        self.assertIn("Akademi sonuçları", core.memory.one("SELECT content FROM reports")["content"])
        night = core.scheduler.night
        night.tick(now.replace(hour=6, minute=59))
        self.assertEqual(night.reports(), [])
        night.tick(now.replace(hour=7))
        night.tick(now.replace(hour=8))
        self.assertEqual(len(night.reports()), 1)
        report = night.reports(True)[0]
        self.assertEqual(report["completed"], 1)
        self.assertEqual(report["passed"], 0)
        self.assertIn("Bütçe", report["lessons"])
        self.assertEqual(report["runs"][0]["repeat"], ["Bütçe", "Enflasyon"])
        self.make_core().scheduler.night.acknowledge(report["day"])
        self.assertFalse(night.reports(True))
        self.assertTrue(night.reports())

    def test_multiple_agents_spacing_and_restart(self):
        core = self.setup_classroom()
        core.training.import_pack(tiny_pack("sinem"))
        core.training.import_exam(tiny_exam("sinem"))
        core.training.approve(["test.arin", "test.sinem"])
        night = core.scheduler.night
        now = dt.datetime.now().replace(hour=1,minute=0)
        with patch.object(core.guardian, "resources", return_value={"cpu_percent": 20}):
            first = night.tick(now)
            core.training.cancel(first["id"])
            self.assertIsNone(night.tick(now + dt.timedelta(minutes=14)))
            second = night.tick(now + dt.timedelta(minutes=15))
            self.assertNotEqual(first["agent"], second["agent"])
            core.training.cancel(second["id"])
            self.assertIsNone(night.tick(now + dt.timedelta(minutes=31)))
        restarted = self.make_core().scheduler.night
        restarted.tick(now + dt.timedelta(days=1, hours=9))
        report = restarted.reports(True)[0]
        self.assertEqual(len(report["runs"]), 2)
        self.assertEqual(report["completed"], 0)

    def test_empty_morning_explains_missing_model(self):
        core = self.fake_core(available=False)
        night = core.scheduler.night
        now = dt.datetime.now().replace(hour=1)
        self.assertIsNone(night.tick(now))
        night.tick(now.replace(hour=7))
        report = night.reports()[0]
        self.assertIn("llama-server", report["reason"])
        self.assertFalse(report["runs"])
        with self.assertRaises(KeyError):
            night.acknowledge("2000-01-01")
