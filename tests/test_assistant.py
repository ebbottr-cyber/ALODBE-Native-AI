"""Kişisel asistan: Türkçe denetimi, günlük araçlar, bilgi bankası ve kendi kendine eğitim."""
import datetime as dt
import sqlite3
import subprocess
import sys
import time
from pathlib import Path

from alodbe.assistant import turkish as tr
from alodbe.assistant.daily import parse
from alodbe.assistant.evaluate import retrieval_test, scenario_test, self_check, train
from alodbe.memory.store import Memory
from tests.helpers import TempRoot

ROOT = Path(__file__).parents[1]
NOW = dt.datetime(2026, 12, 22, 15, 10)


class Base(TempRoot):
    def make(self, replies=None):
        self.core = self.fake_core(replies)
        self.addCleanup(self.core.close)
        self.a = self.core.assistant
        self.a.daily.clock = lambda: self.now
        self.now = NOW
        return self.core

    def say(self, text):
        return self.core.agent.chat(text)


class TurkishTest(TempRoot):
    def test_scenarios(self):
        self.assertEqual(scenario_test()["failed"], [])

    def test_suffixes_follow_pronunciation(self):
        for word, case, out in (("Trendyol", "de", "Trendyol'da"), ("Emre", "in", "Emre'nin"), ("9", "de", "9'da"), ("6", "i", "6'yı"), ("1990", "de", "1990'da"),
                                ("15", "de", "15'te"), ("Kemal", "e", "Kemal'e"), ("Ürgüp", "den", "Ürgüp'ten"), ("Ankara", "i", "Ankara'yı"), ("1000", "e", "1000'e")):
            self.assertEqual(tr.suffix(word, case), out)

    def test_numbers(self):
        self.assertEqual([tr.number_words(n) for n in (0, 1000, 1453, 2_001_000)], ["sıfır", "bin", "bin dört yüz elli üç", "iki milyon bin"])

    def test_clean_text_untouched(self):
        for path in (ROOT / "alodbe/assistant/knowledge").glob("0*.md"):
            text = path.read_text(encoding="utf-8").split("\n\n", 2)[2]
            self.assertEqual(tr.correct(text)[1], [], path.name)

    def test_foreign_text_detected_unless_requested(self):
        self.assertEqual(tr.severe(tr.polish("Bu ürün 很好 olur.")[1]), ["yabanci_harf"])
        self.assertEqual(tr.severe(tr.polish("You should check the price and the quality of this.")[1]), ["yabanci_dil"])
        self.assertEqual(tr.polish("The price is not in the list.", "Bunu İngilizceye çevir: fiyat listede yok")[1], [])

    def test_question_about_spelling_is_not_altered(self):
        self.assertEqual(tr.polish("Doğrusu herkes; herkez yanlıştır.", "herkez nasıl yazılır")[0], "Doğrusu herkes; herkez yanlıştır.")

    def test_repeat_and_truncation(self):
        same = "Bu çözüm uzun vadede çok daha uygundur."
        self.assertEqual(tr.polish(f"{same} {same}")[0], same)
        self.assertIn("devam et", tr.polish("İlk cümle burada tamamlandı. İkinci cümle yarım", truncated=True)[0])


