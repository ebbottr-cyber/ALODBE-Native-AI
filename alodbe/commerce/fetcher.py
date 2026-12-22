"""İzinli, salt okunur web erişimi.

Her istek sırasıyla şunlardan geçer: Guardian kuralı (yapılandırma + kaynak izni + alan adı + yol),
hız ve günlük sınır, robots.txt, genel IP denetimi. CAPTCHA, giriş ve erişim engeli aşılmaz; durum
kaydedilir ve kaynak dinlenmeye alınır. Yönlendirmeler aynı denetimden geçer.
"""
from __future__ import annotations

import datetime as dt
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import zlib
from email.utils import parsedate_to_datetime

from ..agent.tools import ToolError, check_public_url
from ..guardian.rules import COMMERCE_HOSTS, commerce_request_denied

USER_AGENT = "ALODBE-Commerce/2.0 (kisisel arastirma asistani; robots.txt uyumlu)"
AGENT_TOKEN = "alodbe-commerce"
MAX_BYTES = 4 * 1024 * 1024
MAX_REDIRECTS = 4
BLOCK_WAIT = 24 * 3600
CHALLENGE = re.compile(r"captcha|are you a robot|robot olmad|unusual traffic|access denied|punish\?|cf-challenge|"
                       r"cf_chl_|just a moment\.\.\.|px-captcha|geetest|slide to verify|güvenlik doğrulaması", re.I)
LOGIN = re.compile(r"/(?:login|signin|member/signin|giris)(?:[/.?]|$)", re.I)


class FetchBlocked(RuntimeError):
    """İstek yapılmadı veya site izin vermedi. retry_at doluysa o zamana kadar beklenir."""

    def __init__(self, status: str, detail: str, retry_at: float | None = None):
        super().__init__(detail)
        self.status, self.retry_at = status, retry_at


class Robots:
    """RFC 9309 eşleştirici: en uzun kural kazanır, eşitlikte allow; * ve $ desteklenir."""

    def __init__(self, text: str | None, allow_all: bool = False, deny_all: bool = False):
        self.allow_all, self.deny_all, self.delay = allow_all, deny_all, 0.0
        self.error = ""  # robots.txt okunamadıysa neden
        groups: dict[str, list[tuple[bool, str]]] = {}
        delays: dict[str, float] = {}
        agents: list[str] = []
        in_rules = False
        for raw in (text or "").splitlines():
            key, sep, value = raw.split("#", 1)[0].partition(":")
            key, value = key.strip().lower(), value.strip()
            if not sep:
                continue
            if key == "user-agent":
                if in_rules:
                    agents, in_rules = [], False
                agents.append(value.lower())
                groups.setdefault(value.lower(), [])
            elif key in ("allow", "disallow"):
                in_rules = True
                for agent in agents:
                    if value:
                        groups[agent].append((key == "allow", value))
            elif key == "crawl-delay":
                in_rules = True
                try:
                    for agent in agents:
                        delays[agent] = float(value)
                except ValueError:
                    pass
        mine = next((a for a in groups if a != "*" and a and a in AGENT_TOKEN), "*")
        self.rules = groups.get(mine, [])
        self.delay = min(3600.0, max(0.0, delays.get(mine, 0.0)))

    def allowed(self, path: str) -> bool:
        if self.allow_all or self.deny_all:
            return self.allow_all
        path = urllib.parse.unquote(path)
        best = (-1, True)
        for allow, rule in self.rules:
            rule = urllib.parse.unquote(rule)
            pattern = "".join(".*" if c == "*" else re.escape(c) for c in rule.rstrip("$")) + ("$" if rule.endswith("$") else "")
            if re.match(pattern, path) and (len(rule), allow) > best:
                best = (len(rule), allow)
        return best[1]


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


