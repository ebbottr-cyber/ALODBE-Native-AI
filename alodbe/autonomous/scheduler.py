"""ALODBE Autonomous: zamanlanmış görevler.

Gece sınavları kendi panel ayarını kullanır. Günlük yedek her zaman çalışır. Otonom görevler (günlük gelişim raporu)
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
        self.night = None
        self.study = None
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
            if self.memory.expire_short_term():
                ran.append("short_term_expiry")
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
            engine = getattr(self.academy, "engine", None)
            if self.config.autonomous_enabled and engine is not None and engine.runtime_available() and \
                    engine.default_model() and self.due("last_improve", self.config.daily_report_hour, now):
                self.guardian.check_new_task()
                self.memory.set_maintenance("last_improve", str(time.time()))
                proposals = self.academy.propose_improvements(limit=2)
                self.memory.event("beceri", "kendi kendini geliştirme", {"oneri": len(proposals)})
                ran.append("self_improvement")

        except Exception as exc:  # Zamanlayıcı ana süreci düşürmemeli.
            log.warning("Zamanlanmış görev çalışmadı: %s", exc)
            self.memory.guardian_event("scheduler_error", str(exc))
        # Yedek veya öneri hatası sabah bildirimini engellemesin.
        try:
            if self.night and self.night.tick(now):
                ran.append("night_study")
        except Exception as exc:
            log.exception("Gece programı çalışmadı")
            self.memory.guardian_event("night_study_error", str(exc))
        try:
            if self.study and self.study.tick(now):
                ran.append("self_study")
        except Exception as exc:
            log.exception("Kendi kendine eğitim başlatılamadı")
            self.memory.guardian_event("self_study_error", str(exc))
        for name in ran:
            self.last_runs[name] = time.time()
        return ran

    def status(self) -> dict:
        return {"autonomous_enabled": self.config.autonomous_enabled,
                "jobs": [{"name": "backup", "always_on": True, "hour": self.config.backup_hour},
                         {"name": "daily_report", "always_on": False, "enabled": self.config.autonomous_enabled,
                          "hour": self.config.daily_report_hour},
                         {"name": "self_improvement", "always_on": False, "enabled": self.config.autonomous_enabled,
                          "hour": self.config.daily_report_hour, "note": "yalnızca taslak beceri önerir; onay gerekir"},
                         {"name": "short_term_expiry", "always_on": True}],
                "last_backup": self.memory.get_maintenance("last_backup"),
                "last_report": self.memory.get_maintenance("last_report")}
