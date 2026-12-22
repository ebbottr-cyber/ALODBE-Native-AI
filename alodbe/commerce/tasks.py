"""Araştırma görev kuyruğu ve zamanlayıcı. Tek işçi; her görev küçük ve yeniden denenebilirdir.

RAM %85 veya CPU sınırı aşılırsa yeni görev başlamaz. Yeniden başlatmada yarım görev kuyruğa döner."""
from __future__ import annotations

import datetime as dt
import json
import logging
import threading
import time

import psutil

from ..guardian.guardian import Busy
from .fetcher import FetchBlocked
from .service import BY_ID, CATEGORIES
from .sources import SOURCES

log = logging.getLogger("alodbe.commerce")
FINAL = ("done", "failed", "cancelled", "skipped")
KINDS = ("fx", "trends", "search", "url", "image", "refresh", "analyze", "discover", "daily_report", "weekly_report", "learn", "research_report")
RETRY = (60, 600, 3600)


class Queue:
    def __init__(self, commerce):
        self.c = commerce
        self.store = commerce.store
        self.memory = commerce.store.memory
        self._stop, self._wake = threading.Event(), threading.Event()
        self._thread: threading.Thread | None = None
        self.blocked = ""
        self.current: int | None = None

    # -- kayıt -------------------------------------------------------------------------------------
    def add(self, kind: str, title: str, args: dict | None = None, priority: int = 5, created_by: str = "user",
            parent_id: int | None = None, dedup: str | None = None) -> int | None:
        if kind not in KINDS:
            raise ValueError("Bilinmeyen görev türü")
        args = args or {}
        dedup = dedup or f"{kind}:{json.dumps(args, sort_keys=True, ensure_ascii=False)}"
        with self.memory.transaction() as db:
            if db.execute("SELECT 1 FROM commerce_tasks WHERE dedup=? AND status IN ('queued','running','paused')", (dedup,)).fetchone():
                return None
            task_id = db.execute(
                "INSERT INTO commerce_tasks(kind, title, args, dedup, status, priority, parent_id, created_by, created_at) "
                "VALUES (?,?,?,?, 'queued', ?,?,?,?)", (kind, title[:200], json.dumps(args, ensure_ascii=False), dedup, priority,
                                                       parent_id, created_by, time.time())).lastrowid
        self._wake.set()
        return task_id

    def get(self, task_id: int) -> dict:
        row = self.memory.one("SELECT * FROM commerce_tasks WHERE id=?", (task_id,))
        if not row:
            raise KeyError("Görev bulunamadı")
        return row | {"args": json.loads(row["args"]), "result": json.loads(row["result"]) if row["result"] else None}

    def list(self, status: str = "", limit: int = 200) -> list[dict]:
        rows = self.memory.query("SELECT id FROM commerce_tasks " + ("WHERE status=? " if status else "") +
                                 "ORDER BY status NOT IN ('running','queued','paused'), id DESC LIMIT ?",
                                 ((status,) if status else ()) + (limit,))
        return [self.get(r["id"]) for r in rows]

    def _set(self, task_id: int, **fields):
        self.memory.execute(f"UPDATE commerce_tasks SET {', '.join(k + '=?' for k in fields)} WHERE id=?", (*fields.values(), task_id))

    def action(self, task_id: int, action: str) -> dict:
        task = self.get(task_id)
        moves = {"pause": (("queued",), "paused"), "resume": (("paused",), "queued"), "cancel": (("queued", "paused"), "cancelled"),
                 "retry": (("failed", "cancelled", "skipped"), "queued")}
        if action not in moves:
            raise ValueError("Bilinmeyen işlem")
        allowed, target = moves[action]
        # Alt görevler ana görevle birlikte duraklar, sürer veya iptal edilir.
        marks = ",".join("?" * len(allowed))
        with self.memory.transaction() as db:
            changed = db.execute(
                f"UPDATE commerce_tasks SET status=?, scheduled_at=0, finished_at=?, attempts=CASE WHEN ? THEN 0 ELSE attempts END "
                f"WHERE (id=? OR (parent_id=? AND ?!='retry')) AND status IN ({marks})",
                (target, time.time() if target == "cancelled" else None, action == "retry", task_id, task_id, action, *allowed)).rowcount
        if not changed:
            raise ValueError(f"'{task['status']}' durumundaki görevde bu işlem yapılamaz")
        self._wake.set()
        return self.get(task_id)

    @property
    def paused(self) -> bool:
        return bool(self.store.setting("paused", False))

    def set_paused(self, value: bool):
        self.store.set_setting("paused", bool(value))
        self._wake.set()

    @property
    def autonomous(self) -> bool:
        return bool(self.store.setting("autonomous", False))

    def recover(self):
        for row in self.memory.query("SELECT id, attempts, max_attempts FROM commerce_tasks WHERE status='running'"):
            if row["attempts"] >= row["max_attempts"]:
                self._set(row["id"], status="failed", error="yeniden başlatmada yarım kaldı", finished_at=time.time())
            else:
                self._set(row["id"], status="queued", error="yeniden başlatma sonrası devam")

    # -- yürütme ---------------------------------------------------------------------------------------
    def check_resources(self):
        self.c.guardian.check_new_task()
        cpu, limit = psutil.cpu_percent(interval=None), self.c.settings.get("cpu_limit_percent", 85)
        if cpu > limit:
            raise Busy(f"Sistem CPU %{cpu:.0f}; araştırma sınırı %{limit}")

    def run_next(self) -> int | None:
        if self.paused:
            return None
        task = self.memory.one("SELECT id FROM commerce_tasks WHERE status='queued' AND scheduled_at<=? ORDER BY priority, id LIMIT 1",
                               (time.time(),))
        if not task:
            return None
        try:
            self.check_resources()
        except Busy as exc:
            self.blocked = str(exc)
            return None
        self.blocked = ""
        self.run(task["id"])
        return task["id"]

    def run(self, task_id: int) -> dict:
        task = self.get(task_id)
        attempts = task["attempts"] + 1
        self._set(task_id, status="running", started_at=time.time(), attempts=attempts)
        self.current = task_id
        try:
            result = self.execute(task)
            self._set(task_id, status="done", result=json.dumps(result, ensure_ascii=False, default=str)[:20000], error=None,
                      finished_at=time.time())
        except FetchBlocked as exc:
            if exc.status == "hiz_siniri" and exc.retry_at and exc.retry_at - time.time() < 26 * 3600:
                # Hız sınırı hata sayılmaz: aynı deneme hakkıyla ertelenir.
                self._set(task_id, status="queued", attempts=attempts - 1, scheduled_at=exc.retry_at + 0.5, error=str(exc))
            elif exc.status == "hata" and attempts < task["max_attempts"]:
                self._set(task_id, status="queued", scheduled_at=time.time() + RETRY[min(attempts - 1, 2)], error=str(exc))
            else:  # izin yok, robots, engel, giriş: yeniden denemek doğru değil
                self._set(task_id, status="failed" if exc.status == "hata" else "skipped", error=str(exc), finished_at=time.time())
                self.store.log(task["kind"], f"{task['title']}: {exc}", "uyari")
        except Busy as exc:
            self._set(task_id, status="queued", attempts=attempts - 1, scheduled_at=time.time() + 120, error=str(exc))
        except (ValueError, KeyError) as exc:  # veri hatası: yeniden denemek sonucu değiştirmez
            self._set(task_id, status="failed", error=str(exc)[:500], finished_at=time.time())
            self.store.log(task["kind"], f"{task['title']}: {exc}", "hata")
        except Exception as exc:  # İşçi hiçbir görev yüzünden durmaz.
            log.exception("E-ticaret görevi #%s", task_id)
            retry = attempts < task["max_attempts"]
            self._set(task_id, status="queued" if retry else "failed", error=str(exc)[:500], finished_at=None if retry else time.time(),
                      scheduled_at=time.time() + RETRY[min(attempts - 1, 2)])
            self.store.log(task["kind"], f"{task['title']}: {exc}", "hata")
        finally:
            self.current = None
        self._finish_parent(task)
        return self.get(task_id)

    def _finish_parent(self, task: dict):
        """Bir araştırmanın bütün alt görevleri bitince kaynaklı sonuç raporu kuyruğa girer."""
        if task["kind"] != "search" or not task["parent_id"]:
            return
        parent = self.get(task["parent_id"])
        left = self.memory.one("SELECT count(*) AS n FROM commerce_tasks WHERE parent_id=? AND status IN ('queued','running','paused')",
                               (parent["id"],))["n"]
        if parent["kind"] == "discover" and not left:
            self.add("research_report", f"Araştırma raporu: {parent['title']}", {"parent": parent["id"], "query": parent["args"].get("query")},
                     4, "plan", dedup=f"research_report:{parent['id']}")

    def execute(self, task: dict) -> dict:
        kind, a, h = task["kind"], task["args"], self.c.hunters
        if kind == "fx":
            return h.update_fx()
        if kind == "trends":
            return h.update_trends()
        if kind == "search":
            result = h.search(a["source"], a["keyword"], a.get("category", ""))
            for pid in result["products"][:60]:
                self.store.analyze(pid)
            self.add("analyze", "Değişen ürünleri yeniden hesapla", priority=7, created_by="system")
            return result
        if kind == "url":
            result = h.fetch_url(a["url"], a.get("product_id"))
            for pid in result["products"]:
                self.store.analyze(pid)
            return result
        if kind == "image":
            return h.fetch_image(a["offer_id"])
        if kind == "analyze":
            return {"analyzed": self.store.reanalyze_stale()}
        if kind == "discover":
            return self.discover(a["categories"], task["id"], a.get("keywords"), a.get("source"))
        if kind == "refresh":
            return self.refresh(a.get("limit", 10), task["id"])
        if kind == "research_report":
            return self.c.reports.research(a["parent"], a.get("query") or {})
        if kind == "daily_report":
            return self.c.reports.daily()
        if kind == "weekly_report":
            return self.c.reports.weekly()
        if kind == "learn":
            r = self.c.learning.learn()
            return {"drafts": len(r["drafts"]), "errors": r["errors"]["n"]}
        raise ValueError("Bilinmeyen görev")

    def discover(self, categories: list[str], parent: int, keywords: list[str] | None = None, source: str | None = None) -> dict:
        """Product Hunter: kategori başlıklarını kaynak başına küçük arama görevlerine böler."""
        from .hunters import category_keywords
        sources = self.store.book.usable("cn") + self.store.book.usable("tr")
        if source:  # yalnızca istenen kaynak + karşı pazar (fiyat karşılaştırması için)
            sources = [s for s in sources if s.id == source or s.side != SOURCES[source].side]
        if not sources:
            raise FetchBlocked("izin_yok", "Arama için izin verilmiş kaynak yok (Commerce AI > Veri kaynakları)")
        if not self.c.fetcher.enabled:
            raise FetchBlocked("izin_yok", "E-ticaret araştırma erişimi yapılandırmada kapalı ([commerce] network = false)")
        added = 0
        for i, category in enumerate(categories):
            for keyword in keywords or category_keywords(category):
                for s in sources:
                    if self.c.hunters.query_text(s.id, keyword) is None:
                        continue
                    added += bool(self.add("search", f"{s.name}: {keyword}", {"source": s.id, "keyword": keyword, "category": category},
                                           priority=5 + min(i, 3), created_by="plan", parent_id=parent))
        self.store.log("Product Hunter", f"{len(categories)} kategori, {added} arama görevi")
        return {"subtasks": added, "sources": [s.id for s in sources]}

    def refresh(self, limit: int, parent: int) -> dict:
        """En değerli ürünlerin en eski aramalarını yeniler (fiyat, yorum ve rakip geçmişi)."""
        rows = self.memory.query(
            "SELECT o.source, o.keyword, min(o.category) AS category, max(o.last_seen) AS seen FROM commerce_offers o "
            "WHERE o.keyword!='' AND o.keyword IN (SELECT keyword FROM commerce_products WHERE status IN ('favori','aday','basarili') "
            "AND score IS NOT NULL ORDER BY status='favori' DESC, score DESC LIMIT 100) GROUP BY o.source, o.keyword "
            "HAVING seen<? ORDER BY seen LIMIT ?", (time.time() - 20 * 3600, limit))
        usable = {s.id for s in self.store.book.usable()}
        n = sum(bool(self.add("search", f"Yenile {SOURCES[r['source']].name}: {r['keyword']}",
                              {"source": r["source"], "keyword": r["keyword"], "category": r["category"]}, 6, "plan", parent))
                for r in rows if r["source"] in usable)
        # Güçlü adayların görselleri (panel küçük resmi ve görsel eşleştirme).
        for r in self.memory.query("SELECT o.id, o.source FROM commerce_offers o JOIN commerce_products p ON p.id=o.product_id WHERE o.image_hash IS NULL "
                                   "AND o.image_url IS NOT NULL AND p.score>=40 ORDER BY p.score DESC LIMIT 10"):
            if r["source"] in usable:
                self.add("image", f"Görsel #{r['id']}", {"offer_id": r["id"]}, 8, "plan", parent)
        return {"subtasks": n}

    # -- zamanlama -----------------------------------------------------------------------------------------
    def due(self, key: str, seconds: float, now: dt.datetime, hour: int | None = None) -> bool:
        last = self.store.setting("last." + key, 0)
        if hour is None:
            return now.timestamp() - last >= seconds
        slot = now.replace(hour=hour, minute=0, second=0, microsecond=0)
        if slot > now:
            slot -= dt.timedelta(days=1)
        # Kapalı kalınan saatteki iş, açılınca bir kez telafi edilir.
        return last < slot.timestamp() and slot.timestamp() - last >= seconds - 86400

    def tick(self, now: dt.datetime | None = None) -> list[str]:
        if not self.autonomous or self.paused:
            return []
        now, added = now or dt.datetime.now(), []
        consent = {r["id"] for r in self.memory.query("SELECT id FROM commerce_sources WHERE consent=1")} if self.c.fetcher.enabled else set()
        searchable = self.c.fetcher.enabled and bool(self.store.book.usable())
        hour = self.c.settings.get("daily_hour", 7)

        def plan(key, ok, seconds, kind, title, args=None, at=None, priority=5):
            if ok and self.due(key, seconds, now, at):
                self.store.set_setting("last." + key, now.timestamp())
                if self.add(kind, title, args, priority, "schedule"):
                    added.append(key)

        plan("fx", "tcmb" in consent, 3600, "fx", "Saatlik kur güncelleme", priority=2)
        plan("trends", "google_trends" in consent, 6 * 3600, "trends", "Trend güncelleme", priority=3)
        plan("refresh", searchable, 3600, "refresh", "Saatlik fiyat ve rakip yenileme", {"limit": 10}, priority=4)
        if searchable and self.due("discover", 86400, now, (hour - 5) % 24):
            # Her gün 4 kategori: 20 kategori 5 günde bir döner.
            start = self.store.setting("category_index", 0)
            picks = [CATEGORIES[(start + i) % len(CATEGORIES)]["id"] for i in range(4)]
            self.store.set_setting("category_index", (start + 4) % len(CATEGORIES))
            plan("discover", True, 86400, "discover", "Günlük keşif: " + ", ".join(BY_ID[c]["name"] for c in picks), {"categories": picks},
                 (hour - 5) % 24)
        plan("daily", True, 86400, "daily_report", "Günlük TOP 100 raporu", {"day": now.date().isoformat()}, hour, 3)
        if now.weekday() == 0 or now.timestamp() - self.store.setting("last.weekly", 0) > 8 * 86400:
            plan("weekly", True, 86400, "weekly_report", "Haftalık kategori analizi", {"day": now.date().isoformat()}, hour, 6)
            plan("learn", True, 86400, "learn", "Haftalık öğrenme değerlendirmesi", {"day": now.date().isoformat()}, hour, 6)
        return added

    def start(self):
        self.recover()
        psutil.cpu_percent(interval=None)
        self._thread = threading.Thread(target=self._loop, name="alodbe-commerce", daemon=True)
        self._thread.start()

    def stop(self):
        self._stop.set()
        self._wake.set()
        if self._thread:
            self._thread.join(5)

    def _loop(self):
        while not self._stop.is_set():
            ran = None
            try:
                self.tick()
                ran = self.run_next()
            except Exception:
                if self._stop.is_set():
                    return
                log.exception("E-ticaret işçisi")
            if ran is None:
                self._wake.wait(5)
                self._wake.clear()

    def status(self) -> dict:
        counts = {r["status"]: r["n"] for r in self.memory.query("SELECT status, count(*) AS n FROM commerce_tasks GROUP BY status")}
        nxt = self.memory.one("SELECT min(scheduled_at) AS t FROM commerce_tasks WHERE status='queued'")["t"]
        return {"counts": counts, "current": self.current, "paused": self.paused, "autonomous": self.autonomous,
                "blocked_reason": self.blocked or None, "worker_alive": bool(self._thread and self._thread.is_alive()),
                "next_at": nxt or None}
