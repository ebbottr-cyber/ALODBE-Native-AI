import datetime as dt
import json
import unittest
import zipfile

from alodbe.autonomous.scheduler import Scheduler
from alodbe.backup import create_backup, list_backups
from alodbe.intelligence.benchmark import score_answer
from alodbe.intelligence.textutil import has_thinking_leak, strip_thinking, turkish_score
from alodbe.memory.store import Memory
from alodbe.modellab import datasets
from alodbe.office.registry import Office
from tests.helpers import FakeEngine, TempRoot


class AcademyTests(TempRoot):
    def setUp(self):
        super().setUp()
        self.core = self.make_core()
        self.core.engine.close()
        self.engine = FakeEngine()
        for part in (self.core.academy, self.core.agent, self.core.tasks):
            part.engine = self.engine
        self.academy = self.core.academy
        self.memory = self.core.memory

    def test_knowledge_pipeline_user_source(self):
        result = self.academy.ingest_knowledge("Python", "Python 1991'de yayımlandı", "kullanıcı notu")
        self.assertEqual(result["status"], "stored")
        fact = self.memory.one("SELECT * FROM facts WHERE id=?", (result["fact_id"],))
        self.assertEqual(fact["source"], "kullanıcı notu")
        self.assertEqual(fact["verified"], 1)
        stages = [e["stage"] for e in reversed(self.memory.events(10))]
        for stage in ("arastirma", "toplama", "dogrulama", "hafiza"):
            self.assertIn(stage, stages)

    def test_web_source_waits_for_verification(self):
        item = self.academy.ingest_knowledge("Hava", "Yarın yağmur var", "https://ornek.com/hava")
        self.assertEqual(item["status"], "collected")
        self.assertEqual(self.memory.facts(), [])
        self.assertEqual(self.academy.verify_research(item["id"], False, "güvenilmez")["status"], "rejected")
        with self.assertRaises(ValueError):
            self.academy.verify_research(item["id"], True)
        self.assertEqual(self.memory.facts(), [])

    def test_feedback_becomes_lesson(self):
        conv = self.memory.new_conversation("t")
        self.memory.add_message(conv, "user", "2+2 kaç?")
        answer = self.memory.add_message(conv, "assistant", "5")
        self.academy.record_feedback(answer, False, "Toplama işlemini kontrol et")
        lesson = self.memory.lessons(1)[0]
        self.assertEqual((lesson["kind"], lesson["task"]), ("failure", "2+2 kaç?"))
        with self.assertRaises(KeyError):
            self.academy.record_feedback(answer - 1, True)  # kullanıcı mesajı

    def skill(self, name="ozet"):
        return self.academy.create_skill(name, "Özet becerisi", "Metni üç maddede özetle.", ["özetle"],
                                         [{"girdi": "Şu metni özetle: Kedi uyudu.", "beklenen": ["kedi"]}])

    def test_skill_lifecycle_and_rollback(self):
        first = self.skill()
        self.assertEqual(first["status"], "draft")
        with self.assertRaises(ValueError):
            self.academy.approve_skill(first["id"])  # testsiz onay yok
        with self.assertRaises(ValueError):
            self.academy.activate_skill(first["id"])  # onaysız kullanım yok
        self.engine.replies = ["1. Kedi uyudu."]
        self.assertEqual(self.academy.test_skill(first["id"])["status"], "tested")
        # İzole test: hafıza/araç istemi yok, yalnızca prosedür.
        self.assertNotIn("Araçlar", self.engine.calls[-1][0]["content"])
        self.academy.approve_skill(first["id"])
        self.assertEqual(self.academy.activate_skill(first["id"])["status"], "active")
        self.assertEqual(len(self.academy.matching_skills("Bunu özetle lütfen")), 1)

        second = self.skill()
        self.assertEqual(second["version"], 2)
        self.engine.replies = ["Kedi uyudu."]
        self.academy.test_skill(second["id"])
        self.academy.approve_skill(second["id"])
        self.academy.activate_skill(second["id"])
        self.assertEqual(self.academy.skill(first["id"])["status"], "retired")
        self.assertEqual(self.academy.rollback_skill("ozet"), {"retired": 2, "active": 1})
        self.assertEqual(self.academy.skill(first["id"])["status"], "active")

    def test_failed_isolated_test(self):
        skill = self.skill()
        self.engine.replies = ["Bilmiyorum."]
        result = self.academy.test_skill(skill["id"])
        self.assertEqual(result["status"], "failed")
        self.assertEqual(result["evaluation"]["gecen"], 0)
        with self.assertRaises(ValueError):
            self.academy.approve_skill(skill["id"])

    def test_skill_requires_tests(self):
        with self.assertRaises(ValueError):
            self.academy.create_skill("x", "", "prosedür", ["x"], [])

    def test_model_draft_is_only_draft(self):
        self.engine.replies = [json.dumps({"ad": "selamlama", "aciklama": "a", "prosedur": "Kibarca selamla",
                                           "tetikleyiciler": ["selam"],
                                           "testler": [{"girdi": "selam", "beklenen": ["merhaba"]}]})]
        self.assertEqual(self.academy.draft_skill_with_model("selamlama")["status"], "draft")
        self.assertEqual(self.academy.matching_skills("selam"), [])

    def test_daily_report_written(self):
        conv = self.memory.new_conversation("t")
        self.memory.add_message(conv, "user", "selam")
        report = self.academy.daily_report()
        self.assertEqual(report["stats"]["mesaj"], 1)
        self.assertTrue((self.core.config.data_dir / "reports" / f"{report['day']}.md").exists())


