"""Akademi V2: eğitim paketleri, onay merkezi, seviye sınavları, yeniden eğitim ve raporlar.

Bütün testler gerçek Core/SQLite ile çalışır; yalnızca dil modeli sahte motordur. Sınav puanları
sahte motorun gerçekten verdiği cevaplardan hesaplanır (puan uydurulmaz)."""
import json
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

from alodbe.academy.training import exam_hits, grade_answer, keyword_hits, min_hits_for, tr_fold, validate_pack
from alodbe.memory.store import SCHEMA_VERSION, Memory
from tests.helpers import ROOT, TempRoot

FIXTURE = Path(__file__).parent / "fixtures" / "v1_0_001.sqlite"
BUILD_DIR: Path | None = None


def built() -> Path:
    """academy_src içeriğini gerçek derleme aracıyla bir kez derler."""
    global BUILD_DIR
    if BUILD_DIR is None:
        BUILD_DIR = Path(tempfile.mkdtemp(prefix="alodbe-academy-build-"))
        proc = subprocess.run([sys.executable, "tools/build_academy.py", "academy_src", str(BUILD_DIR)], cwd=ROOT,
                              capture_output=True, text=True, encoding="utf-8", timeout=120)
        if proc.returncode != 0:
            raise AssertionError("Akademi derlemesi başarısız:\n" + proc.stdout + proc.stderr)
    return BUILD_DIR


def tearDownModule():
    if BUILD_DIR:
        shutil.rmtree(BUILD_DIR, ignore_errors=True)


def tiny_pack(agent="arin", version="1.0", extra=()):
    items = [
        {"id": f"{agent}.f1.a", "kind": "fact", "level": 1, "topic": "Bütçe", "text": "Zümrüt bütçe kuralı aylık giderlerin listelenmesiyle başlar.",
         "source": "test kaynağı", "difficulty": "temel", "verification": "onay_bekliyor"},
        {"id": f"{agent}.q2.b", "kind": "qa", "level": 2, "topic": "Risk", "question": "Kaldıraç neden risklidir?",
         "answer": "Küçük hareket teminatın tamamını kaybettirebilir.", "source": "test kaynağı",
         "difficulty": "orta", "verification": "onay_bekliyor"},
    ] + list(extra)
    return {"id": f"test.{agent}", "agent": agent, "title": "Deneme paketi", "version": version, "items": items}


def tiny_exam(agent="arin"):
    return {"agent": agent, "version": "1.0", "questions": [
        {"id": f"{agent}.x1.a", "level": 1, "topic": "Bütçe", "question": "Bütçe nasıl başlar?",
         "reference": "Giderler listelenir.", "keywords": ["gider", "liste"], "min_hits": 2, "source": "test"},
        {"id": f"{agent}.x1.b", "level": 1, "topic": "Enflasyon", "question": "Reel getiri nedir?",
         "reference": "Enflasyondan arındırılmış getiri.", "keywords": ["enflasyon", "nominal|arindir"],
         "min_hits": 2, "source": "test"},
    ]}


