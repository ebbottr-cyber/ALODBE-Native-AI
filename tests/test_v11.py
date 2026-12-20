"""V1.1.0 testleri: göç, kalıcı hafıza, yetki, çelişki, hatadan öğrenme, görev paylaşımı, toplantı, ofis durumu."""
import shutil
import sqlite3
import time
import unittest
from pathlib import Path

from alodbe.agent.tools import CURRENT_EMPLOYEE
from alodbe.memory.store import Memory
from alodbe.office.registry import Office

from tests.helpers import TempRoot

FIXTURE = Path(__file__).parent / "fixtures" / "v1_0_001.sqlite"


class MigrationTest(TempRoot):
    """Gerçek V1.0.001 koduyla oluşturulmuş veritabanı V1.1 şemasına veri kaybı olmadan taşınır."""

    def copy(self) -> Path:
        target = self.tmp / "data" / "alodbe.sqlite"
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(FIXTURE, target)
        return target

    def test_v1_database_migrates_without_data_loss(self):
        path = self.copy()
        raw = sqlite3.connect(path)
        before = {t: raw.execute(f"SELECT count(*) FROM {t}").fetchone()[0]
                  for t in ("conversations", "messages", "facts", "preferences", "lessons", "tasks")}
        self.assertEqual(raw.execute("PRAGMA user_version").fetchone()[0], 1)
        raw.close()
        memory = Memory(path)
        self.addCleanup(memory.close)
        self.assertEqual(memory.migrated_from, 1)
        self.assertEqual(memory.integrity(), "ok")
        counts = memory.counts()
        for table, n in before.items():
            self.assertEqual(counts[table], n, table)
        self.assertEqual(counts["jobs"], before["tasks"])  # eski görevler yeni kuyruğa kopyalanır
        personas = {r["persona"] for r in memory.query("SELECT persona FROM conversations")}
        self.assertEqual(personas, {"arin", "sevil"})
        self.assertTrue(memory.search("Berfin"))  # tam metin araması göçten sonra çalışır
        fact = memory.facts()[0]
        self.assertEqual((fact["scope"], fact["memory_type"]), ("shared", "semantic"))
        self.assertEqual(memory.preferences()["ad"], "Berfin")

    def test_migration_is_idempotent_and_persistent(self):
        path = self.copy()
        Memory(path).close()
        memory = Memory(path)
        self.addCleanup(memory.close)
        self.assertIsNone(memory.migrated_from)
        self.assertEqual(memory.one("SELECT count(*) AS n FROM jobs")["n"], 2)

    def test_newer_schema_is_refused(self):
        path = self.copy()
        raw = sqlite3.connect(path)
        raw.execute("PRAGMA user_version=9")
        raw.close()
        with self.assertRaises(RuntimeError):
            Memory(path)