class Fetcher:
    def __init__(self, book, settings: dict, browser=None, check_url=check_public_url, opener=None):
        self.book = book
        self.settings = settings
        self.browser = browser
        self.check_url = check_url
        self._open = (opener or urllib.request.build_opener(_NoRedirect)).open
        self._robots: dict[str, tuple[float, Robots]] = {}
        self._lock = threading.Lock()

    @property
    def enabled(self) -> bool:
        return bool(self.settings.get("network"))

    def denied(self, source: str, url: str) -> str | None:
        parts = urllib.parse.urlsplit(url)
        return commerce_request_denied(source, "GET", parts.scheme, parts.hostname or "", parts.path, self.enabled,
                                       bool(self.book.state(source)["consent"]))

    # -- hız sınırı ------------------------------------------------------------------
    def _reserve(self, source: str, interval: float):
        now, today = time.time(), dt.date.today().isoformat()
        limit = int(self.settings.get("daily_requests_per_source", 200))
        with self._lock, self.book.memory.transaction() as db:
            row = db.execute("SELECT next_allowed, day, day_count FROM commerce_sources WHERE id=?", (source,)).fetchone()
            if row["next_allowed"] > now:
                raise FetchBlocked("hiz_siniri", "Kaynak dinlenme süresinde", row["next_allowed"])
            count = row["day_count"] if row["day"] == today else 0
            if count >= limit:
                tomorrow = dt.datetime.combine(dt.date.today() + dt.timedelta(days=1), dt.time(0, 5)).timestamp()
                raise FetchBlocked("hiz_siniri", f"Günlük istek sınırı ({limit}) doldu", tomorrow)
            db.execute("UPDATE commerce_sources SET next_allowed=?, day=?, day_count=? WHERE id=?",
                       (now + interval, today, count + 1, source))

    # -- tek istek -------------------------------------------------------------------
    def _request(self, url: str, accept: str, limit: int = MAX_BYTES) -> tuple[int, dict, bytes]:
        try:
            self.check_url(url)
        except ToolError as exc:
            raise FetchBlocked("hata", str(exc)) from exc
        request = urllib.request.Request(url, method="GET", headers={
            "User-Agent": USER_AGENT, "Accept": accept, "Accept-Language": "tr,en;q=0.7", "Accept-Encoding": "gzip"})
        try:
            with self._open(request, timeout=25) as resp:
                return resp.status, dict(resp.headers.items()), _body(resp, limit)
        except urllib.error.HTTPError as exc:
            with exc:
                return exc.code, dict(exc.headers.items()), _body(exc, 256 * 1024)
        except (OSError, zlib.error, EOFError) as exc:
            raise FetchBlocked("hata", f"Bağlantı hatası: {exc}") from exc

    def robots(self, url: str) -> Robots:
        parts = urllib.parse.urlsplit(url)
        base = f"{parts.scheme}://{parts.netloc}"
        cached = self._robots.get(base)
        if cached and cached[0] > time.time():
            return cached[1]
        ttl = 24 * 3600
        try:
            code, headers, body = self._request(base + "/robots.txt", "text/plain", 512 * 1024)
            if code in (301, 302, 307, 308):  # yalnızca aynı ana makineye tek yönlendirme izlenir
                target = urllib.parse.urljoin(base + "/robots.txt", _header(headers, "location"))
                if urllib.parse.urlsplit(target).netloc == parts.netloc:
                    code, headers, body = self._request(target, "text/plain", 512 * 1024)
            if code == 200:
                rules = Robots(body.decode("utf-8", "replace"))
            elif code in (404, 410):
                rules = Robots(None, allow_all=True)
            else:  # 401/403/5xx ve belirsiz durumlarda erişim yok sayılır
                rules, ttl = Robots(None, deny_all=True), 3600
                rules.error = f"robots.txt okunamadı (HTTP {code}); erişim yok sayıldı"
        except FetchBlocked as exc:
            rules, ttl = Robots(None, deny_all=True), 600
            rules.error = f"robots.txt okunamadı: {exc}"
        self._robots[base] = (time.time() + ttl, rules)
        return rules

    def get(self, source: str, url: str, accept: str = "text/html,application/xhtml+xml", render: bool = False,
            check_robots: bool = True) -> dict:
        """{'url','body','headers'} döner veya FetchBlocked yükseltir. Durum kaynak kaydına işlenir."""
        reason = self.denied(source, url)
        if reason:
            raise FetchBlocked("izin_yok", reason)
        interval = float(self.settings.get("min_interval_seconds", 20))
        rules = self.robots(url) if check_robots else None
        if rules:
            interval = max(interval, rules.delay)
        self._reserve(source, interval)
        try:
            return self._get(source, url, accept, render, check_robots)
        except FetchBlocked as exc:
            wait = max(0.0, (exc.retry_at or 0) - time.time())
            self.book.record(source, exc.status, str(exc), getattr(exc, "code", None), wait)
            raise

    def _get(self, source, url, accept, render, check_robots) -> dict:
        for _ in range(MAX_REDIRECTS + 1):
            path = urllib.parse.urlsplit(url)
            full = (path.path or "/") + ("?" + path.query if path.query else "")
            rules = self.robots(url) if check_robots else None
            if rules and rules.error:
                raise FetchBlocked("engellendi" if "HTTP 40" in rules.error else "hata", rules.error)
            if rules and not rules.allowed(full):
                raise FetchBlocked("robots_engeli", f"robots.txt bu adrese izin vermiyor: {path.path or '/'}")
            if render and self.browser is not None and self.browser.available():
                page = self.browser.render(url, lambda u: self.denied(source, u) is None,
                                           [p for h in COMMERCE_HOSTS.get(source, ()) for p in (h, "*." + h)])
                code, headers, body = page["status"], {}, page["html"].encode("utf-8")
                if page["url"] != url:
                    if LOGIN.search(urllib.parse.urlsplit(page["url"]).path) or self.denied(source, page["url"]):
                        raise _with_code(FetchBlocked("giris_gerekli", "Giriş veya doğrulama sayfasına yönlendirdi",
                                                      time.time() + BLOCK_WAIT), code)
                    url = page["url"]
            else:
                code, headers, body = self._request(url, accept)
            if code in (301, 302, 303, 307, 308):
                target = urllib.parse.urljoin(url, _header(headers, "location"))
                parts = urllib.parse.urlsplit(target)
                if LOGIN.search(parts.path) or CHALLENGE.search(target):
                    raise _with_code(FetchBlocked("giris_gerekli", "Giriş veya doğrulama sayfasına yönlendirdi",
                                                  time.time() + BLOCK_WAIT), code)
                reason = self.denied(source, target)
                if reason:
                    raise _with_code(FetchBlocked("engellendi", f"Yönlendirme reddedildi: {reason}",
                                                  time.time() + BLOCK_WAIT), code)
                url = target
                continue
            if code == 429 or (code == 503 and _header(headers, "retry-after")):
                raise _with_code(FetchBlocked("hiz_siniri", "Site hız sınırı bildirdi",
                                              time.time() + _retry_after(headers)), code)
            if code == 401:
                raise _with_code(FetchBlocked("giris_gerekli", "Site kimlik doğrulaması istiyor", time.time() + BLOCK_WAIT), code)
            if code in (403, 405, 406, 451):
                raise _with_code(FetchBlocked("engellendi", f"Site erişimi reddetti (HTTP {code})", time.time() + BLOCK_WAIT), code)
            if code != 200:
                raise _with_code(FetchBlocked("hata", f"HTTP {code}"), code)
            text = body[:200_000].decode("utf-8", "replace")
            # Uzun, gerçek bir ürün sayfasında 'captcha' betik adı geçebilir; kısa sayfa veya başlık ölçüttür.
            title = re.search(r"<title[^>]*>(.*?)</title>", text, re.S | re.I)
            if CHALLENGE.search(title.group(1) if title else "") or (len(body) < 30_000 and CHALLENGE.search(text)
                                                                      and "ld+json" not in text):
                raise _with_code(FetchBlocked("engellendi", "Robot doğrulaması istendi; aşılmaya çalışılmadı",
                                              time.time() + BLOCK_WAIT), code)
            self.book.record(source, "erisilebilir", "", code, ok=True)
            return {"url": url, "body": body, "headers": headers}
        raise FetchBlocked("hata", "Çok fazla yönlendirme")


def _with_code(exc: FetchBlocked, code: int) -> FetchBlocked:
    exc.code = code
    return exc


def _header(headers: dict, name: str) -> str:
    return next((v for k, v in headers.items() if k.lower() == name), "")


def _body(resp, limit: int) -> bytes:
    raw = resp.read(limit + 1)
    if len(raw) > limit:
        raise FetchBlocked("hata", "Yanıt boyut sınırını aşıyor")
    if (resp.headers.get("Content-Encoding") or "").lower() == "gzip":
        stream = zlib.decompressobj(16 + zlib.MAX_WBITS)
        raw = stream.decompress(raw, limit + 1)  # sıkıştırma bombasına karşı sınır
        if len(raw) > limit:
            raise FetchBlocked("hata", "Yanıt boyut sınırını aşıyor")
    return raw


def _retry_after(headers: dict) -> float:
    value = _header(headers, "retry-after")
    try:
        seconds = float(value)
    except ValueError:
        try:
            seconds = parsedate_to_datetime(value).timestamp() - time.time()
        except (TypeError, ValueError):
            seconds = 3600
    return max(60.0, min(seconds, 7 * 24 * 3600))