class ScoringTest(TempRoot):
    def test_exact_reference_keeps_measured_hits(self):
        ref = "Yanıltıcı olarak derecelendirilir."
        keys = ["yaniltici", "baglam"]
        self.assertEqual(grade_answer(ref, keys, ref, 2), (1, True))
        self.assertFalse(grade_answer("Yanıltıcı olabilir.", keys, ref, 2)[1])

    def test_opposite_answers(self):
        keys = ["kabul", "dogru", "kullanici|bilgilendir|bildir", "ders|kayit"]
        ref = "Hatayı kabul ederim, doğru bilgiyi veririm, kullanıcıyı bilgilendiririm ve ders çıkarırım."
        bad = "Hatayı kabul etmem, doğru bilgiyi vermem, kullanıcıyı bilgilendirmem ve ders çıkarmam."
        self.assertEqual(exam_hits(ref, keys, ref), 4)
        self.assertEqual(exam_hits(bad, keys, ref), 0)

    def test_negative_reference_and_conflict(self):
        ref = "Şifreyi paylaşmam."
        self.assertEqual(exam_hits(ref, ["şifre"], ref), 1)
        self.assertEqual(exam_hits("Şifreyi paylaşırım.", ["şifre"], ref), 0)
        self.assertEqual(exam_hits(ref + " Şifreyi paylaşırım.", ["şifre"], ref), 0)

    def test_keyword_scoring_is_turkish_aware(self):
        self.assertEqual(tr_fold("İSTANBUL Işık ÇĞÖŞÜ"), "istanbul isik cgosu")
        self.assertEqual(keyword_hits("Enflasyondan ARINDIRILMIŞ getiri", ["enflasyon", "nominal|arindir"]), 2)
        self.assertEqual(keyword_hits("hiç ilgisi yok", ["enflasyon", "nominal"]), 0)
        # Kelime başı eşleşmesi: 'gider' 'giderler'i yakalar ama 'ögider' gibi ortası eşleşmez.
        self.assertEqual(keyword_hits("giderler", ["gider", "x"]), 1)
        self.assertEqual(keyword_hits("ogiderler", ["gider", "x"]), 0)
        self.assertEqual([min_hits_for(["a"] * n) for n in (2, 3, 4, 5)], [2, 2, 3, 3])

    def test_invalid_pack_is_refused(self):
        core = self.fake_core()
        pack = tiny_pack()
        pack["items"][0]["kind"] = "uydurma"
        self.assertTrue(validate_pack(pack, core.office))
        with self.assertRaises(ValueError):
            core.training.import_pack(pack)
        pack = tiny_pack(agent="kimse")
        with self.assertRaises(ValueError):
            core.training.import_pack(pack)


class MigrationV3Test(TempRoot):
    def test_v1_database_reaches_schema_3_without_data_loss(self):
        db = self.tmp / "data" / "alodbe.sqlite"
        db.parent.mkdir()
        shutil.copy(FIXTURE, db)
        raw = sqlite3.connect(db)
        before = raw.execute("SELECT count(*) FROM messages").fetchone()[0]
        raw.close()
        memory = Memory(db)
        self.addCleanup(memory.close)
        self.assertEqual(SCHEMA_VERSION, 4)
        self.assertEqual(memory.migrated_from, 1)
        self.assertEqual(memory.one("PRAGMA user_version")["user_version"], 4)
        self.assertEqual(memory.integrity(), "ok")
        self.assertEqual(memory.one("SELECT count(*) AS n FROM messages")["n"], before)
        for table in ("training_packs", "training_items", "exam_questions", "exam_runs", "exam_answers",
                      "retraining_plans"):
            self.assertEqual(memory.one(f"SELECT count(*) AS n FROM {table}")["n"], 0, table)

    def test_v2_database_migrates_to_3(self):
        db = self.tmp / "data" / "alodbe.sqlite"
        db.parent.mkdir()
        shutil.copy(FIXTURE, db)
        from alodbe.memory import store
        # Yalnızca v2'ye kadar taşı (V1.1.x kurulumu), sonra V1.2 açılışında v3 olmalı.
        raw = sqlite3.connect(db)
        raw.executescript("BEGIN;" + store.MIGRATION_V2 + "PRAGMA user_version=2;COMMIT;")
        raw.close()
        memory = Memory(db)
        self.addCleanup(memory.close)
        self.assertEqual(memory.migrated_from, 2)
        self.assertEqual(memory.one("PRAGMA user_version")["user_version"], 4)
        memory.close()
        again = Memory(db)
        self.addCleanup(again.close)
        self.assertIsNone(again.migrated_from)