class MemoryV11Test(TempRoot):
    def setUp(self):
        super().setUp()
        self.memory = Memory(self.tmp / "m.sqlite")
        self.addCleanup(self.memory.close)

    def test_persists_across_restart(self):
        fid = self.memory.add_fact("Toplantılar salı günü yapılır", "kullanıcı", memory_type="procedural")
        self.memory.set_state("berna", "learning", "akademi", "okuma")
        self.memory.close()
        self.memory = Memory(self.tmp / "m.sqlite")
        self.assertEqual(self.memory.fact(fid)["memory_type"], "procedural")
        self.assertEqual(self.memory.states()["berna"]["state"], "learning")

    def test_scopes_enforce_visibility(self):
        self.memory.add_fact("Kripto vergi oranı notu", "arin", scope="employee", owner="arin")
        self.memory.add_fact("Ofis kripto politikası", "kullanıcı")
        self.memory.add_fact("Kripto özel yönetici notu", "emre", scope="private")
        seen = lambda who: {f["content"] for f in self.memory.search("kripto", 10, employee=who)}
        self.assertEqual(seen("orhan"), {"Ofis kripto politikası"})
        self.assertEqual(seen("arin"), {"Ofis kripto politikası", "Kripto vergi oranı notu"})
        self.assertEqual(len(seen("berfin")), 3)
        self.assertEqual(len(seen(None)), 3)
        with self.assertRaises(ValueError):
            self.memory.add_fact("x", "y", scope="employee")
        with self.assertRaises(ValueError):
            self.memory.add_fact("x", "y", memory_type="uydurma")

    def test_contradiction_detection_and_resolution(self):
        a = self.memory.add_fact("Sunucu RAM kapasitesi 24 GB", "kullanıcı")
        b = self.memory.add_fact("Sunucu RAM kapasitesi 32 GB", "web")
        conflicts = self.memory.conflicts()
        self.assertEqual(len(conflicts), 1)
        self.assertEqual({conflicts[0]["fact_a"], conflicts[0]["fact_b"]}, {a, b})
        self.memory.resolve_conflict(conflicts[0]["id"], keep=a)
        self.assertEqual(self.memory.conflicts(), [])
        self.assertFalse(self.memory.fact(b)["active"])
        self.assertIsNone(self.memory.conflict_reason("Hava güzel", "Kod derlendi"))
        self.assertTrue(self.memory.conflict_reason("Panel internete açık", "Panel internete açık değil"))

    def test_update_keeps_history(self):
        fid = self.memory.add_fact("Rapor saati 09:00", "kullanıcı")
        new = self.memory.update_fact(fid, "Rapor saati 10:00", "kullanıcı düzeltmesi")
        self.assertNotEqual(new, fid)
        self.assertEqual([f["id"] for f in self.memory.fact_history(new)], [new, fid])
        self.assertEqual([f["id"] for f in self.memory.facts()], [new])

    def test_short_term_memory_expires(self):
        self.memory.add_fact("Geçici not", "sohbet", memory_type="short", expires_at=time.time() - 1)
        self.assertEqual(self.memory.facts(), [])
        self.assertEqual(self.memory.expire_short_term(), 1)


class ToolScopeTest(TempRoot):
    def test_specialist_writes_own_memory_manager_writes_shared(self):
        core = self.fake_core()
        token = CURRENT_EMPLOYEE.set("arin")
        try:
            core.agent.run_tool("hatirla", {"bilgi": "Arin kur takibini sabah yapar"}, origin="test")
        finally:
            CURRENT_EMPLOYEE.reset(token)
        token = CURRENT_EMPLOYEE.set("emre")
        try:
            core.agent.run_tool("hatirla", {"bilgi": "Ofis haftalık toplantısı pazartesi"}, origin="test")
        finally:
            CURRENT_EMPLOYEE.reset(token)
        rows = {f["content"]: (f["scope"], f["owner"]) for f in core.memory.facts()}
        self.assertEqual(rows["Arin kur takibini sabah yapar"], ("employee", "arin"))
        self.assertEqual(rows["Ofis haftalık toplantısı pazartesi"][0], "shared")