class DailyTest(Base):
    def test_reminder_flow(self):
        self.make()
        r = self.say("yarın 9'da doktoru aramamı hatırlat")
        self.assertFalse(r["model_used"])
        self.assertIn("Doktoru aramak — 23 Aralık 2026 Çarşamba (yarın) 09.00", r["reply"])
        self.assertEqual(self.a.daily.due(), [])
        self.now = NOW + dt.timedelta(days=1)
        self.assertEqual([x["new"] for x in self.a.daily.due()], [True])
        self.assertEqual([x["new"] for x in self.a.daily.due()], [False])
        self.assertIn("tamamlandı", self.say("#1 hatırlatıcıyı tamamladım, bitti")["reply"])
        self.assertEqual(self.a.daily.due(), [])

    def test_repeating_reminder_moves_forward(self):
        self.make()
        self.say("her gün sabah 8'de ilacımı içmemi hatırlat")
        self.now = dt.datetime(2026, 12, 25, 9)
        self.assertEqual(len(self.a.daily.due()), 1)
        r = self.a.daily.close_reminder(1, "tamam")
        self.assertEqual((r["status"], dt.datetime.fromtimestamp(r["due_at"])), ("bekliyor", dt.datetime(2026, 12, 26, 8)))

    def test_missing_or_invalid_time(self):
        self.make()
        self.assertIn("ne zaman", self.say("faturayı ödememi hatırlat")["reply"])
        self.assertIn("Böyle bir tarih yok", self.say("31 Şubat'ta toplantıyı hatırlat")["reply"])
        self.assertEqual(self.a.daily.reminders(), [])

    def test_lists_and_money(self):
        self.make()
        self.say("alışveriş listesine süt, ekmek ve zeytin ekle")
        self.say("alışveriş listesinden sütü çıkar")
        self.assertEqual([i["text"] for i in self.a.daily.items("alisveris")], ["ekmek", "zeytin"])
        self.say("markete 1.450,50 TL harcadım")
        self.say("dün benzine 2 bin lira ödedim")
        reply = self.say("bu ay ne kadar harcadım?")["reply"]
        self.assertIn("3.450,5 TL", reply)
        self.assertIn("Ulaşım: 2.000 TL (%58)", reply)
        self.say("son harcamayı sil")
        self.assertEqual(self.a.daily.month()["expense"], 1450.5)
        self.assertIn("ekmek", self.say("bugün neyim var")["reply"])

    def test_no_invented_live_data(self):
        self.make()
        self.assertIn("Canlı hava durumu kaynağım yok", self.say("bugün hava nasıl")["reply"])
        self.assertIn("doğrulanmış takvim yok", self.say("ramazan bayramına kaç gün kaldı")["reply"])

    def test_ordinary_messages_reach_the_model(self):
        for text in ("Bu şarkı bana eski günleri hatırlatıyor", "Harcamalarımı nasıl azaltırım?", "Yarın toplantım var, nasıl hazırlanayım?", "saat kaç gibi yatmalıyım",
                     "Zaman yönetimi hakkında yazı yaz", "Alışveriş listesi nasıl hazırlanır, anlat"):
            self.assertIsNone(parse(text, NOW), text)

    def test_model_tool_cannot_delete(self):
        self.make(['{"arac": "gunluk", "girdi": {"istek": "son harcamayı sil"}}', "Bunu yapamadım."])
        self.a.daily.add_money("gider", 10, "market")
        self.say("Şu metni özetle: önemli bir yazı")
        self.assertEqual(self.a.daily.month()["expense"], 10)


class ReplyTest(Base):
    def test_reply_is_corrected_and_logged(self):
        self.make(["Herkez geliyormu bilmiyorum."])
        r = self.say("Partiye kim geliyor?")
        self.assertEqual(r["reply"], "Herkes geliyor mu bilmiyorum.")
        self.assertEqual({i["code"] for i in self.a.language_status()["issues"]}, {"yazim", "soru_eki"})

    def test_foreign_reply_rewritten_once(self):
        self.make(["Bu 很好 olur.", "Bu çok iyi olur."])
        self.assertEqual(self.say("Ne dersin buna?")["reply"], "Bu çok iyi olur.")
        self.assertEqual(len(self.core.engine.calls), 2)

    def test_personal_spelling(self):
        self.make(["Alodbe bey geldi."])
        self.assertIn("Öğrendim", self.say('"alodbe bey" değil "ALODBE Bey" yazılır')["reply"])
        self.assertEqual(self.say("Kim geldi acaba?")["reply"], "ALODBE Bey geldi.")

    def test_frequent_mistakes_become_hints(self):
        self.make()
        self.assertEqual(self.a.hints(), "")
        for _ in range(3):
            self.a.log_language([{"code": "soru_eki"}])
        self.assertIn("soru eki mi'yi ayrı yaz", self.a.prompt("selam"))

    def test_knowledge_reaches_prompt(self):
        self.make()
        self.say("Mutfakta gaz kokusu var, ne yapayım?")
        self.assertIn("187", self.core.engine.calls[-1][0]["content"])


