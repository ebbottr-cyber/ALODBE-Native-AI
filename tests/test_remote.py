"""V1.1.1 telefondan erişim testleri: Tailscale adı, şifre, oturum çerezi, Funnel reddi, yerel erişimin korunması."""
import http.client
import json
import subprocess
import sys
import threading
import time
import unittest
from pathlib import Path

import uvicorn

from alodbe import config as config_module
from alodbe.intelligence.engine import free_port
from alodbe.web.app import create_app
from alodbe.web.remote import (COOKIE, RemoteAuth, hash_password, normalize_host, valid_hash, valid_remote_host,
                               verify_password)
from tests.helpers import TempRoot

HOST = "alodbe-vps.tail1234.ts.net"
PASSWORD = "Güçlü-Şifre-2026"


class PasswordAndHostTest(unittest.TestCase):
    def test_hash_and_verify(self):
        stored = hash_password(PASSWORD, iterations=100_000)
        self.assertTrue(valid_hash(stored))
        self.assertNotIn(PASSWORD, stored)
        self.assertTrue(verify_password(PASSWORD, stored))
        self.assertFalse(verify_password(PASSWORD + "x", stored))
        self.assertFalse(verify_password(PASSWORD, "düz-metin"))
        with self.assertRaises(ValueError):
            hash_password("kisa")

    def test_only_tailscale_names(self):
        self.assertTrue(valid_remote_host(HOST))
        self.assertTrue(valid_remote_host(HOST.upper() + ":8765"))
        self.assertEqual(normalize_host(HOST + ":8765"), HOST)
        for bad in ("example.com", "127.0.0.1", "ts.net", "evil.ts.net.example.com", 'a.ts.net"]', "", "a..ts.net"):
            self.assertFalse(valid_remote_host(bad), bad)

    def test_lockout_after_failures(self):
        now = [1000.0]
        auth = RemoteAuth({"enabled": True, "hosts": [HOST], "password_hash": hash_password(PASSWORD, 100_000)},
                          clock=lambda: now[0])
        for _ in range(5):
            self.assertIsNone(auth.login("yanlış-şifre"))
        self.assertTrue(auth.locked())
        self.assertIsNone(auth.login(PASSWORD))  # kilitliyken doğru şifre de reddedilir
        now[0] += 301
        token = auth.login(PASSWORD)
        self.assertTrue(auth.valid(token))
        now[0] += 12 * 3600 + 1
        self.assertFalse(auth.valid(token))  # süre doldu


class RemoteConfigTest(TempRoot):
    def test_defaults_off_and_validation(self):
        self.write_config("[server]\nport = 8765\n")
        self.assertFalse(self.load_config().raw["remote"]["enabled"])
        for text in ('[remote]\nenabled = true\nhosts = []\n',
                     f'[remote]\nenabled = true\nhosts = ["{HOST}"]\npassword_hash = ""\n',
                     '[remote]\nhosts = ["panel.example.com"]\n'):
            self.write_config(text)
            with self.assertRaises(config_module.ConfigError):
                self.load_config()

    def test_write_remote_preserves_rest(self):
        self.write_config("# yorum korunmalı\n[server]\nport = 8765\n\n[model]\nfile = \"qwen.gguf\"\n")
        path = self.tmp / "config" / "alodbe.toml"
        digest = hash_password(PASSWORD, 100_000)
        config_module.write_remote(path, True, [HOST + ":8765"], digest)
        config_module.write_remote(path, True, [HOST], digest)  # ikinci yazım bölümü çoğaltmaz
        text = path.read_text(encoding="utf-8")
        self.assertIn("# yorum korunmalı", text)
        self.assertEqual(text.count("[remote]"), 1)
        cfg = self.load_config()
        self.assertEqual(cfg.model["file"], "qwen.gguf")
        self.assertEqual((cfg.raw["remote"]["enabled"], cfg.raw["remote"]["hosts"]), (True, [HOST]))
        with self.assertRaises(config_module.ConfigError):
            config_module.write_remote(path, True, ['x.ts.net"]\nenabled = false #'], digest)
        config_module.write_remote(path, False, [HOST], digest)
        self.assertFalse(self.load_config().raw["remote"]["enabled"])

    def test_cli_reads_utf8_password_from_stdin(self):
        self.write_config("[server]\nport = 8765\n")
        cwd = Path(__file__).resolve().parents[1]
        run = lambda *a, stdin=None: subprocess.run(  # noqa: E731
            [sys.executable, "-m", "alodbe", "--root", str(self.tmp), "remote", *a], cwd=cwd, input=stdin,
            capture_output=True, timeout=120)
        short = run("enable", "--host", HOST, stdin="kisa\r\n".encode("utf-8"))
        self.assertEqual(short.returncode, 2)
        ok = run("enable", "--host", HOST, stdin=(PASSWORD + "\r\n").encode("utf-8"))
        self.assertEqual(ok.returncode, 0, ok.stderr.decode("utf-8", "replace"))
        self.assertTrue(ok.stdout.isascii())
        self.assertEqual(json.loads(ok.stdout)["hosts"], [HOST])
        stored = self.load_config().raw["remote"]["password_hash"]
        self.assertTrue(verify_password(PASSWORD, stored))  # Türkçe karakterli şifre bozulmadan
        keep = run("enable", "--host", HOST, "--keep-password")
        self.assertEqual(keep.returncode, 0)
        self.assertEqual(self.load_config().raw["remote"]["password_hash"], stored)
        off = run("disable")
        self.assertFalse(json.loads(off.stdout)["enabled"])


