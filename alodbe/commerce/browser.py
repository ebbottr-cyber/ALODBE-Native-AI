"""İsteğe bağlı sayfa işleme (Playwright + Chromium). Kurulu değilse veya kapalıysa kullanılmaz.

Tarayıcı kendini gizlemez, oturum saklamaz ve izinli alan adları dışına istek yapmaz."""
from __future__ import annotations

import importlib.util
import os
from pathlib import Path


class Browser:
    def __init__(self, enabled: bool, runtime: Path, guardian=None, executable: str | None = None):
        self.enabled = enabled
        self.runtime = runtime
        self.guardian = guardian
        self.executable = executable

    def available(self) -> bool:
        return self.enabled and importlib.util.find_spec("playwright") is not None and \
            (bool(self.executable) or self.runtime.is_dir())

    def render(self, url: str, permitted, hosts=()) -> dict:
        from playwright.sync_api import Error, sync_playwright
        from .fetcher import USER_AGENT, FetchBlocked
        if self.guardian:
            self.guardian.check_new_task()
        os.environ.setdefault("PLAYWRIGHT_BROWSERS_PATH", str(self.runtime))

        # route() sunucu yönlendirmelerini görmez; bu yüzden izinli alan adları dışındaki her şey ad çözümünde de kapatılır.
        rules = "--host-resolver-rules=" + ", ".join(["MAP * ~NOTFOUND", *(f"EXCLUDE {h}" for h in hosts)])

        def route(r):
            request = r.request
            if request.method != "GET" or request.resource_type in ("image", "media", "font") or not permitted(request.url):
                r.abort()
            else:
                r.continue_()
        try:
            with sync_playwright() as p:
                browser = p.chromium.launch(executable_path=self.executable, headless=True,
                                            args=["--disable-gpu", "--renderer-process-limit=1", rules])
                try:
                    context = browser.new_context(user_agent=USER_AGENT, locale="tr-TR", accept_downloads=False,
                                                  service_workers="block")
                    context.route("**/*", route)
                    page = context.new_page()
                    response = page.goto(url, wait_until="domcontentloaded", timeout=45_000)
                    page.wait_for_timeout(2500)
                    return {"status": response.status if response else 0, "url": page.url,
                            "html": page.content()[:4_000_000]}
                finally:
                    browser.close()
        except Error as exc:
            raise FetchBlocked("hata", f"Tarayıcı hatası: {str(exc).splitlines()[0][:200]}") from exc