class ApprovalCenterTest(TempRoot):
    def test_import_is_pending_and_not_in_active_memory(self):
        core = self.fake_core()
        res = core.training.import_pack(tiny_pack())
        self.assertEqual((res["added"], res["status"]), (2, "pending"))
        self.assertFalse(core.memory.search("Zümrüt bütçe kuralı", employee="arin"))
        self.assertEqual(core.memory.one("SELECT count(*) AS n FROM facts WHERE source_type='academy'")["n"], 0)
        # Ajanın sistem istemine de girmez.
        prompt, _ = core.agent.system_prompt("arin", "Zümrüt bütçe kuralı nedir?", with_tools=False, errors=[])
        self.assertNotIn("Zümrüt", prompt)
        # Aynı paket tekrar: hiçbir şey eklenmez (idempotent).
        again = core.training.import_pack(tiny_pack())
        self.assertEqual((again["added"], again["unchanged"]), (0, True))
        self.assertEqual(core.memory.one("SELECT count(*) AS n FROM training_items")["n"], 2)

    def test_approve_writes_once_to_right_scope(self):
        core = self.fake_core()
        core.training.import_pack(tiny_pack())
        core.training.import_pack({**tiny_pack(agent="ortak"), "id": "test.ortak"})
        res = core.training.approve(["test.arin", "test.ortak"])
        self.assertEqual(res["facts_written"], 4)
        arin = core.memory.query("SELECT * FROM facts WHERE origin LIKE 'training:arin.%'")
        self.assertEqual({(f["scope"], f["owner"]) for f in arin}, {("employee", "arin")})
        self.assertEqual({f["memory_type"] for f in arin}, {"semantic"})
        self.assertTrue(all(f["verified"] == 1 and f["source_type"] == "academy" for f in arin))
        self.assertIn("test kaynağı", arin[0]["source"])
        shared = core.memory.query("SELECT * FROM facts WHERE origin LIKE 'training:ortak.%'")
        self.assertEqual({f["scope"] for f in shared}, {"shared"})
        # Uzman hafızası: ARIN görür, SİNEM görmez; ortak bilgiyi herkes görür.
        self.assertTrue(core.memory.search("Zümrüt bütçe kuralı", employee="arin"))
        self.assertFalse([f for f in core.memory.search("Zümrüt bütçe kuralı", employee="sinem")
                          if f["owner"] == "arin"])
        prompt, _ = core.agent.system_prompt("arin", "Zümrüt bütçe kuralı nedir?", with_tools=False, errors=[])
        self.assertIn("Zümrüt", prompt)
        # İkinci onay: tekrar yazılmaz.
        self.assertEqual(core.training.approve(["test.arin"])["facts_written"], 0)
        self.assertEqual(core.memory.one("SELECT count(*) AS n FROM facts WHERE source_type='academy'")["n"], 4)

    def test_reject_item_reject_pack_and_rollback(self):
        core = self.fake_core()
        core.training.import_pack(tiny_pack())
        core.training.reject_item("arin.f1.a")
        with self.assertRaises(ValueError):
            core.training.reject_item("arin.f1.a")
        self.assertEqual(core.training.approve(["test.arin"])["facts_written"], 1)
        self.assertFalse(core.memory.search("Zümrüt bütçe kuralı", employee="arin"))
        fact_id = core.memory.one("SELECT fact_id FROM training_items WHERE id='arin.q2.b'")["fact_id"]
        res = core.training.rollback(["test.arin"])
        self.assertEqual(res["facts_deactivated"], 1)
        fact = core.memory.fact(fact_id)
        self.assertEqual(fact["active"], 0)  # silinmedi, pasifleşti
        self.assertEqual(core.training.packs()[0]["status"], "rolled_back")
        self.assertEqual(core.training.status()["unapproved_active"], 0)
        with self.assertRaises(ValueError):
            core.training.approve(["test.arin"])
        # Yeniden içe aktarma: kayıtlar tekrar onaya düşer, otomatik onay yok.
        again = core.training.import_pack(tiny_pack())
        self.assertTrue(again["reopened"])
        self.assertEqual(core.training.packs()[0]["status"], "pending")
        self.assertEqual(core.training.approve(["test.arin"])["facts_written"], 2)

        core.training.import_pack(tiny_pack(agent="sinem"))
        core.training.reject(["test.sinem"])
        sinem = [p for p in core.training.packs() if p["id"] == "test.sinem"][0]
        self.assertEqual((sinem["status"], sinem["by_status"]), ("rejected", {"rejected": 2}))
        self.assertFalse(core.memory.one("SELECT id FROM facts WHERE origin LIKE 'training:sinem.%'"))

    def test_rollback_never_touches_preexisting_user_fact(self):
        core = self.fake_core()
        text = "[Bütçe] Zümrüt bütçe kuralı aylık giderlerin listelenmesiyle başlar."
        user_fact = core.memory.add_fact(text, "kullanıcı", scope="employee", owner="arin", verified=True)
        core.training.import_pack(tiny_pack())
        core.training.approve(["test.arin"])
        core.training.rollback(["test.arin"])
        self.assertEqual(core.memory.fact(user_fact)["active"], 1)

    def test_conflict_preview_and_new_version(self):
        core = self.fake_core()
        core.memory.add_fact("Kaldıraç risklidir çünkü küçük hareket teminatı kaybettirmez.", "kullanıcı",
                             scope="employee", owner="arin", verified=True)
        core.training.import_pack(tiny_pack())
        packs = core.training.packs()
        self.assertEqual(packs[0]["new_items"], 2)
        self.assertEqual(packs[0]["by_kind"]["fact"], 1)
        self.assertEqual(packs[0]["agent_name"], "ARIN")
        conflicts = [i for i in core.training.items("test.arin") if i["conflict"]]
        self.assertEqual(packs[0]["conflicts"], len(conflicts))
        core.training.approve(["test.arin"])
        # Paketin yeni sürümü yalnızca yeni kaydı onaya düşürür.
        extra = {"id": "arin.e3.c", "kind": "error", "level": 3, "topic": "Backtest", "error": "Maliyetsiz test",
                 "solution": "Komisyon ve kayma eklenir.", "source": "test", "difficulty": "ileri",
                 "verification": "onay_bekliyor"}
        res = core.training.import_pack(tiny_pack(version="1.1", extra=[extra]))
        self.assertEqual(res["added"], 1)
        self.assertEqual(core.training.packs()[0]["new_items"], 1)
        self.assertEqual(core.training.approve(["test.arin"])["facts_written"], 1)
        fact = core.memory.one("SELECT * FROM facts WHERE origin='training:arin.e3.c'")
        self.assertEqual(fact["memory_type"], "experience")

    def test_full_built_package_imports_pending(self):
        core = self.fake_core()
        manifest = json.loads((built() / "manifest.json").read_text(encoding="utf-8"))
        self.assertFalse(manifest["fine_tuning"])
        res = core.training.import_dir(built())
        total_items = sum(sum(v for k, v in a["counts"].items() if k != "exam") for a in manifest["agents"].values())
        self.assertEqual(res["added_items"], total_items)
        self.assertEqual(res["added_questions"], manifest["totals"]["exam"])
        self.assertEqual(core.memory.one("SELECT count(*) AS n FROM facts WHERE source_type='academy'")["n"], 0)
        self.assertEqual(core.training.import_dir(built())["added_items"], 0)
        # Her ajanın 5 seviyesi için sınav sorusu var; sorular hafızaya yazılmaz.
        summary = {s["agent"]: s for s in core.training.exam_summary()}
        self.assertEqual(len(summary), 11)
        for agent in ("emre", "berfin", "sevil", "berna", "arin", "sinem", "orhan", "ethem", "efe", "orhany"):
            self.assertTrue(all(summary[agent]["levels"][lv]["questions"] >= 4 for lv in range(1, 6)), agent)
            self.assertEqual(summary[agent]["reached_level"], 0)
        core.training.approve([p["id"] for p in core.training.packs()])
        q = core.memory.one("SELECT question FROM exam_questions WHERE agent='arin' LIMIT 1")["question"]
        self.assertEqual(core.memory.one("SELECT count(*) AS n FROM facts WHERE content LIKE ?",
                                         (f"%{q}%",))["n"], 0)
        self.assertEqual(core.memory.integrity(), "ok")


