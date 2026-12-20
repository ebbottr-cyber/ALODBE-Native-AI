"""Telefondan uzaktan erişim (Tailscale üzerinden) için kimlik doğrulama.

Panel her zaman yalnızca 127.0.0.1'de dinler. Uzaktan erişim yalnızca `tailscale serve` ile sağlanır:
Tailscale, kullanıcının kendi cihazlarından (tailnet) gelen HTTPS isteğini 127.0.0.1:8765'e iletir.
Port internete açılmaz.

Uzaktan gelen her istek için şunlar denetlenir:
- Tailscale Funnel (herkese açık internet) istekleri her zaman reddedilir.
- Host adı (veya X-Forwarded-Host) `[remote] hosts` listesinde ve `.ts.net` ile bitmelidir.
- Giriş şifresi zorunludur. Şifre PBKDF2-SHA256 (600.000 tur) özetiyle saklanır, düz metin tutulmaz.
- Oturum çerezi HttpOnly + Secure + SameSite=Strict'tir. Süresi sınırlıdır, yeniden başlatmada silinir.
- Art arda hatalı girişler kilitlenir: 5 dakikada en fazla 5 deneme.

Sunucunun kendisinden (127.0.0.1) yapılan yerel erişim eskisi gibi şifresizdir.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import re
import secrets
import threading
import time

PBKDF2_ITERATIONS = 600_000
MIN_PASSWORD_LENGTH = 10
COOKIE = "alodbe_session"
MAX_FAILURES = 5
FAILURE_WINDOW = 300.0
HOST_RE = re.compile(r"^(?=.{1,253}$)([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+ts\.net$")
FORWARD_HEADERS = ("x-forwarded-for", "x-forwarded-host", "x-forwarded-proto", "tailscale-user-login",
                   "tailscale-user-name")
PUBLIC_PATHS = {"/login", "/static/login.js", "/static/style.css", "/api/login"}


def hash_password(password: str, iterations: int = PBKDF2_ITERATIONS) -> str:
    if len(password) < MIN_PASSWORD_LENGTH:
        raise ValueError(f"Şifre en az {MIN_PASSWORD_LENGTH} karakter olmalı")
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)
    b64 = lambda raw: base64.b64encode(raw).decode("ascii")  # noqa: E731
    return f"pbkdf2_sha256${iterations}${b64(salt)}${b64(digest)}"


def valid_hash(value: str) -> bool:
    parts = value.split("$")
    if len(parts) != 4 or parts[0] != "pbkdf2_sha256":
        return False
    try:
        return int(parts[1]) >= 100_000 and len(base64.b64decode(parts[2])) >= 16 and \
            len(base64.b64decode(parts[3])) == 32
    except ValueError:
        return False


def verify_password(password: str, stored: str) -> bool:
    if not valid_hash(stored):
        return False
    _, iterations, salt, digest = stored.split("$")
    candidate = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), base64.b64decode(salt), int(iterations))
    return hmac.compare_digest(candidate, base64.b64decode(digest))


def normalize_host(value: str) -> str:
    """'ad.tailnet.ts.net:8765' -> 'ad.tailnet.ts.net' (küçük harf, sondaki nokta yok)."""
    value = (value or "").strip().lower().rstrip(".")
    if value.startswith("["):
        return value
    return value.rsplit(":", 1)[0] if value.count(":") == 1 else value


def valid_remote_host(value: str) -> bool:
    return bool(HOST_RE.match(normalize_host(value)))


class RemoteAuth:
    def __init__(self, settings: dict, clock=time.time):
        self.enabled = bool(settings.get("enabled"))
        self.hosts = {normalize_host(h) for h in settings.get("hosts", [])}
        self.password_hash = settings.get("password_hash", "")
        self.session_seconds = int(settings.get("session_hours", 12)) * 3600
        self.clock = clock
        self._sessions: dict[str, float] = {}
        self._failures: list[float] = []
        self._lock = threading.Lock()

    # --- istek sınıflandırma -------------------------------------------------
    @staticmethod
    def is_funnel(headers) -> bool:
        return "tailscale-funnel-request" in headers

    @staticmethod
    def is_forwarded(headers) -> bool:
        return any(name in headers for name in FORWARD_HEADERS)

    def remote_host(self, headers) -> str | None:
        """Uzaktan istek için izinli Tailscale adını döndürür; izinli değilse None."""
        if not self.enabled:
            return None
        for candidate in (headers.get("x-forwarded-host"), headers.get("host")):
            host = normalize_host(candidate or "")
            if host and host in self.hosts:
                return host
        return None

    # --- oturumlar ------------------------------------------------------------
    def locked(self) -> bool:
        now = self.clock()
        with self._lock:
            self._failures = [t for t in self._failures if now - t < FAILURE_WINDOW]
            return len(self._failures) >= MAX_FAILURES

    def login(self, password: str) -> str | None:
        if not self.enabled or self.locked():
            return None
        if not verify_password(password, self.password_hash):
            with self._lock:
                self._failures.append(self.clock())
            return None
        token = secrets.token_urlsafe(32)
        with self._lock:
            now = self.clock()
            self._sessions = {k: v for k, v in self._sessions.items() if v > now}
            self._sessions[token] = now + self.session_seconds
            self._failures.clear()
        return token

    def valid(self, token: str | None) -> bool:
        if not token:
            return False
        with self._lock:
            expiry = self._sessions.get(token)
            if expiry is None:
                return False
            if expiry <= self.clock():
                self._sessions.pop(token, None)
                return False
            return True

    def logout(self, token: str | None) -> None:
        with self._lock:
            self._sessions.pop(token or "", None)

    def cookie(self, token: str) -> str:
        return f"{COOKIE}={token}; Max-Age={self.session_seconds}; Path=/; HttpOnly; Secure; SameSite=Strict"

    @staticmethod
    def clear_cookie() -> str:
        return f"{COOKIE}=; Max-Age=0; Path=/; HttpOnly; Secure; SameSite=Strict"