class LearningFromErrorsTest(TempRoot):
    def test_correction_is_learned_and_repeat_is_tracked(self):
        core = self.fake_core(["Türkiye'nin başkenti İstanbul.", "Türkiye'nin başkenti Ankara.",
                               "Türkiye'nin başkenti İstanbul."])
        first = core.agent.chat("Türkiye'nin başkenti neresi?", persona="berna")
        core.academy.record_correction(first["message_id"], "Ankara")
        error = core.academy.errors()[0]
        self.assertEqual(error["employee"], "berna")
        self.assertEqual(core.memory.message(first["message_id"])["feedback"], -1)
        # Sonraki benzer soruda doğru cevap ve ders sistem talimatına girer; tekrar önlenirse sayaç artar.
        second = core.agent.chat("Türkiye'nin başkenti neresidir?", persona="berna")
        self.assertIn("Ankara", core.engine.calls[-1][0]["content"])
        self.assertEqual(second["errors_checked"], [{"error_id": error["id"], "repeated": False}])
        third = core.agent.chat("Türkiye'nin başkenti neresi?", persona="berna")
        self.assertEqual(third["errors_checked"][0]["repeated"], True)
        error = core.academy.errors()[0]
        self.assertEqual((error["prevented_count"], error["repeat_count"]), (1, 1))
        perf = {p["employee"]: p for p in core.academy.performance(core.office)}
        self.assertEqual(perf["berna"]["corrections"], 1)
        self.assertEqual(perf["berna"]["prevented_errors"], 1)

    def test_self_improvement_creates_only_draft(self):
        core = self.fake_core(["Yanlış.", "1. Resmî kaynağı kontrol et\n2. Ankara cevabını doğrula"])
        msg = core.agent.chat("Türkiye'nin başkenti neresi?")
        core.academy.record_correction(msg["message_id"], "Ankara başkenttir")
        proposals = core.academy.propose_improvements()
        self.assertEqual(len(proposals), 1)
        self.assertEqual(proposals[0]["status"], "draft")
        self.assertEqual(proposals[0]["origin"], "self")
        self.assertEqual(core.academy.propose_improvements(), [])  # aynı hata için ikinci öneri yok


class TaskSharingTest(TempRoot):
    def test_specialists_share_a_task(self):
        core = self.fake_core(["1. [berna] Piyasa verisini araştır\n2. [arin] Bütçe etkisini hesapla\n3. [emre] karar",
                               "Araştırma bulgusu", "Bütçe sonucu", "Strateji notu", "Rapor: her şey tamam"])
        job = core.tasks.submit("Yeni ürün için kısa fizibilite hazırla", priority=2)
        self.assertEqual(core.tasks.run_next(), job["id"])
        job = core.tasks.job(job["id"])
        self.assertEqual(job["status"], "done")
        assignees = [s["assignee"] for s in job["subtasks"]]
        self.assertEqual(assignees[:2], ["berna", "arin"])
        self.assertNotIn("emre", assignees)  # yöneticiye atanan iş uygun uzmana yönlendirilir
        self.assertIn("BERFİN raporu", job["result"])
        # İkinci uzman, ilk uzmanın sonucunu bağlam olarak alır.
        arin_call = core.engine.calls[2]
        self.assertIn("Araştırma bulgusu", arin_call[-1]["content"])
        states = {s["employee"]: s for s in core.states.snapshot()}
        self.assertEqual(states["berna"]["state"], "celebrating")

    def test_priority_pause_cancel_retry(self):
        core = self.fake_core()
        low = core.tasks.submit("düşük öncelik", priority=5)
        high = core.tasks.submit("yüksek öncelik", priority=1)
        self.assertEqual(core.tasks.next_job()["id"], high["id"])
        core.tasks.pause(high["id"])
        self.assertEqual(core.tasks.next_job()["id"], low["id"])
        core.tasks.resume(high["id"])
        core.tasks.cancel(low["id"])
        self.assertEqual(core.tasks.job(low["id"])["status"], "cancelled")
        self.assertEqual(core.tasks.retry(low["id"])["status"], "queued")
        with self.assertRaises(ValueError):
            core.tasks.resume(low["id"])
        with self.assertRaises(ValueError):
            core.tasks.submit("x", repeat_seconds=60)

    def test_transient_error_retries_safely(self):
        from alodbe.intelligence.engine import EngineError
        core = self.fake_core(["1. [orhan] Kodu incele", "İnceleme bitti", "Rapor"])
        core.engine.fail_next = EngineError("zaman aşımı")
        job = core.tasks.submit("Kodu incele")
        core.tasks.run_next()
        row = core.tasks.job(job["id"])
        self.assertEqual(row["status"], "queued")
        self.assertIn("yeniden denenecek", row["error"])
        core.memory.execute("UPDATE jobs SET scheduled_at=NULL WHERE id=?", (job["id"],))
        core.tasks.run_next()
        self.assertEqual(core.tasks.job(job["id"])["status"], "done")

    def test_approval_resumes_task(self):
        core = self.fake_core(["1. [efe] Eski dosyayı sil", '{"arac": "dosya_sil", "girdi": {"dosya": "eski.txt"}}',
                               "Rapor"])
        core.workspace.write({"dosya": "eski.txt", "icerik": "x"})
        job = core.tasks.submit("eski.txt dosyasını temizle")
        core.tasks.run_next()
        approval = core.guardian.approvals()[0]
        self.assertEqual(core.tasks.job(job["id"])["status"], "waiting_approval")
        core.guardian.decide_approval(approval["id"], True)
        result = core.agent.execute_approval(approval["id"])
        core.tasks.approval_finished(approval["id"], result["status"] == "done", result["output"])
        self.assertFalse((core.workspace.root / "eski.txt").exists())
        core.tasks.run_next()
        self.assertEqual(core.tasks.job(job["id"])["status"], "done")

    def test_ram_guard_blocks_new_heavy_task(self):
        from alodbe.guardian.guardian import Busy
        core = self.fake_core()
        core.tasks.submit("ağır iş")

        def busy():
            raise Busy("Sistem RAM kullanımı %85 eşiğinde")
        core.guardian.check_new_task = busy
        self.assertIsNone(core.tasks.run_next())
        self.assertIn("%85", core.tasks.status()["blocked_reason"])

    def test_without_model_task_fails_honestly(self):
        core = self.fake_core(available=False)
        job = core.tasks.submit("bir şey yap")
        core.tasks.run_next()
        self.assertEqual(core.tasks.job(job["id"])["status"], "failed")

    def test_self_created_tasks_need_autonomous_mode(self):
        core = self.fake_core()
        core.tasks.submit("kendi işi", created_by="self")
        self.assertIsNone(core.tasks.next_job())


