import json
import unittest

from alodbe.agent.agent import Agent, parse_plan, parse_tool_call
from alodbe.agent.tools import ToolError, Workspace, safe_calculate
from tests.helpers import FakeEngine, TempRoot


class ParsingTests(unittest.TestCase):
    TOOLS = {"hesapla": object(), "saat": object()}

    def test_tool_call(self):
        self.assertEqual(parse_tool_call('{"arac": "hesapla", "girdi": {"ifade": "2+2"}}', self.TOOLS),
                         ("hesapla", {"ifade": "2+2"}))
        self.assertEqual(parse_tool_call('```json\n{"arac": "saat"}\n```', self.TOOLS), ("saat", {}))

    def test_not_tool_call(self):
        self.assertIsNone(parse_tool_call("Merhaba, nasılsın?", self.TOOLS))
        self.assertIsNone(parse_tool_call('{"arac": "format_c", "girdi": {}}', self.TOOLS))
        long_text = "Bu uzun bir açıklama metnidir ve içinde " + '{"arac": "saat"}'
        self.assertIsNone(parse_tool_call(long_text, self.TOOLS))

    def test_plan(self):
        text = "1. Konuyu araştır\n2) Özet çıkar\n- Kaydet\nRastgele satır\n4. A\n5. B\n6. C"
        self.assertEqual(parse_plan(text), ["Konuyu araştır", "Özet çıkar", "Kaydet", "A", "B"])


class CalculatorTests(unittest.TestCase):
    def test_arithmetic(self):
        self.assertEqual(safe_calculate("12*(3+4)"), 84)
        self.assertEqual(safe_calculate("2^10"), 1024)
        self.assertAlmostEqual(safe_calculate("7,5/2"), 3.75)

    def test_no_code(self):
        for expr in ("__import__('os').system('dir')", "open('x')", "[1]*9", "a+1", "True+1"):
            with self.assertRaises((ToolError, SyntaxError)):
                safe_calculate(expr)

    def test_limits(self):
        with self.assertRaises(ToolError):
            safe_calculate("9**1000")
        with self.assertRaises(ToolError):
            safe_calculate("((9**100)**100)**100")


class WorkspaceTests(TempRoot):
    def test_sandbox(self):
        ws = Workspace(self.tmp / "ws")
        ws.write({"dosya": "alt/not.txt", "icerik": "merhaba"})
        self.assertEqual(ws.read({"dosya": "alt/not.txt"}), "merhaba")
        for bad in ("../disari.txt", str(self.tmp / "mutlak.txt"), "alt/../../x"):
            with self.assertRaises(ToolError):
                ws.write({"dosya": bad, "icerik": "x"})
        self.assertFalse((self.tmp / "disari.txt").exists())


