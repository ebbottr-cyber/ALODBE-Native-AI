"""Web entegrasyon testi: gerçek uvicorn sunucusu, gerçek HTTP istekleri."""
import http.client
import json
import threading
import time
import unittest

import uvicorn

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

    def test_health_and_security_headers(self):
        status, health, headers = self.request("GET", "/api/health")
        self.assertEqual(status, 200)
        self.assertEqual(health["version"], "1.0.001")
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
        self.assertEqual(status["voice"]["status"], "planned")
        self.assertIn("planned", status["modules"]["model_lab"])
        self.assertIn("planned", status["modules"]["office"])
        self.assertEqual(status["office"]["visual_office"], "planned")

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


if __name__ == "__main__":
    unittest.main()
