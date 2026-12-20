"""ALODBE Guardian: izinler, onaylar ve kaynak denetimi."""
from __future__ import annotations

import hashlib
import json
import os
import threading
import time
from contextlib import contextmanager
from pathlib import Path

import psutil

from ..memory.store import Memory, now
from .jobobject import JobLimit
from .rules import RULES, Action, Decision, decide

RULES_FILE = Path(__file__).with_name("rules.py")
GB = 1024 ** 3


class Busy(RuntimeError):
    """Kaynak veya çıkarım kilidi nedeniyle görev başlatılamadı."""


def rules_digest() -> str:
    return hashlib.sha256(RULES_FILE.read_bytes()).hexdigest()


class Guardian:
    def __init__(self, memory: Memory, ram_budget_bytes: int, system_ram_limit_percent: float,
                 internet_enabled: bool, expected_rules_digest: str | None = None):
        self.memory = memory
        self.ram_budget_bytes = int(ram_budget_bytes)
        self.system_ram_limit_percent = float(system_ram_limit_percent)
        self.internet_enabled = internet_enabled
        self.job = JobLimit()
        self._inference = threading.Lock()
        self._model = threading.Lock()
        self.digest = rules_digest()
        if expected_rules_digest and expected_rules_digest != self.digest:
            raise RuntimeError("Güvenlik kuralları dosyası değiştirilmiş (rules.py özeti uyuşmuyor); "
                               "ALODBE başlatılmadı")

    # -- izinler -------------------------------------------------------------------
    def decide(self, action: Action) -> Decision:
        result = decide(action, self.internet_enabled)
        if result is not Decision.ALLOW:
            self.memory.guardian_event(result.value, action.value)
        return result

    def request_approval(self, action: Action, tool: str, arguments: dict, reason: str) -> int:
        return self.memory.execute(
            "INSERT INTO approvals(action, tool, arguments, reason, status, created_at) "
            "VALUES (?,?,?,?, 'pending', ?)",
            (action.value, tool, json.dumps(arguments, ensure_ascii=False), reason[:500], now()))

    def approvals(self, status: str | None = None) -> list[dict]:
        if status:
            return self.memory.query("SELECT * FROM approvals WHERE status=? ORDER BY id DESC", (status,))
        return self.memory.query("SELECT * FROM approvals ORDER BY id DESC LIMIT 100")

    def decide_approval(self, approval_id: int, approve: bool) -> dict:
        with self.memory.transaction() as db:
            row = db.execute("SELECT * FROM approvals WHERE id=?", (approval_id,)).fetchone()
            if row is None:
                raise KeyError("Onay kaydı bulunamadı")
            if row["status"] != "pending":
                raise ValueError(f"Onay kaydı zaten '{row['status']}' durumunda")
            status = "approved" if approve else "denied"
            db.execute("UPDATE approvals SET status=?, decided_at=? WHERE id=?", (status, now(), approval_id))
        self.memory.guardian_event("approval_" + status, f"#{approval_id} {row['tool']}")
        return dict(row) | {"status": status}

    def claim_approved(self, approval_id: int) -> dict:
        """Onaylanmış bir işlemi tek seferlik kullanım için kilitler."""
        with self.memory.transaction() as db:
            row = db.execute("SELECT * FROM approvals WHERE id=?", (approval_id,)).fetchone()
            if row is None or row["status"] != "approved":
                raise PermissionError("Bu işlem onaylanmamış veya zaten kullanılmış")
            db.execute("UPDATE approvals SET status='executed' WHERE id=?", (approval_id,))
        return dict(row)

    def finish_approved(self, approval_id: int, ok: bool, result: str):
        self.memory.execute("UPDATE approvals SET status=?, result=? WHERE id=?",
                            ("executed" if ok else "failed", result[:2000], approval_id))

    # -- kaynaklar -----------------------------------------------------------------
    def apply_job_limit(self) -> bool:
        return self.job.apply(self.ram_budget_bytes)

    @staticmethod
    def process_tree() -> list[psutil.Process]:
        me = psutil.Process(os.getpid())
        try:
            return [me] + me.children(recursive=True)
        except psutil.Error:
            return [me]

    def usage_bytes(self) -> int:
        total = 0
        for proc in self.process_tree():
            try:
                info = proc.memory_info()
                total += max(info.rss, getattr(info, "private", 0))
            except psutil.Error:
                continue
        return total

    def resources(self) -> dict:
        vm = psutil.virtual_memory()
        used = self.usage_bytes()
        return {
            "system_ram_percent": vm.percent, "system_ram_total": vm.total, "system_ram_available": vm.available,
            "system_ram_limit_percent": self.system_ram_limit_percent,
            "alodbe_ram_bytes": used, "alodbe_ram_budget_bytes": self.ram_budget_bytes,
            "within_budget": used <= self.ram_budget_bytes,
            "system_ok": vm.percent < self.system_ram_limit_percent,
            "cpu_percent": psutil.cpu_percent(interval=None), "logical_cpus": psutil.cpu_count(),
            "job_object": self.job.status(),
        }

    def check_new_task(self):
        vm = psutil.virtual_memory()
        if vm.percent >= self.system_ram_limit_percent:
            self.memory.guardian_event("ram_block", f"Sistem RAM %{vm.percent:.0f}")
            raise Busy(f"Sistem RAM kullanımı %{vm.percent:.0f}; %{self.system_ram_limit_percent:.0f} "
                       "sınırı aşıldığı için yeni görev başlatılmadı")
        if self.usage_bytes() > self.ram_budget_bytes:
            self.memory.guardian_event("budget_block", "ALODBE RAM bütçesi aşıldı")
            raise Busy("ALODBE RAM bütçesi aşıldı; yeni görev başlatılmadı")

    def check_model_load(self, estimate_bytes: int):
        self.check_new_task()
        current = self.usage_bytes()
        if current + estimate_bytes > self.ram_budget_bytes:
            raise Busy(f"Model için tahmini {estimate_bytes / GB:.1f} GB gerekiyor; ALODBE bütçesi "
                       f"{self.ram_budget_bytes / GB:.0f} GB (kullanılan {current / GB:.1f} GB)")
        vm = psutil.virtual_memory()
        projected = 100.0 * (vm.total - vm.available + estimate_bytes) / vm.total
        if projected >= self.system_ram_limit_percent:
            raise Busy(f"Model yüklenirse sistem RAM'i yaklaşık %{projected:.0f} olur; "
                       f"sınır %{self.system_ram_limit_percent:.0f}")

    @contextmanager
    def inference_slot(self, wait_seconds: float = 120.0):
        """Aynı anda tek çıkarım: kilit beklenir, süre dolarsa Busy."""
        self.check_new_task()
        if not self._inference.acquire(timeout=wait_seconds):
            raise Busy("Başka bir çıkarım sürüyor; lütfen biraz sonra tekrar deneyin")
        try:
            yield
        finally:
            self._inference.release()

    def try_hold_inference(self) -> bool:
        return self._inference.acquire(blocking=False)

    def release_inference(self):
        self._inference.release()

    @contextmanager
    def model_slot(self, wait_seconds: float = 600.0):
        if not self._model.acquire(timeout=wait_seconds):
            raise Busy("Model yükleme/boşaltma işlemi sürüyor")
        try:
            yield
        finally:
            self._model.release()

    def status(self) -> dict:
        return {
            "rules": list(RULES), "rules_sha256": self.digest, "internet_enabled": self.internet_enabled,
            "resources": self.resources(), "pending_approvals": len(self.approvals("pending")),
            "recent_events": self.memory.guardian_events(20), "checked_at": time.time(),
        }