class RemoteWebTest(TempRoot):
    enabled = True

    def setUp(self):
        super().setUp()
        self.port = free_port()
        digest = hash_password(PASSWORD, 100_000)
        self.write_config(f'[server]\nport = {self.port}\n[remote]\nenabled = {str(self.enabled).lower()}\n'
                          f'hosts = ["{HOST}"]\npassword_hash = "{digest}"\n')
        self.core = self.make_core()
        server = uvicorn.Server(uvicorn.Config(create_app(self.core), host="127.0.0.1", port=self.port,
                                               log_level="warning"))
        thread = threading.Thread(target=server.run, daemon=True)
        thread.start()
        self.addCleanup(lambda: (setattr(server, "should_exit", True), thread.join(10)))
        for _ in range(100):
            if server.started:
                break
            time.sleep(0.05)

    def request(self, method, path, body=None, headers=None, host=None, remote=True):
        """remote=True: tailscale serve gibi davranır (Host = Tailscale adı + X-Forwarded-* başlıkları)."""
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=30)
        hdrs = {"Host": host or (f"{HOST}:{self.port}" if remote else f"127.0.0.1:{self.port}")}
        if remote:
            hdrs |= {"X-Forwarded-For": "100.101.102.103", "X-Forwarded-Proto": "https",
                     "X-Forwarded-Host": f"{HOST}:{self.port}", "Tailscale-User-Login": "kullanici@example.com"}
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

    def login(self, password=PASSWORD):
        status, body, headers = self.request("POST", "/api/login", {"password": password},
                                             headers={"Origin": f"https://{HOST}:{self.port}"})
        return status, body, headers.get("set-cookie", "")

    def test_local_access_unchanged(self):
        status, health, _ = self.request("GET", "/api/health", remote=False)
        self.assertEqual(status, 200)
        self.assertEqual(self.request("GET", "/", remote=False)[0], 200)

    def test_remote_requires_login(self):
        status, body, _ = self.request("GET", "/api/health")
        self.assertEqual((status, body["detail"]), (401, "Giriş gerekli"))
        status, _, headers = self.request("GET", "/")
        self.assertEqual((status, headers["location"]), (303, "/login"))
        for path in ("/login", "/static/login.js", "/static/style.css"):
            self.assertEqual(self.request("GET", path)[0], 200, path)
        self.assertEqual(self.request("GET", "/static/app.js")[0], 303)

    def test_login_session_and_logout(self):
        status, _, cookie = self.login("yanlış-şifre-123")
        self.assertEqual((status, cookie), (401, ""))
        status, body, cookie = self.login()
        self.assertEqual((status, body["remote"]), (200, True))
        for flag in ("HttpOnly", "Secure", "SameSite=Strict", "Max-Age=43200"):
            self.assertIn(flag, cookie)
        session = {"Cookie": cookie.split(";")[0]}
        self.assertEqual(self.request("GET", "/api/health", headers=session)[0], 200)
        self.assertEqual(self.request("GET", "/", headers=session)[0], 200)
        status, info, _ = self.request("GET", "/api/remote", headers=session)
        self.assertEqual((info["enabled"], info["hosts"], info["this_request_remote"]), (True, [HOST], True))
        # POST: uzaktan Origin yalnızca https://<Tailscale adı> olabilir; X-ALODBE zorunlu.
        ok_origin = session | {"Origin": f"https://{HOST}:{self.port}"}
        self.assertEqual(self.request("POST", "/api/backup", {}, headers=ok_origin)[0], 200)
        bad = session | {"Origin": f"http://127.0.0.1:{self.port}"}
        self.assertEqual(self.request("POST", "/api/backup", {}, headers=bad)[0], 403)
        evil = session | {"Origin": "https://evil.example.com"}
        self.assertEqual(self.request("POST", "/api/backup", {}, headers=evil)[0], 403)
        self.assertEqual(self.request("POST", "/api/logout", {}, headers=ok_origin)[0], 200)
        self.assertEqual(self.request("GET", "/api/health", headers=session)[0], 401)
        # Sahte/eski çerez işe yaramaz.
        self.assertEqual(self.request("GET", "/api/health", headers={"Cookie": f"{COOKIE}=uydurma"})[0], 401)

    def test_lockout_via_http(self):
        for _ in range(5):
            self.assertEqual(self.login("yanlış-şifre-123")[0], 401)
        self.assertEqual(self.login()[0], 429)

    def test_funnel_and_foreign_hosts_rejected(self):
        self.assertEqual(self.request("GET", "/login", headers={"Tailscale-Funnel-Request": "?1"})[0], 403)
        self.assertEqual(self.request("GET", "/api/health", remote=False,
                                      headers={"Tailscale-Funnel-Request": "?1"})[0], 403)
        self.assertEqual(self.request("GET", "/login", host="baska.tail1234.ts.net",
                                      headers={"X-Forwarded-Host": "baska.tail1234.ts.net"})[0], 403)
        self.assertEqual(self.request("GET", "/login", host="evil.example.com", remote=False)[0], 403)
        # Yerel Host ama yönlendirilmiş istek (vekil üzerinden) yerel sayılmaz.
        self.assertEqual(self.request("GET", "/api/health", remote=False,
                                      headers={"X-Forwarded-For": "203.0.113.9"})[0], 403)

    def test_host_rewritten_to_localhost_still_needs_login(self):
        # Vekil Host'u 127.0.0.1'e çevirse bile X-Forwarded-Host ile uzaktan istek olarak tanınır ve giriş ister.
        status, _, _ = self.request("GET", "/api/health", host=f"127.0.0.1:{self.port}")
        self.assertEqual(status, 401)