class AgentTests(TempRoot):
    def make(self, replies=None, available=True, internet=False):
        return self.fake_core(replies, available, internet)

    def test_honest_without_model(self):
        core = self.make(available=False)
        result = core.agent.chat("Merhaba")
        self.assertIn("kurulu değil", result["reply"])
        self.assertFalse(result["model_used"])

    def test_commands_work_without_model(self):
        core = self.make(available=False)
        reply = core.agent.chat("/hatırla Proje adı ALODBE | kullanıcı")["reply"]
        self.assertIn("Kaydettim", reply)
        self.assertIn("ALODBE", core.agent.chat("/ara proje")["reply"])
        self.assertIn("Tercih kaydedildi", core.agent.chat("/tercih dil = Türkçe")["reply"])
        self.assertIn("dil: Türkçe", core.agent.chat("/tercihler")["reply"])
        self.assertIn("Bilinmeyen komut", core.agent.chat("/sil_her_seyi")["reply"])
        reply = core.agent.chat("/görev rapor yaz")["reply"]
        self.assertIn("kuyruğa alındı", reply)
        core.tasks.run_next()
        job = core.tasks.jobs()[0]
        self.assertEqual(job["status"], "failed")
        self.assertIn("dil modeli", job["error"])

    def test_learns_explicit_preference(self):
        core = self.make()
        result = core.agent.chat("Benim adım Berfin. Bana kısa cevap ver.")
        self.assertIn({"key": "ad", "value": "Berfin"}, result["learned"])
        self.assertEqual(core.memory.preferences()["cevap_uzunlugu"], "kısa")
        prompt, _ = core.agent.system_prompt("assistant", "selam")
        self.assertIn("Berfin", prompt)

    def test_memory_retrieval_in_prompt(self):
        core = self.make(["Ankara."])
        core.memory.add_fact("Türkiye'nin başkenti Ankara'dır", "ders kitabı", verified=True)
        result = core.agent.chat("Türkiye'nin başkenti neresi?")
        self.assertEqual(result["reply"], "Ankara.")
        self.assertTrue(result["used_memory"])
        self.assertIn("Ankara", core.engine.calls[0][0]["content"])

    def test_tool_loop(self):
        core = self.make(['{"arac": "hesapla", "girdi": {"ifade": "6*7"}}', "Sonuç 42."])
        result = core.agent.chat("6 çarpı 7 kaç?")
        self.assertEqual(result["reply"], "Sonuç 42.")
        self.assertEqual(result["tools"][0]["output"], "42")

    def test_delete_requires_approval_then_runs_once(self):
        core = self.make()
        core.workspace.write({"dosya": "a.txt", "icerik": "x"})
        outcome = core.agent.run_tool("dosya_sil", {"dosya": "a.txt"})
        self.assertEqual(outcome["status"], "approval")
        self.assertTrue((core.workspace.root / "a.txt").exists())
        with self.assertRaises(PermissionError):
            core.agent.execute_approval(outcome["approval_id"])
        core.guardian.decide_approval(outcome["approval_id"], True)
        self.assertEqual(core.agent.execute_approval(outcome["approval_id"])["status"], "done")
        self.assertFalse((core.workspace.root / "a.txt").exists())
        with self.assertRaises(PermissionError):
            core.agent.execute_approval(outcome["approval_id"])

    def test_overwrite_requires_approval_create_does_not(self):
        core = self.make()
        self.assertEqual(core.agent.run_tool("dosya_yaz", {"dosya": "b.txt", "icerik": "1"})["status"], "done")
        self.assertEqual(core.agent.run_tool("dosya_yaz", {"dosya": "b.txt", "icerik": "2"})["status"], "approval")
        self.assertEqual((core.workspace.root / "b.txt").read_text(encoding="utf-8"), "1")

    def test_network_denied_when_internet_off(self):
        core = self.make()
        self.assertEqual(core.agent.run_tool("web_getir", {"url": "https://example.com"})["status"], "denied")

    def test_network_needs_approval_when_internet_on(self):
        core = self.make(internet=True)
        self.assertEqual(core.agent.run_tool("web_getir", {"url": "https://example.com"})["status"], "approval")

    def test_plan_task(self):
        core = self.make(["1. [berna] Bilgiyi bul\n2. [orhany] Özetle", "Bilgi bulundu.", "Özet hazır.", "Rapor."])
        job = core.tasks.submit("Kısa bir özet hazırla")
        core.tasks.run_next()
        job = core.tasks.job(job["id"])
        self.assertEqual(job["status"], "done")
        self.assertEqual([s["assignee"] for s in job["subtasks"]], ["berna", "orhany"])
        self.assertEqual(core.memory.lessons(1)[0]["kind"], "success")

    def test_task_blocked_by_approval(self):
        core = self.make(["1. [efe] Dosyayı sil", '{"arac": "dosya_sil", "girdi": {"dosya": "z.txt"}}'])
        core.workspace.write({"dosya": "z.txt", "icerik": "x"})
        job = core.tasks.submit("z.txt dosyasını temizle")
        core.tasks.run_next()
        self.assertEqual(core.tasks.job(job["id"])["status"], "waiting_approval")
        self.assertTrue((core.workspace.root / "z.txt").exists())

    def test_office_persona(self):
        core = self.make(["Bütçe planı hazır."])
        result = core.agent.chat("Aylık bütçe", persona="finance")  # eski kimlik yeni karaktere eşlenir
        self.assertEqual(result["persona"], "arin")
        self.assertIn("ARIN", core.engine.calls[0][0]["content"])
        with self.assertRaises(KeyError):
            core.agent.chat("selam", persona="trader")


if __name__ == "__main__":
    unittest.main()
