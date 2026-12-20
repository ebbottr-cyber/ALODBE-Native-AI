"""Toplantılar: BERFİN düzenler, katılımcılar ortak modeli sırayla kullanarak görüş bildirir,
ALODBE-EMRE kararı ve aksiyonları özetler. Karakterler toplantı salonuna gider (state: meeting)."""
from __future__ import annotations

import json
import logging
import threading
import time

from ..guardian.guardian import Busy
from ..intelligence.engine import EngineError

log = logging.getLogger("alodbe.meetings")


class MeetingManager:
    def __init__(self, memory, engine, office, states):
        self.memory = memory
        self.engine = engine
        self.office = office
        self.states = states
        self._lock = threading.Lock()

    def create(self, topic: str, participants: list[str], organizer: str = "berfin") -> dict:
        topic = (topic or "").strip()
        if not topic:
            raise ValueError("Toplantı konusu gerekli")
        people = []
        for p in participants or []:
            pid = self.office.resolve(p)
            if pid not in people and pid != "emre":
                people.append(pid)
        if not people:
            raise ValueError("En az bir katılımcı seçin")
        if len(people) > 6:
            raise ValueError("Bir toplantıda en fazla 6 uzman olabilir")
        organizer = self.office.resolve(organizer)
        if not self.office.is_manager(organizer):
            raise PermissionError("Toplantıyı yalnızca ALODBE-EMRE veya BERFİN düzenleyebilir")
        meeting_id = self.memory.execute(
            "INSERT INTO meetings(topic, organizer, participants, status, created_at) VALUES (?,?,?, 'planned', ?)",
            (topic[:500], organizer, json.dumps(people), time.time()))
        return self.meeting(meeting_id)

    def meeting(self, meeting_id: int) -> dict:
        row = self.memory.one("SELECT * FROM meetings WHERE id=?", (meeting_id,))
        if not row:
            raise KeyError("Toplantı bulunamadı")
        row["participants"] = json.loads(row["participants"])
        row["messages"] = self.memory.query("SELECT * FROM meeting_messages WHERE meeting_id=? ORDER BY id", (meeting_id,))
        return row

    def meetings(self, limit: int = 50) -> list[dict]:
        rows = self.memory.query("SELECT * FROM meetings ORDER BY id DESC LIMIT ?", (limit,))
        for row in rows:
            row["participants"] = json.loads(row["participants"])
        return rows

    def start(self, meeting_id: int) -> dict:
        meeting = self.meeting(meeting_id)
        if meeting["status"] != "planned":
            raise ValueError("Toplantı zaten başlatılmış")
        if not (self.engine.runtime_available() and self.engine.default_model()):
            raise RuntimeError("Toplantı için kurulu bir dil modeli gerekir")
        threading.Thread(target=self.hold, args=(meeting_id,), daemon=True, name=f"alodbe-meeting-{meeting_id}").start()
        return self.meeting(meeting_id)

    def hold(self, meeting_id: int) -> dict:
        """Toplantıyı yürütür (eşzamanlı yalnızca bir toplantı)."""
        with self._lock:
            meeting = self.meeting(meeting_id)
            everyone = ["emre", meeting["organizer"]] + meeting["participants"]
            everyone = list(dict.fromkeys(everyone))
            self.memory.execute("UPDATE meetings SET status='running' WHERE id=?", (meeting_id,))
            for who in everyone:
                self.states.set(who, "meeting", meeting["topic"][:80])
            try:
                notes = []
                for who in meeting["participants"]:
                    self.states.set(who, "talking", meeting["topic"][:80])
                    text = self.engine.chat([
                        {"role": "system", "content": self.office.prompt(who)},
                        {"role": "user", "content": f"Toplantı konusu: {meeting['topic']}\nÖnceki görüşler:\n"
                                                    f"{chr(10).join(notes) or '-'}\nUzmanlık alanından 2-3 cümlelik "
                                                    "somut görüşünü yaz."}],
                        max_tokens=200, temperature=0.5)["text"]
                    self.memory.execute("INSERT INTO meeting_messages(meeting_id, employee, content, created_at) "
                                        "VALUES (?,?,?,?)", (meeting_id, who, text, time.time()))
                    notes.append(f"{self.office.get(who).name}: {text[:400]}")
                    self.states.set(who, "meeting", meeting["topic"][:80])
                self.states.set("emre", "thinking", "Toplantı kararı")
                summary = self.engine.chat([
                    {"role": "system", "content": self.office.prompt("emre")},
                    {"role": "user", "content": f"Toplantı konusu: {meeting['topic']}\nGörüşler:\n{chr(10).join(notes)}\n"
                                                "Kararı ve en fazla 3 aksiyon maddesini (sorumlu uzmanla) kısaca yaz."}],
                    max_tokens=300, temperature=0.3)["text"]
                self.memory.execute("INSERT INTO meeting_messages(meeting_id, employee, content, created_at) VALUES (?,?,?,?)",
                                    (meeting_id, "emre", summary, time.time()))
                self.memory.execute("UPDATE meetings SET status='done', summary=?, finished_at=? WHERE id=?",
                                    (summary, time.time(), meeting_id))
                self.memory.event("degerlendirme", "toplantı", {"toplanti": meeting_id, "katilimci": len(everyone)})
                for who in everyone:
                    self.states.set(who, "celebrating", "Toplantı tamamlandı")
            except (EngineError, Busy, RuntimeError) as exc:
                self.memory.execute("UPDATE meetings SET status='failed', error=?, finished_at=? WHERE id=?",
                                    (str(exc)[:500], time.time(), meeting_id))
                for who in everyone:
                    self.states.set(who, "idle")
            return self.meeting(meeting_id)