class DatasetBackupSchedulerTests(TempRoot):
    def test_dataset_time_ordered_holdout(self):
        core = self.make_core()
        with self.assertRaises(ValueError):
            datasets.export(core.memory, self.tmp / "ds")
        for i in range(10):
            conv = core.memory.new_conversation(f"c{i}")
            core.memory.add_message(conv, "user", f"Soru {i}")
            answer = core.memory.add_message(conv, "assistant", f"Cevap {i}")
            core.memory.set_feedback(answer, 1 if i != 3 else -1)
        manifest = datasets.export(core.memory, self.tmp / "ds", name="d1")
        self.assertEqual((manifest["train_rows"], manifest["holdout_rows"]), (7, 2))
        holdout = (self.tmp / "ds" / "d1" / "holdout.jsonl").read_text(encoding="utf-8")
        self.assertIn("Soru 9", holdout)
        self.assertNotIn("Soru 3", (self.tmp / "ds" / "d1" / "train.jsonl").read_text(encoding="utf-8"))
        self.assertEqual(manifest["fine_tuning"], "planned")

    def test_backup_contains_valid_db_and_prunes(self):
        self.write_config("[backup]\nkeep = 2\n")
        core = self.make_core()
        core.memory.add_fact("Yedek bilgisi", "test")
        paths = []
        for _ in range(3):
            paths.append(create_backup(core.memory, core.config))
            import time; time.sleep(1.05)
        self.assertEqual(len(list_backups(core.config)), 2)
        with zipfile.ZipFile(paths[-1]) as archive:
            self.assertIn("config/alodbe.toml", archive.namelist())
            archive.extract("data/alodbe.sqlite3", self.tmp / "restore")
        restored = Memory(self.tmp / "restore" / "data" / "alodbe.sqlite3")
        try:
            self.assertEqual(restored.facts()[0]["content"], "Yedek bilgisi")
        finally:
            restored.close()

    def test_scheduler_backup_always_report_only_if_enabled(self):
        core = self.make_core()
        sched = Scheduler(core.memory, core.config, core.academy, core.guardian)
        self.assertEqual(sched.tick(), ["backup"])
        self.assertEqual(sched.tick(), [])
        self.write_config("[autonomous]\nenabled = true\n")
        cfg = self.load_config()
        sched = Scheduler(core.memory, cfg, core.academy, core.guardian)
        self.assertEqual(sched.tick(), ["daily_report"])

    def test_scheduler_due(self):
        core = self.make_core()
        sched = Scheduler(core.memory, core.config, core.academy, core.guardian)
        last = dt.datetime(2026, 1, 1, 3, 5)
        core.memory.set_maintenance("k", str(last.timestamp()))
        self.assertFalse(sched.due("k", 3, dt.datetime(2026, 1, 1, 23, 0)))
        self.assertFalse(sched.due("k", 3, dt.datetime(2026, 1, 2, 2, 0)))
        self.assertTrue(sched.due("k", 3, dt.datetime(2026, 1, 2, 3, 0)))
        self.assertTrue(sched.due("missing", 3, dt.datetime(2026, 1, 2, 1, 0)))


class TextTests(TempRoot):
    def test_strip_thinking(self):
        self.assertEqual(strip_thinking("<think>gizli</think>Merhaba!"), "Merhaba!")
        self.assertEqual(strip_thinking("gizli düşünce</think>\nCevap"), "Cevap")
        self.assertEqual(strip_thinking("Cevap<think>yarım kalan"), "Cevap")
        self.assertEqual(strip_thinking("Cevap<|im_end|>"), "Cevap")
        self.assertFalse(has_thinking_leak(strip_thinking("<THINK>x</THINK>ok")))

    def test_turkish_score(self):
        tr = turkish_score("Merhaba, size nasıl yardımcı olabilirim? Bu konuda çok bilgi var.")
        en = turkish_score("Hello, how can I help you with this today? It is the answer.")
        self.assertGreater(tr["score"], 0.7)
        self.assertLess(en["score"], 0.3)

    def test_benchmark_scoring(self):
        prompt = {"soru": "Türkiye'nin başkenti neresidir?", "beklenen": ["ankara"]}
        self.assertGreater(score_answer(prompt, "Türkiye'nin başkenti Ankara'dır ve çok güzel bir şehir.")["score"], 0.7)
        self.assertLess(score_answer(prompt, "The capital is Istanbul.")["score"], 0.3)
        self.assertEqual(score_answer(prompt, "<think>x</think> Ankara")["score"], 0.0)

    def test_office_has_ten_characters_sharing_one_model(self):
        status = Office().status()
        self.assertEqual(len(status["employees"]), 10)
        genders = [e["gender"] for e in status["employees"]]
        self.assertEqual((genders.count("kadın"), genders.count("erkek")), (5, 5))
        self.assertEqual(len({e["color"] for e in status["employees"]}), 10)
        self.assertTrue(status["shared_model"])
        self.assertEqual(status["managers"], ["emre", "berfin"])


if __name__ == "__main__":
    unittest.main()
