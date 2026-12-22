"""Web entegrasyon testi: gerçek uvicorn sunucusu, gerçek HTTP istekleri."""
import http.client
import json
import threading
import time
import unittest

import uvicorn

from alodbe import VERSION
from alodbe.intelligence.engine import free_port
from alodbe.web.app import create_app
from tests.helpers import TempRoot


class WebTests(TempRoot):
    def setUp(self):
        super().setUp()
        self.port = free_port()
        self.write_config(f"[server]\nport = {self.port}\n")
        self.core = self.make_core()
        server = uvicorn.Server(uvicorn.Config(create_app(self.core), host="127.0.0.1", port=self.port,
                                               log_level="warning"))
        self.thread = threading.Thread(target=server.run, daemon=True)
        self.thread.start()
        self.addCleanup(lambda: (setattr(server, "should_exit", True), self.thread.join(10)))
        for _ in range(100):
            if server.started:
                break
            time.sleep(0.05)

    def request(self, method, path, body=None, headers=None, host=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=30)
        hdrs = {"Host": host or f"127.0.0.1:{self.port}"}
        if method != "GET":
            hdrs |= {"X-ALODBE": "1", "Content-Type": "application/json"}
        hdrs |= headers or {}
        conn.request(method, path, body=json.dumps(body) if body is not None else None, headers=hdrs)
        resp = conn.getresponse()
        data = resp.read()
        conn.close()
        try:
            payload = json.loads(data)
        except ValueError:
            payload = data.decode("utf-8", "replace")
        return resp.status, payload, resp.headers

    def test_work_mode_and_chat_stream(self):
        url = "/api/work-mode"
        self.assertEqual(self.request("GET", url)[1]["profile"], "balanced")
        self.assertEqual(self.request("POST", url+"/profile", {"profile":"fast"}, {"X-ALODBE":""})[0], 403)
        self.assertEqual(self.request("POST", url+"/profile", {"profile":"fast"})[0], 200)
        self.assertEqual(self.request("GET", url)[1]["profile"], "fast")
        self.assertTrue(self.request("POST", url+"/night", {"enabled":True})[1]["enabled"])
        self.assertEqual(self.request("GET", url+"/morning?unread=true")[1], [])
        self.assertEqual(self.request("POST", url+"/morning/2026-01-01/read")[0], 404)
        self.assertEqual(self.request("POST", url+"/practice")[0], 400)
        code, data, _ = self.request("POST", "/api/chat/stream", {"message": "/yardım"})
        self.assertEqual(code, 200)
        self.assertIn("/hatırla", data["result"]["reply"])
        self.assertEqual(self.core.memory.message(data["result"]["message_id"])["content"], data["result"]["reply"])

    def test_health_and_security_headers(self):
        status, health, headers = self.request("GET", "/api/health")
        self.assertEqual(status, 200)
        self.assertEqual(health["version"], VERSION)
        self.assertEqual(health["memory_db"], "ok")
        self.assertEqual(health["model"]["state"], "runtime_missing")
        self.assertIn("default-src 'self'", headers["Content-Security-Policy"])
        self.assertEqual(headers["X-Frame-Options"], "DENY")

    def test_foreign_host_rejected(self):
        self.assertEqual(self.request("GET", "/api/health", host="evil.example:80")[0], 403)
        self.assertEqual(self.request("GET", "/api/health", host=f"192.168.1.5:{self.port}")[0], 403)

    def test_post_requires_header_and_origin(self):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        conn.request("POST", "/api/backup", body="{}", headers={"Host": f"127.0.0.1:{self.port}",
                                                                 "Content-Type": "application/json"})
        self.assertEqual(conn.getresponse().status, 403)
        conn.close()
        status, _, _ = self.request("POST", "/api/backup", {}, headers={"Origin": "https://evil.example"})
        self.assertEqual(status, 403)

    def test_no_docs_endpoints(self):
        for path in ("/docs", "/openapi.json", "/redoc"):
            self.assertEqual(self.request("GET", path)[0], 404)

    def test_panel_and_static(self):
        status, page, _ = self.request("GET", "/")
        self.assertEqual(status, 200)
        self.assertIn("ALODBE", page)
        self.assertEqual(self.request("GET", "/static/app.js")[0], 200)

    def test_chat_flow_without_model(self):
        status, result, _ = self.request("POST", "/api/chat", {"message": "/hatırla Kedi adı Pamuk | kullanıcı"})
        self.assertEqual(status, 200)
        self.assertIn("Kaydettim", result["reply"])
        status, result, _ = self.request("POST", "/api/chat", {"message": "Merhaba",
                                                                "conversation_id": result["conversation_id"]})
        self.assertIn("kurulu değil", result["reply"])
        status, feedback, _ = self.request("POST", "/api/feedback", {"message_id": result["message_id"],
                                                                       "positive": False, "note": "deneme"})
        self.assertEqual(status, 200)
        facts = self.request("GET", "/api/memory/facts?q=Pamuk")[1]
        self.assertEqual(len(facts), 1)
        self.assertEqual(self.request("DELETE", f"/api/memory/facts/{facts[0]['id']}")[0], 200)
        self.assertEqual(self.request("DELETE", f"/api/memory/facts/{facts[0]['id']}")[0], 404)

    def test_model_load_without_runtime_is_honest_error(self):
        status, body, _ = self.request("POST", "/api/models/load", {})
        self.assertEqual(status, 400)
        self.assertIn("llama.cpp", body["detail"])

    def test_download_requires_exact_license(self):
        status, body, _ = self.request("POST", "/api/models/download", {"id": "qwen3-4b", "accept_license": "evet"})
        self.assertEqual(status, 403)
        self.assertEqual(self.core.downloader.state["status"], "idle")

    def test_approval_endpoints(self):
        self.core.workspace.write({"dosya": "a.txt", "icerik": "x"})
        outcome = self.core.agent.run_tool("dosya_sil", {"dosya": "a.txt"})
        aid = outcome["approval_id"]
        self.assertEqual(self.request("POST", f"/api/approvals/{aid}/execute", {})[0], 403)
        self.assertEqual(self.request("POST", f"/api/approvals/{aid}", {"approve": True})[0], 200)
        status, result, _ = self.request("POST", f"/api/approvals/{aid}/execute", {})
        self.assertEqual((status, result["status"]), (200, "done"))
        self.assertEqual(self.request("POST", f"/api/approvals/{aid}/execute", {})[0], 403)

    def test_status_reports_planned_modules_honestly(self):
        status = self.request("GET", "/api/status")[1]
        self.assertEqual(status["voice"]["status"], "partial")
        self.assertEqual(status["voice"]["offline_stt"], "not_installed")
        self.assertFalse(status["voice"]["browser_recognition_allowed"])
        self.assertIn("planned", status["modules"]["model_lab"])
        self.assertEqual(status["office"]["visual_office"], "active")

    def test_academy_and_backup_endpoints(self):
        status, item, _ = self.request("POST", "/api/academy/knowledge",
                                       {"topic": "Test", "content": "Bilgi", "source": "https://ornek.com"})
        self.assertEqual(item["status"], "collected")
        self.assertEqual(self.request("POST", f"/api/academy/research/{item['id']}/verify",
                                      {"verified": True})[1]["status"], "stored")
        skill = self.request("POST", "/api/academy/skills", {"name": "s", "procedure": "p", "triggers": ["t"],
                                                              "tests": [{"girdi": "g", "beklenen": ["b"]}]})[1]
        self.assertEqual(self.request("POST", f"/api/academy/skills/{skill['id']}/approve", {})[0], 400)
        self.assertEqual(self.request("POST", f"/api/academy/skills/{skill['id']}/delete", {})[0], 404)
        self.assertEqual(self.request("POST", "/api/academy/skills/rollback/s", {})[0], 400)
        self.assertIn("ALODBE", self.request("GET", "/api/reports/daily")[1]["content"])
        self.assertEqual(self.request("POST", "/api/modellab/export", {})[0], 400)
        self.assertEqual(self.request("POST", "/api/backup", {})[0], 200)
        self.assertEqual(len(self.request("GET", "/api/backups")[1]), 1)

    def test_v11_office_and_task_endpoints(self):
        status, state, _ = self.request("GET", "/api/office/state")
        self.assertEqual(status, 200)
        self.assertEqual(len(state["characters"]), 10)
        self.assertEqual(state["resources"]["budget_gb"], 10.0)
        status, staff, _ = self.request("GET", "/api/employees")
        self.assertEqual([e["id"] for e in staff][:2], ["emre", "berfin"])
        self.assertIn("performance", staff[0])
        status, job, _ = self.request("POST", "/api/tasks", {"goal": "Haftalık rapor", "priority": 2})
        self.assertEqual((status, job["status"]), (200, "queued"))
        status, paused, _ = self.request("POST", f"/api/tasks/{job['id']}/pause")
        self.assertEqual(paused["status"], "paused")
        self.assertEqual(self.request("POST", f"/api/tasks/{job['id']}/explode")[0], 404)
        self.assertEqual(self.request("POST", f"/api/tasks/{job['id']}/retry")[0], 400)
        self.assertEqual(self.request("POST", "/api/tasks", {"goal": "x", "priority": 9})[0], 422)
        status, listing, _ = self.request("GET", "/api/tasks")
        self.assertEqual(listing["jobs"][0]["id"], job["id"])
        self.assertEqual(self.request("GET", "/api/tasks/9999")[0], 404)

    def test_v11_memory_endpoints(self):
        status, a, _ = self.request("POST", "/api/memory/facts", {"content": "Depo kapasitesi 100 kutu",
                                                                   "source": "kullanıcı"})
        status, b, _ = self.request("POST", "/api/memory/facts", {"content": "Depo kapasitesi 120 kutu",
                                                                   "source": "kullanıcı"})
        self.assertEqual(len(b["conflicts"]), 1)
        status, conflicts, _ = self.request("GET", "/api/memory/conflicts")
        status, resolved, _ = self.request("POST", f"/api/memory/conflicts/{conflicts[0]['id']}", {"keep": b["id"]})
        self.assertEqual(resolved["status"], "resolved")
        status, upd, _ = self.request("PUT", f"/api/memory/facts/{b['id']}", {"content": "Depo kapasitesi 130 kutu",
                                                                               "source": "düzeltme"})
        status, history, _ = self.request("GET", f"/api/memory/facts/{upd['id']}/history")
        self.assertEqual(len(history), 2)
        status, own, _ = self.request("POST", "/api/memory/facts", {"content": "Arin notu", "source": "k",
                                                                     "scope": "employee", "owner": "ARIN"})
        self.assertEqual(status, 200)
        self.assertEqual(self.request("POST", "/api/memory/facts", {"content": "x", "source": "k",
                                                                    "scope": "employee", "owner": "yok"})[0], 404)
        status, stats, _ = self.request("GET", "/api/memory/stats")
        self.assertIn("by_scope", stats)
        self.assertEqual(self.request("DELETE", f"/api/memory/facts/{own['id']}")[0], 200)

    def test_v11_meetings_academy_logs_voice(self):
        # Model yokken toplantı dürüstçe reddedilir (sahte konuşma üretilmez).
        status, body, _ = self.request("POST", "/api/meetings", {"topic": "Plan", "participants": ["berna"]})
        self.assertEqual(status, 400)
        self.assertIn("dil modeli", body["detail"])
        self.assertEqual(self.request("POST", "/api/meetings", {"topic": "Plan", "participants": ["berna"],
                                                                "organizer": "orhan"})[0], 403)
        status, doc, _ = self.request("POST", "/api/academy/documents", {"filename": "a.txt", "content": "Bilgi."})
        self.assertEqual((status, doc["chunks"], doc["stored"]), (200, 1, 0))
        status, prog, _ = self.request("POST", "/api/academy/programs", {"employee": "berna", "topic": "Python"})
        self.assertEqual(prog["status"], "active")
        status, research, _ = self.request("POST", "/api/academy/research", {"topic": "Ankara"})
        self.assertEqual((status, research["status"]), (200, "denied"))  # internet kapalı: araç reddedilir
        self.assertEqual(self.request("GET", "/api/logs?name=alodbe")[0], 200)
        self.assertEqual(self.request("GET", "/api/logs?name=../../x")[0], 404)
        status, voice, _ = self.request("GET", "/api/voice")
        self.assertEqual(voice["wake_word"], "alodbe")
        self.assertEqual(self.request("POST", "/api/voice/understand", {"text": "alodbe saat kaç"})[1], {"kind": "command", "text": "saat kaç"})
        self.assertEqual(self.request("POST", "/api/voice/understand", {"text": "özel konuşma"})[1]["text"], "")
        self.assertEqual(self.request("POST", "/api/voice/understand", {"text": "alodbe"}, {"X-ALODBE": ""})[0], 403)
        status, body, _ = self.request("POST", "/api/voice/say", {"text": "Merhaba", "persona": "emre"})
        self.assertEqual(status, 400)
        self.assertIn("WithVoice", body["detail"])
        self.assertEqual(self.request("POST", "/api/voice/say", {"text": "Merhaba", "persona": "yok"})[0], 404)
        self.assertEqual(self.request("POST", "/api/voice/hear", {"x": 1})[0], 400)
        self.assertEqual(self.request("POST", "/api/voice/warm", {})[0], 400)
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=30)
        conn.request("POST", "/api/voice/hear", body=b"\0" * 700_000, headers={"Host": f"127.0.0.1:{self.port}", "X-ALODBE": "1"})
        self.assertEqual(conn.getresponse().status, 413)
        conn.close()
        self.assertEqual(self.request("POST", "/api/corrections", {"message_id": 999, "correct_answer": "x"})[0], 404)
        status, perf, _ = self.request("GET", "/api/performance")
        self.assertEqual(len(perf), 10)


if __name__ == "__main__":
    unittest.main()