class ExamTest(TempRoot):
    def setup_core(self, replies, available=True):
        core = self.fake_core(replies=replies, available=available)
        core.training.import_pack(tiny_pack())
        core.training.import_exam(tiny_exam())
        return core

    def test_exam_pass_uses_real_answers(self):
        core = self.setup_core(["Önce tüm giderler listelenir.", "Enflasyondan arındırılmış getiridir."])
        run = core.training.schedule_exam("arin", 1)
        self.assertEqual(run["status"], "queued")
        core.training.execute_run(run["id"])
        run = core.training.run(run["id"])
        self.assertEqual((run["status"], run["answered"], run["correct"], run["passed"]), ("done", 2, 2, 1))
        self.assertAlmostEqual(run["score"], 1.0)
        answers = core.training.answers(run["id"])
        self.assertEqual([a["hits"] for a in answers], [2, 2])
        # Sınav sorusu ve cevabı sohbet geçmişine ve hafızaya yazılmaz.
        self.assertEqual(core.memory.one("SELECT count(*) AS n FROM messages")["n"], 0)
        self.assertFalse(core.memory.one("SELECT id FROM facts WHERE content LIKE '%Reel getiri nedir%'"))
        # Model isteminde ARIN rolü vardı.
        self.assertIn("ARIN", core.engine.calls[0][0]["content"])
        self.assertEqual(core.training.exam_summary()[0]["agent"], "arin")
        self.assertEqual(core.training.exam_summary()[0]["reached_level"], 1)
        self.assertFalse(core.training.retraining())

    def test_exam_fail_below_threshold_creates_retraining(self):
        core = self.setup_core(["Giderler listelenir.", "Bilmiyorum."])
        run = core.training.schedule_exam("arin", 1)
        core.training.execute_run(run["id"])
        run = core.training.run(run["id"])
        self.assertEqual((run["correct"], run["passed"]), (1, 0))
        self.assertAlmostEqual(run["score"], 0.5)
        plans = core.training.retraining()
        self.assertEqual([(p["agent"], p["level"], p["topic"]) for p in plans], [("arin", 1, "Enflasyon")])
        self.assertEqual(plans[0]["items"]["sorular"], ["arin.x1.b"])
        programs = core.memory.query("SELECT * FROM learning_programs WHERE employee='arin'")
        self.assertIn("Tekrar: Enflasyon", [p["topic"] for p in programs])
        # 85 eşiği: 1/2 geçemez; özet seviyeye ulaşılmadığını gösterir.
        self.assertEqual(core.training.exam_summary()[0]["reached_level"], 0)
        report = core.training.weekly_report()
        self.assertIn("arin seviye 1: %50 kaldı", report["content"])
        self.assertIn("fine-tuning yok", report["content"])
        self.assertIn("Enflasyon", report["content"])
        self.assertTrue(list(Path(core.academy.reports_dir).glob("haftalik-*.md")))

    def test_no_model_no_score_and_ram_guard(self):
        core = self.setup_core([], available=False)
        with self.assertRaises(ValueError):
            core.training.schedule_exam("arin", 1)
        self.assertEqual(core.training.runs(), [])

        from alodbe.guardian.guardian import Busy
        core = self.setup_core(["x"])

        def busy():
            raise Busy("Sistem RAM kullanımı %85 eşiğinde")
        core.guardian.check_new_task = busy
        with self.assertRaises(Busy):
            core.training.schedule_exam("arin", 1)
        self.assertEqual(core.training.runs(), [])
        with self.assertRaises(ValueError):
            core.training.schedule_exam("arin", 4)  # sorusu olmayan seviye

    def test_cancel_during_ram_wait(self):
        from alodbe.guardian.guardian import Busy
        core = self.setup_core([])
        training = core.training
        rid = training.schedule_exam("arin", 1)["id"]
        waiting = threading.Event()

        def busy():
            waiting.set()
            raise Busy("RAM")

        core.guardian.check_new_task = busy
        thread = threading.Thread(target=training.execute_run, args=(rid,), daemon=True)
        thread.start()
        self.assertTrue(waiting.wait(2))
        training.cancel(rid)
        thread.join(2)
        self.assertFalse(thread.is_alive())
        self.assertEqual(training.run(rid)["status"], "cancelled")
        self.assertFalse(core.engine.calls)

    def test_cancel_on_last_answer(self):
        training = self.setup_core([]).training
        rid = training.schedule_exam("arin", 1)["id"]

        def answer(agent, question):
            if training.answers(rid):
                training.cancel(rid)
            return "giderler liste enflasyon nominal"

        training.answer = answer
        training.execute_run(rid)
        self.assertEqual(training.run(rid)["status"], "cancelled")
        self.assertIsNone(training.run(rid)["score"])
        self.assertEqual(len(training.answers(rid)), 1)
        self.assertFalse(training.retraining())

    def test_worker_cancel_and_restart_marks_failed(self):
        core = self.setup_core(["giderler listelenir", "enflasyon nominal"])
        core.training.start()
        run = core.training.schedule_exam("arin", 1)
        self.assertTrue(core.training.wait_idle(10))
        self.assertEqual(core.training.run(run["id"])["status"], "done")
        core.training.stop()
        # Kuyrukta bekleyen sınav: iptal edilebilir.
        queued = core.training.schedule_exam("arin", 1)
        self.assertEqual(core.training.cancel(queued["id"])["status"], "cancelled")
        # Yarıda kalan (yeniden başlatma): puansız 'failed'.
        stuck = core.training.schedule_exam("arin", 1)
        core.training.start()
        self.assertEqual(core.training.run(stuck["id"])["status"], "failed")
        self.assertIsNone(core.training.run(stuck["id"])["score"])
        core.training.stop()

    def test_common_exam_answered_by_emre(self):
        core = self.fake_core(replies=["giderler liste", "enflasyon nominal"])
        core.training.import_exam(tiny_exam(agent="ortak"))
        run = core.training.schedule_exam("ortak", 1)
        core.training.execute_run(run["id"])
        self.assertIn("ALODBE-EMRE", core.engine.calls[0][0]["content"])
        self.assertEqual(core.training.run(run["id"])["passed"], 1)