class MeetingAndOfficeTest(TempRoot):
    def test_meeting_flow(self):
        core = self.fake_core(["Berna görüşü", "Arin görüşü", "Karar: devam"])
        meeting = core.meetings.create("Bütçe planı", ["berna", "arin"], organizer="berfin")
        with self.assertRaises(PermissionError):
            core.meetings.create("x", ["berna"], organizer="orhan")
        held = core.meetings.hold(meeting["id"])
        self.assertEqual(held["status"], "done")
        self.assertEqual([m["employee"] for m in held["messages"]], ["berna", "arin", "emre"])
        self.assertIn("Karar", held["summary"])

    def test_office_state_snapshot(self):
        core = self.fake_core()
        with core.states.activity("orhan", "working", "derleme"):
            snap = {s["employee"]: s for s in core.states.snapshot()}
            self.assertEqual(snap["orhan"]["state"], "working")
            self.assertEqual(snap["orhan"]["room"], Office().get("orhan").room)
        core.states.set("efe", "meeting", "toplantı")
        snap = {s["employee"]: s for s in core.states.snapshot()}
        self.assertEqual(snap["efe"]["room"], "toplanti")
        self.assertEqual(len(snap), 10)
        with self.assertRaises(ValueError):
            core.states.set("efe", "dans")

    def test_routing_and_aliases(self):
        office = Office()
        self.assertEqual(office.resolve("finance"), "arin")
        self.assertEqual(office.resolve("ORHAN Y"), "orhany")
        self.assertEqual(office.route("güvenlik açığı taraması"), "ethem")
        self.assertEqual(office.route("instagram gönderisi"), "sinem")
        self.assertEqual(office.resolve("ALODBE-EMRE"), "emre")
        self.assertEqual(office.resolve("BERFİN"), "berfin")
        self.assertEqual(office.route("merhaba"), "sevil")
        self.assertIn("BERFİN", office.prompt("berfin"))