class RemoteDisabledWebTest(RemoteWebTest):
    enabled = False

    def setUp(self):
        TempRoot.setUp(self)
        self.port = free_port()
        self.write_config(f"[server]\nport = {self.port}\n")
        self.core = self.make_core()
        server = uvicorn.Server(uvicorn.Config(create_app(self.core), host="127.0.0.1", port=self.port,
                                               log_level="warning"))
        thread = threading.Thread(target=server.run, daemon=True)
        thread.start()
        self.addCleanup(lambda: (setattr(server, "should_exit", True), thread.join(10)))
        for _ in range(100):
            if server.started:
                break
            time.sleep(0.05)

    def test_remote_requires_login(self):
        # Kapalıyken Tailscale adıyla hiçbir sayfa açılmaz (giriş sayfası dahil).
        for path in ("/login", "/", "/api/health"):
            self.assertEqual(self.request("GET", path)[0], 403, path)
        self.assertEqual(self.login()[0], 403)

    # Kapalıyken giriş/oturum testleri anlamsızdır (giriş 403 döner; yukarıda denetlendi).
    test_login_session_and_logout = None
    test_lockout_via_http = None

    def test_host_rewritten_to_localhost_still_needs_login(self):
        self.assertEqual(self.request("GET", "/api/health", host=f"127.0.0.1:{self.port}")[0], 403)


if __name__ == "__main__":
    unittest.main()