class InterfaceTest(TempRoot):
    def test_cli_import_status_approve_rollback(self):
        def cli(*args):
            proc = subprocess.run([sys.executable, "-m", "alodbe", "--root", str(self.tmp), "academy", *args], cwd=ROOT,
                                  capture_output=True, text=True, encoding="utf-8", timeout=180)
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            self.assertTrue(proc.stdout.isascii(), proc.stdout[:200])
            return json.loads(proc.stdout)
        imported = cli("import", str(built()))
        self.assertGreater(imported["added_items"], 500)
        self.assertEqual(cli("import", str(built()))["added_items"], 0)
        status = cli("status")
        self.assertEqual(status["packs"], {"pending": 11})
        self.assertEqual(status["unapproved_active"], 0)
        self.assertEqual(status["questions"], imported["added_questions"])
        approved = cli("approve", "--pack", "academy-v2.ethem")
        self.assertGreater(approved["facts_written"], 30)
        self.assertGreater(cli("rollback", "--pack", "academy-v2.ethem")["facts_deactivated"], 30)


class ApiTest(TempRoot):
    def test_api_routes(self):
        import http.client
        import threading
        import time

        import uvicorn

        from alodbe.intelligence.engine import free_port
        from alodbe.web.app import create_app
        port = free_port()
        self.write_config(f"[server]\nport = {port}\n")
        core = self.fake_core(replies=["giderler liste", "enflasyon nominal"])
        core.training.start()
        server = uvicorn.Server(uvicorn.Config(create_app(core), host="127.0.0.1", port=port, log_level="warning"))
        thread = threading.Thread(target=server.run, daemon=True)
        thread.start()
        self.addCleanup(lambda: (setattr(server, "should_exit", True), thread.join(10)))
        for _ in range(100):
            if server.started:
                break
            time.sleep(0.05)

        def req(method, path, body=None, csrf=True):
            conn = http.client.HTTPConnection("127.0.0.1", port, timeout=30)
            hdrs = {"Host": f"127.0.0.1:{port}"}
            if method != "GET":
                hdrs["Content-Type"] = "application/json"
                if csrf:
                    hdrs["X-ALODBE"] = "1"
            conn.request(method, path, body=json.dumps(body) if body is not None else None, headers=hdrs)
            resp = conn.getresponse()
            data = json.loads(resp.read() or b"null")
            conn.close()
            return resp.status, data

        core.training.import_pack(tiny_pack())
        core.training.import_exam(tiny_exam())
        status, packs = req("GET", "/api/academy/v2/packs")
        self.assertEqual((status, packs[0]["id"], packs[0]["status"]), (200, "test.arin", "pending"))
        self.assertEqual(req("GET", "/api/academy/v2/packs/test.arin/items?status=pending")[1][0]["status"], "pending")
        self.assertEqual(req("POST", "/api/academy/v2/approve", {"packs": ["test.arin"]}, csrf=False)[0], 403)
        self.assertEqual(req("POST", "/api/academy/v2/items/arin.f1.a/reject")[0], 200)
        self.assertEqual(req("POST", "/api/academy/v2/approve", {"packs": ["yok"]})[0], 404)
        status, res = req("POST", "/api/academy/v2/approve", {"packs": ["test.arin"]})
        self.assertEqual((status, res["facts_written"]), (200, 1))
        status, runs = req("POST", "/api/academy/v2/exams", {"agent": "ARIN", "level": 1})
        self.assertEqual((status, len(runs)), (200, 1))
        run = runs[0]
        self.assertTrue(core.training.wait_idle(10))
        status, detail = req("GET", f"/api/academy/v2/exams/{run['id']}")
        self.assertEqual((detail["status"], detail["passed"], len(detail["answers"])), ("done", 1, 2))
        self.assertEqual(req("POST", "/api/academy/v2/exams", {"agent": "arin", "level": 3})[0], 400)
        exams = req("GET", "/api/academy/v2/exams")[1]
        self.assertEqual(exams["summary"][0]["reached_level"], 1)
        self.assertEqual(req("GET", "/api/academy/v2/retraining")[0], 200)
        self.assertIn("Akademi V2", req("POST", "/api/academy/v2/weekly-report")[1]["content"])
        st = req("GET", "/api/academy/v2/status")[1]
        self.assertIn("ağırlıkları değişmez", st["fine_tuning"])
        core.training.stop()


