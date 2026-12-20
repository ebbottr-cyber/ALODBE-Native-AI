import shutil
import sqlite3
import tempfile
import unittest
from pathlib import Path

from alodbe.memory.store import Memory


class MemoryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.path = self.tmp / "m.sqlite3"
        self.memory = Memory(self.path)

    def tearDown(self):
        self.memory.close()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_persists_across_restart(self):
        conv = self.memory.new_conversation("deneme")
        self.memory.add_message(conv, "user", "Merhaba")
        fact = self.memory.add_fact("Ankara Türkiye'nin başkentidir", "ders kitabı", verified=True)
        self.memory.set_preference("ad", "Berfin", "test")
        self.memory.close()
        self.memory = Memory(self.path)
        self.assertEqual(self.memory.history(conv)[0]["content"], "Merhaba")
        self.assertEqual(self.memory.facts()[0]["id"], fact)
        self.assertEqual(self.memory.preferences()["ad"], "Berfin")
        self.assertEqual(self.memory.integrity(), "ok")

    def test_fact_requires_source_and_dedupes(self):
        with self.assertRaises(ValueError):
            self.memory.add_fact("kaynaksız bilgi", "")
        first = self.memory.add_fact("Su 100 derecede kaynar", "fizik")
        second = self.memory.add_fact("Su 100 derecede kaynar", "fizik")
        self.assertEqual(first, second)

    def test_search_turkish(self):
        self.memory.add_fact("İstanbul Boğazı iki kıtayı ayırır", "coğrafya")
        self.memory.add_fact("Kahve Etiyopya kökenlidir", "tarih")
        rows = self.memory.search("Boğazı hangi kıtaları ayırır?")
        self.assertTrue(rows)
        self.assertIn("Boğazı", rows[0]["content"])
        self.assertEqual(self.memory.search("?!"), [])

    def test_deactivate_hides_fact(self):
        fact = self.memory.add_fact("Geçici bilgi", "test")
        self.assertTrue(self.memory.deactivate_fact(fact))
        self.assertFalse(self.memory.deactivate_fact(fact))
        self.assertEqual(self.memory.search("Geçici"), [])

    def test_foreign_database_rejected(self):
        other = self.tmp / "baska.sqlite3"
        con = sqlite3.connect(other)
        con.execute("CREATE TABLE x(a)")
        con.commit()
        con.close()
        with self.assertRaises(RuntimeError):
            Memory(other)

    def test_backup_copy_is_valid(self):
        self.memory.add_fact("Yedeklenecek bilgi", "test")
        target = self.tmp / "yedek.sqlite3"
        self.memory.backup_to(target)
        copy = Memory(target)
        try:
            self.assertEqual(len(copy.facts()), 1)
        finally:
            copy.close()


if __name__ == "__main__":
    unittest.main()
