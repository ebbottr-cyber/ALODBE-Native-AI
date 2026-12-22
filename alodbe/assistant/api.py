"""Günlük yaşam ve kendi kendine eğitim paneli API'si (/api/assistant/*)."""
from __future__ import annotations

import datetime as dt
from typing import Literal

from fastapi import APIRouter
from pydantic import BaseModel, Field

from . import turkish
from .daily import LIST_NAMES, learn_spelling, personal


class TextIn(BaseModel):
    text: str = Field(min_length=1, max_length=1500)


class ReminderIn(BaseModel):
    text: str = Field(min_length=1, max_length=300)
    due: dt.datetime
    repeat: Literal["gun", "hafta", "ay"] | None = None


class ItemIn(BaseModel):
    list: Literal["alisveris", "yapilacak"]
    text: str = Field(min_length=1, max_length=500)


class MoneyIn(BaseModel):
    kind: Literal["gider", "gelir"] = "gider"
    amount: float = Field(gt=0, lt=1e10)
    category: str = Field(default="diğer", max_length=40)
    note: str = Field(default="", max_length=200)
    day: dt.date | None = None


class SwitchIn(BaseModel):
    on: bool = Field(strict=True)


class StudyIn(BaseModel):
    count: int = Field(default=5, ge=1, le=20)


class SpellingIn(BaseModel):
    wrong: str = Field(min_length=2, max_length=40)
    right: str = Field(min_length=1, max_length=60)


def router(core, guarded) -> APIRouter:
    a = core.assistant
    d, study = a.daily, a.study
    r = APIRouter(prefix="/api/assistant")

    @r.get("/overview")
    def overview():
        return {"reminders": d.reminders(), "lists": [{"id": k, "name": turkish.capital(v), "items": d.items(k)} for k, v in LIST_NAMES.items()],
                "money": d.month(), "briefing": d.briefing(), "language": a.language_status(),
                "topics": [{k: x[k] for k in ("id", "title", "area", "source")} for x in a.knowledge.docs]}

    @r.get("/due")
    def due():
        return d.due()

    @r.post("/command")
    def command(body: TextIn):
        return guarded(a.answer, body.text) or {"status": "unknown", "text": "Bunu günlük komut olarak anlayamadım. Sohbet ekranından sorabilir veya “neler yapabilirsin?” yazabilirsiniz."}

    @r.post("/check-text")
    def check_text(body: TextIn):
        return {"text": turkish.report(body.text, personal(core.memory))}

    @r.post("/reminders")
    def add_reminder(body: ReminderIn):
        return guarded(d.add_reminder, body.text, body.due.replace(tzinfo=None), body.repeat)

    @r.post("/reminders/{rid}/{action}")
    def close_reminder(rid: int, action: Literal["done", "cancel"]):
        return guarded(d.close_reminder, rid, "tamam" if action == "done" else "iptal")

    @r.post("/items")
    def add_item(body: ItemIn):
        return {"added": guarded(d.add_items, body.list, [x for x in body.text.replace("\n", ",").split(",") if x.strip()])}

    @r.post("/items/{item_id}")
    def set_item(item_id: int, body: SwitchIn):
        guarded(d.set_item, item_id, body.on)
        return {"ok": True}

    @r.post("/money")
    def add_money(body: MoneyIn):
        return {"id": guarded(d.add_money, body.kind, body.amount, body.category, body.note, body.day)}

    @r.delete("/money/{money_id}")
    def delete_money(money_id: int):
        return guarded(d.delete_money, money_id)

    @r.post("/spelling")
    def add_spelling(body: SpellingIn):
        guarded(learn_spelling, core.memory, body.wrong, body.right)
        return {"ok": True}

    @r.delete("/spelling")
    def delete_spelling(wrong: str):
        core.memory.execute("DELETE FROM assistant_spelling WHERE wrong=?", (wrong,))
        return {"ok": True}

    @r.get("/study")
    def study_status():
        return study.status()

    @r.post("/study/start")
    def start(body: StudyIn):
        guarded(study.start, body.count)
        return study.status()

    @r.post("/study/stop")
    def stop():
        study.stop()
        return {"ok": True}

    @r.post("/study/enabled")
    def enabled(body: SwitchIn):
        study.enable(body.on)
        return {"enabled": study.enabled()}

    @r.post("/study/lessons/{lesson_id}")
    def lesson(lesson_id: int, body: SwitchIn):
        guarded(study.set_lesson, lesson_id, body.on)
        return {"ok": True}

    return r