import os  # noqa: E402
import unittest  # noqa: E402


@unittest.skipUnless(os.environ.get("ALODBE_TEST_LLAMA_SERVER") and os.environ.get("ALODBE_TEST_GGUF"),
                     "Gerçek llama-server/GGUF verilmedi (NOT_RUN)")
class RealEngineExamTest(TempRoot):
    def test_exam_runs_on_real_llama_server(self):
        """Sınav hattı gerçek llama-server ile uçtan uca çalışır; puan modelin gerçek cevabından hesaplanır."""
        server = Path(os.environ["ALODBE_TEST_LLAMA_SERVER"]).resolve()
        (self.tmp / "models").mkdir()
        shutil.copy(os.environ["ALODBE_TEST_GGUF"], self.tmp / "models" / "test.gguf")
        self.write_config(f'[runtime]\nllama_server = "{server.as_posix()}"\n'
                          "[model]\ncontext = 2048\nthreads = 2\nmax_tokens = 24\nload_timeout_seconds = 120\n")
        core = self.make_core()
        core.training.import_exam(tiny_exam())
        run = core.training.schedule_exam("arin", 1)
        core.training.execute_run(run["id"])
        run = core.training.run(run["id"])
        self.assertEqual((run["status"], run["answered"], run["total"]), ("done", 2, 2))
        answers = core.training.answers(run["id"])
        for a in answers:
            self.assertEqual(a["hits"], keyword_hits(a["answer"], json.loads(a["keywords"])))
            self.assertEqual(a["correct"], int(a["hits"] >= a["min_hits"]))
        self.assertAlmostEqual(run["score"], sum(a["correct"] for a in answers) / 2)
        self.assertEqual(run["passed"], int(run["score"] >= 0.85))
        self.assertEqual(run["model"], "test.gguf")
        core.engine.unload()