class DocumentLearningTest(TempRoot):
    def test_document_ingest_and_programs(self):
        core = self.fake_core()
        text = ("Birinci paragraf bilgisi. " * 40) + "\n\n" + ("İkinci paragraf bilgisi. " * 40)
        result = core.academy.ingest_document("notlar.txt", text, "deneme", "berna")
        self.assertEqual(result["chunks"], 2)
        items = core.academy.research_items()
        self.assertTrue(all(i["status"] == "collected" for i in items))  # doğrulanmadan kalıcı hafızaya geçmez
        program = core.academy.create_program("berna", "Makine öğrenmesi", "Temel kavramlar")
        self.assertEqual(core.academy.set_program_status(program["id"], "done")["status"], "done")
        with self.assertRaises(ValueError):
            core.academy.ingest_document("büyük.txt", "x" * 400_000)


class UpdatePathTest(TempRoot):
    """update.ps1'in Python adımları: V1.0.001 verisi + yapılandırması ile db_check -> upgrade-config -> migrate -> karşılaştırma."""

    def run_cli(self, *args):
        import subprocess
        import sys
        return subprocess.run([sys.executable, *args], cwd=Path(__file__).resolve().parents[1], capture_output=True,
                              text=True, encoding="utf-8", timeout=120)

    def test_update_steps_preserve_data(self):
        import json
        shutil.copy(Path(__file__).parent / "fixtures" / "v1_0_001_alodbe.toml", self.tmp / "config" / "alodbe.toml")
        (self.tmp / "data").mkdir()
        db = self.tmp / "data" / "alodbe.sqlite3"
        shutil.copy(FIXTURE, db)
        before = self.run_cli("-I", "tools/db_check.py", str(db))
        self.assertEqual(before.returncode, 0, before.stderr)
        (self.tmp / "before.json").write_text(before.stdout, encoding="utf-8")
        self.assertEqual(json.loads(before.stdout)["schema"], 1)
        cfg = self.run_cli("-m", "alodbe", "--root", str(self.tmp), "upgrade-config")
        self.assertEqual(cfg.returncode, 0, cfg.stderr)
        self.assertEqual(json.loads(cfg.stdout)["changes"], ["guardian.ram_budget_gb 12 -> 10"])
        mig = self.run_cli("-m", "alodbe", "--root", str(self.tmp), "migrate")
        self.assertEqual(mig.returncode, 0, mig.stdout + mig.stderr)
        report = json.loads(mig.stdout)
        self.assertEqual((report["schema"], report["migrated_from"], report["integrity"]), (3, 1, "ok"))
        after = self.run_cli("-I", "tools/db_check.py", str(db), "--compare", str(self.tmp / "before.json"))
        self.assertEqual(after.returncode, 0, after.stdout)
        self.assertEqual(json.loads(after.stdout)["problems"], [])
        # Veri kaybı simülasyonu: denetim bunu yakalamalı.
        raw = sqlite3.connect(db)
        raw.execute("DELETE FROM messages WHERE id=1")
        raw.commit()
        raw.close()
        lost = self.run_cli("-I", "tools/db_check.py", str(db), "--compare", str(self.tmp / "before.json"))
        self.assertEqual(lost.returncode, 1)
        # Windows'ta yönlendirilmiş çıktı ANSI kod sayfasıdır: Türkçe karakter çökmeye yol açmamalı (V1.1.0 Windows hatası).
        self.assertTrue(lost.stdout.isascii(), lost.stdout)
        self.assertIn("messages", json.loads(lost.stdout)["problems"][0])
        self.assertIn("kayıt azaldı", json.loads(lost.stdout)["problems"][0])
        self.assertTrue(after.stdout.isascii() and cfg.stdout.isascii() and mig.stdout.isascii())


class NetworkSafetyTest(unittest.TestCase):
    def test_local_services_and_port_3000_blocked(self):
        from alodbe.agent.tools import ToolError, check_public_url
        for url in ("http://127.0.0.1:3000/api", "http://localhost:8765/", "http://10.0.0.5/", "http://192.168.1.10/",
                    "http://[::1]/", "http://169.254.169.254/latest", "https://example.com:3000/", "file:///etc/passwd",
                    "http://0.0.0.0/"):
            with self.assertRaises(ToolError, msg=url):
                check_public_url(url)


if __name__ == "__main__":
    unittest.main()
