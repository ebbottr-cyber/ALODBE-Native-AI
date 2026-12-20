"""ALODBE Autonomous: zamanlanmış görevler.

Bakım (günlük otomatik yedek) her zaman çalışır. Otonom görevler (günlük gelişim raporu)
yapılandırmada autonomous.enabled = true olmadıkça çalışmaz ve yalnızca yerleşik, güvenli
işleri yapar: ağ erişimi, dosya silme veya model dışı eylem içermez.
"""
from __future__ import annotations

import datetime as dt
import logging
import threading
import time

from ..backup import create_backup

log = logging.getLogger("alodbe.autonomous")


class Scheduler:
    def __init__(self, memory, config, academy, guardian):
        self.memory = memory
        self.config = config
        self.academy = academy
        self.guardian = guardian
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self.last_runs: dict[str, float] = {}

    def start(self):
        self._thread = threading.Thread(target=self._loop, name="alodbe-scheduler", daemon=True)
        self._thread.start()

    def stop(self):
        self._stop.set()

    def _loop(self):
        self.tick()
        while not self._stop.wait(60):
            self.tick()

    def due(self, key: str, hour: int, now: dt.datetime | None = None) -> bool:
        now = now or dt.datetime.now()
        last = float(self.memory.get_maintenance(key) or 0)
        if not last:  # İlk çalıştırma: bekleme yapılmaz.
            return True
        last_dt = dt.datetime.fromtimestamp(last)
        if now.date() > last_dt.date() and now.hour >= hour:
            return True
        return now.timestamp() - last > 36 * 3600  # Kaçırılan çalıştırma telafi edilir.

    def tick(self, now: dt.datetime | None = None) -> list[str]:
        ran = []
        try:
            if self.due("last_backup", self.config.backup_hour, now):
                self.guardian.check_new_task()
                path = create_backup(self.memory, self.config, "auto")
                log.info("Otomatik yedek: %s", path)
                ran.append("backup")
            if self.config.autonomous_enabled and self.due("last_report", self.config.daily_report_hour, now):
                self.guardian.check_new_task()
                self.academy.daily_report()
                self.memory.set_maintenance("last_report", str(time.time()))
                ran.append("daily_report")
        except Exception as exc:  # Zamanlayıcı ana süreci düşürmemeli.
            log.warning("Zamanlanmış görev çalışmadı: %s", exc)
            self.memory.guardian_event("scheduler_error", str(exc))
        for name in ran:
            self.last_runs[name] = time.time()
        return ran

    def status(self) -> dict:
        return {"autonomous_enabled": self.config.autonomous_enabled,
                "jobs": [{"name": "backup", "always_on": True, "hour": self.config.backup_hour},
                         {"name": "daily_report", "always_on": False, "enabled": self.config.autonomous_enabled,
                          "hour": self.config.daily_report_hour}],
                "last_backup": self.memory.get_maintenance("last_backup"),
                "last_report": self.memory.get_maintenance("last_report")}