class StudyTest(Base):
    def test_knowledge_base(self):
        self.make()
        self.assertTrue(self_check(self.a)["ok"])
        found = retrieval_test(self.a.knowledge)
        self.assertGreaterEqual(found["correct"] / found["total"], .95)
        self.assertFalse({q["question"] for q in self.a.knowledge.practice} & {q["question"] for q in self.a.knowledge.exam})

    def q(self, doc="06"):
        return next(q for q in self.a.knowledge.practice if q["doc"] == doc), next(q for q in self.a.knowledge.exam if q["doc"] == doc)

    def test_wrong_answer_becomes_tested_lesson(self):
        self.make()
        q, control = self.q()
        self.core.engine.replies = ["Evet, karıştır.", q["reference"], control["reference"]]
        r = self.a.study.study(q)
        self.assertEqual((r["first_ok"], r["final_ok"]), (False, True))
        lesson = self.a.study.status()["lessons"][0]
        self.assertEqual((lesson["status"], lesson["evidence"]["kontrol_sorusu"]), ("etkin", control["question"]))
        self.assertEqual(self.a.study.pinned(q["question"], "gunluk")[0]["text"], lesson["chunk"])
        self.a.study.set_lesson(lesson["id"], False)
        self.assertEqual(self.a.study.pinned(q["question"], "gunluk"), [])

    def test_harmful_lesson_rejected(self):
        self.make()
        q, control = self.q()
        self.core.engine.replies = ["Evet.", q["reference"], "Bilmiyorum.", control["reference"]]
        self.a.study.study(q)
        lesson = self.a.study.status()["lessons"][0]
        self.assertEqual(lesson["status"], "reddedildi")
        with self.assertRaises(ValueError):
            self.a.study.set_lesson(lesson["id"], True)

    def test_unsolved_adds_no_lesson(self):
        self.make(["Bilmiyorum.", "Bilmiyorum."])
        self.assertFalse(self.a.study.study(self.q()[0])["final_ok"])
        self.assertEqual(self.a.study.status()["lessons"], [])

    def test_spacing_and_corrections_first(self):
        self.make()
        s, now = self.a.study, time.time()
        first = s.next(now)
        self.core.engine.replies = [first["reference"]]
        s.study(first)
        self.assertNotEqual(s.next(now)["id"], first["id"])
        self.assertGreater(s._due(first["id"]), now + 2 * 86400)
        self.core.memory.execute("INSERT INTO errors(question, wrong_answer, correct_answer, created_at) VALUES (?,?,?,?)",
                                 ("Depom nerede?", "Ankara", "Depom Bursa'da, Nilüfer semtinde", now))
        self.assertEqual(s.next(now)["area"], "duzeltme")

    def test_night_window_limit_and_switch(self):
        self.make()
        s, night = self.a.study, dt.datetime.now().replace(hour=2, minute=0)
        self.core.guardian.resources = lambda: {"cpu_percent": 5}
        self.core.guardian.check_new_task = lambda: None
        self.assertFalse(s.tick(night.replace(hour=14)))
        s.enable(False)
        self.assertFalse(s.tick(night))
        s.enable(True)
        self.assertTrue(s.tick(night))
        s._thread.join(10)
        self.assertEqual(s.status()["recent"][0]["source"], "gece")
        for _ in range(12):
            self.core.memory.execute("INSERT INTO assistant_practice(at,source,area,question_id,question,answer,first_ok,final_ok,language_issues) VALUES (?,'gece','gunluk','x','x','x',1,1,0)", (time.time(),))
        self.assertFalse(s.tick(night))

    def test_user_activity_and_ram_stop_study(self):
        self.make()
        self.core.guardian.resources = lambda: {"cpu_percent": 5}
        night = dt.datetime.now().replace(hour=2, minute=0)
        self.core.memory.execute("UPDATE maintenance SET value=value")
        conv = self.core.memory.new_conversation("x", "emre")
        self.core.memory.add_message(conv, "user", "selam")
        self.core.memory.execute("UPDATE messages SET created_at=?", (night.timestamp() - 60,))
        self.assertFalse(self.a.study.tick(night))

        def busy():
            from alodbe.guardian.guardian import Busy
            raise Busy("RAM dolu")
        self.core.guardian.check_new_task = busy
        self.a.study.start(3)
        self.a.study._thread.join(10)
        self.assertEqual((self.a.study.last_error, self.core.engine.calls), ("RAM dolu", []))

    def test_train_reports_model_status_honestly(self):
        self.make()
        self.assertEqual(train(self.a, False, 0, self.tmp / "r")["model_exam"], {"status": "calistirilmadi"})
        self.core.engine.available = False
        self.assertEqual(train(self.a, True, 1, self.tmp / "r")["model_exam"]["status"], "model_yok")


class SchemaTest(TempRoot):
    def test_v4_rollback_keeps_rows(self):
        path = self.tmp / "a.sqlite3"
        m = Memory(path)
        m.execute("INSERT INTO assistant_items(list, text, created_at) VALUES ('alisveris','süt',1)")
        m.close()
        run = subprocess.run([sys.executable, "-I", str(ROOT / "tools/set_schema.py"), str(path), "4"], capture_output=True, text=True)
        self.assertEqual((run.returncode, run.stdout.strip()), (0, "ok"))
        db = sqlite3.connect(path)
        self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], 4)
        db.close()
        m = Memory(path)
        self.assertEqual((m.migrated_from, m.one("SELECT text FROM assistant_items")["text"]), (4, "süt"))
        m.close()
