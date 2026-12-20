"""Karakter durumları: animasyonlar gerçek görev durumlarına bağlıdır.

Durumlar veritabanında (agent_state) tutulur; panel bunları okuyup 3D karakterleri hareket ettirir.
- talking: karakter bir sohbete cevap üretiyor
- thinking: görev planlıyor / toplantı özeti çıkarıyor
- working: görev adımı yürütüyor
- learning: Akademi'de bilgi işliyor veya beceri testi yapıyor
- meeting: toplantıda
- celebrating: görevi başarıyla bitirdi (kısa süreli)
- idle / resting: boşta; uzun süre boşta kalan karakter dinlenme alanına gider
"""
from __future__ import annotations

import time
from contextlib import contextmanager

from .registry import EMPLOYEES

STATES = ("idle", "talking", "thinking", "working", "learning", "meeting", "celebrating", "resting", "waiting")
ROOM_FOR_STATE = {"meeting": "toplanti", "learning": "akademi", "resting": "dinlenme"}
CELEBRATE_SECONDS = 20
REST_AFTER_SECONDS = 15 * 60


class StateTracker:
    def __init__(self, memory, office):
        self.memory = memory
        self.office = office

    def home(self, employee: str) -> str:
        return self.office.get(employee).room

    def set(self, employee: str, state: str, detail: str = "", job_id: int | None = None):
        if state not in STATES:
            raise ValueError(f"Bilinmeyen durum: {state}")
        employee = self.office.resolve(employee)
        room = ROOM_FOR_STATE.get(state, self.home(employee))
        self.memory.set_state(employee, state, room, detail, job_id)

    @contextmanager
    def activity(self, employees, state: str, detail: str = "", job_id: int | None = None, after: str = "idle"):
        employees = [employees] if isinstance(employees, str) else list(employees)
        for e in employees:
            self.set(e, state, detail, job_id)
        try:
            yield
        finally:
            for e in employees:
                self.set(e, after, "" if after == "idle" else detail, job_id if after != "idle" else None)

    def snapshot(self) -> list[dict]:
        rows, now = self.memory.states(), time.time()
        result = []
        for e in EMPLOYEES:
            row = rows.get(e.id) or {"state": "idle", "room": e.room, "detail": "", "job_id": None, "updated_at": None}
            state, room = row["state"], row["room"] or e.room
            age = now - row["updated_at"] if row.get("updated_at") else None
            if state == "celebrating" and age is not None and age > CELEBRATE_SECONDS:
                state, room = "idle", e.room
            if state == "idle" and age is not None and age > REST_AFTER_SECONDS:
                state, room = "resting", ROOM_FOR_STATE["resting"]
            result.append({"employee": e.id, "name": e.name, "state": state, "room": room, "home": e.room,
                           "detail": row.get("detail") or "", "job_id": row.get("job_id"),
                           "since": row.get("updated_at")})
        return result
