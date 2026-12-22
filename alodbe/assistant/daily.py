"""Günlük yaşam araçları: hatırlatıcı, listeler, harcama, tarih, ölçü ve yüzde hesabı.

Komutlar belirlenimli çözülür; model tarih veya tutar uydurmaz. Emin olunmayan mesaj normal sohbete kalır."""
from __future__ import annotations

import datetime as dt
import re
import time

from ..academy.training import tr_fold
from . import turkish as tr

DAYS = ["pazartesi", "salı", "çarşamba", "perşembe", "cuma", "cumartesi", "pazar"]
MONTHS = ["ocak", "şubat", "mart", "nisan", "mayıs", "haziran", "temmuz", "ağustos", "eylül", "ekim", "kasım", "aralık"]
FDAYS, FMONTHS = [tr_fold(d) for d in DAYS], [tr_fold(m) for m in MONTHS]
WORDS = {"bir": 1, "iki": 2, "uc": 3, "dort": 4, "bes": 5, "alti": 6, "yedi": 7, "sekiz": 8, "dokuz": 9, "on": 10, "on bir": 11, "on iki": 12}
_W = "|".join(sorted((w.replace(" ", r"\s*") for w in WORDS), key=len, reverse=True))
HOLIDAYS = {"yilbasi": (1, 1, "Yılbaşı"), "sevgililer gunu": (2, 14, "Sevgililer Günü"), "kadinlar gunu": (3, 8, "Dünya Kadınlar Günü"),
            "23 nisan": (4, 23, "23 Nisan"), "19 mayis": (5, 19, "19 Mayıs"), "15 temmuz": (7, 15, "15 Temmuz"), "30 agustos": (8, 30, "30 Ağustos"),
            "cumhuriyet bayrami": (10, 29, "29 Ekim Cumhuriyet Bayramı"), "29 ekim": (10, 29, "29 Ekim Cumhuriyet Bayramı"), "10 kasim": (11, 10, "10 Kasım"),
            "ogretmenler gunu": (11, 24, "Öğretmenler Günü")}
CATEGORIES = {"market": r"market|bakkal|manav|kasap|gida|pazar", "yemek": r"yemek|kahve|restoran|lokanta|kafe|doner|pizza", "ulaşım": r"benzin|mazot|taksi|otobus|metro|yol|ulasim|otopark|bilet",
              "fatura": r"fatura|elektrik|\bsu\b|dogal ?gaz|internet|telefon|aidat", "kira": r"kira", "sağlık": r"eczane|ilac|doktor|hastane|dis\b|saglik",
              "giyim": r"giyim|ayakkabi|elbise|kiyafet|pantolon", "çocuk": r"cocuk|bebek|okul|kres|oyuncak", "eğlence": r"sinema|eglence|oyun|konser|netflix|spotify", "ev": r"mobilya|temizlik|tamir|\bev"}
VOLUME = {"su bardagi": 200, "cay bardagi": 100, "kahve fincani": 75, "yemek kasigi": 15, "corba kasigi": 15, "tatli kasigi": 10, "cay kasigi": 5, "ml": 1, "mililitre": 1, "cl": 10, "litre": 1000, "lt": 1000}
# Bir su bardağının (200 ml) yaklaşık gramı
WEIGHT = {"un": 110, "seker": 180, "toz seker": 180, "pirinc": 180, "bulgur": 170, "tuz": 240, "sivi yag": 180, "yag": 180, "sut": 205, "su": 200, "yogurt": 210, "irmik": 160, "kakao": 90, "nisasta": 120, "bal": 280}
UNITS = {"km": ("u", 1000), "kilometre": ("u", 1000), "m": ("u", 1), "metre": ("u", 1), "cm": ("u", .01), "santim": ("u", .01), "santimetre": ("u", .01), "mm": ("u", .001), "inc": ("u", .0254), "inch": ("u", .0254),
         "mil": ("u", 1609.344), "feet": ("u", .3048), "ayak": ("u", .3048), "yard": ("u", .9144), "kg": ("k", 1000), "kilo": ("k", 1000), "kilogram": ("k", 1000), "gram": ("k", 1), "gr": ("k", 1), "g": ("k", 1),
         "ton": ("k", 1e6), "pound": ("k", 453.59237), "libre": ("k", 453.59237), "ons": ("k", 28.349523), "metrekare": ("a", 1), "m2": ("a", 1), "donum": ("a", 1000), "hektar": ("a", 10000)}
LIST_NAMES = {"alisveris": "alışveriş listesi", "yapilacak": "yapılacaklar listesi"}
NUM = r"\d[\d.]*(?:,\d+)?"


def num(raw: str) -> float:
    raw = raw.strip(".,")
    if re.fullmatch(r"\d{1,3}(?:\.\d{3})+(?:,\d+)?", raw):
        raw = raw.replace(".", "")
    return float(raw.replace(",", "."))


def show(value: float, digits: int = 2) -> str:
    text = f"{value:,.{digits}f}".replace(",", " ").replace(".", ",").replace(" ", ".")
    return text.rstrip("0").rstrip(",") if "," in text else text


def day_text(d: dt.date, today: dt.date | None = None) -> str:
    base = f"{d.day} {tr.capital(MONTHS[d.month - 1])} {d.year} {tr.capital(DAYS[d.weekday()])}"
    delta = (d - today).days if today else None
    return base + {0: " (bugün)", 1: " (yarın)", -1: " (dün)"}.get(delta, "")


def _nth_sunday(year: int, month: int, n: int) -> dt.date:
    first = dt.date(year, month, 1)
    return first + dt.timedelta(days=(6 - first.weekday()) % 7 + 7 * (n - 1))


def find_date(t: str, today: dt.date) -> tuple[dt.date, tuple[int, int], str | None] | None:
    """Katlanmış metinde tarih arar: (gün, konum, tekrar)."""
    def nearest(month, day, year=None):
        if year:
            return dt.date(year, month, day)
        d = dt.date(today.year, month, day)
        return d if d >= today else dt.date(today.year + 1, month, day)
    try:
        if m := re.search(rf"\bher (?:hafta )?({'|'.join(FDAYS)})\b(?: gunu| gunleri)?", t):
            return today + dt.timedelta(days=(FDAYS.index(m[1]) - today.weekday()) % 7), m.span(), "hafta"
        if m := re.search(r"\bher (?:gun|sabah|aksam|gece|ogle|oglen)\b", t):
            return today, (m.start(), m.start() + (len("her gun") if "gun" in m.group() else 3)), "gun"
        if m := re.search(r"\bher ayin (\d{1,2})(?:'?\w+)?\b", t):
            day = int(m[1])
            if not 1 <= day <= 28:
                raise ValueError("Aylık hatırlatıcı için 1-28 arası bir gün verin")
            d = today.replace(day=day)
            return (d if d >= today else (today.replace(day=1) + dt.timedelta(days=32)).replace(day=day)), m.span(), "ay"
        if m := re.search(r"\b(\d{1,2})[./](\d{1,2})[./](\d{4})\b", t):
            return dt.date(int(m[3]), int(m[2]), int(m[1])), m.span(), None
        if m := re.search(rf"\b(\d{{1,2}}) ({'|'.join(FMONTHS)})(?: (\d{{4}}))?(?:'?(?:d[ae]|t[ae]|a|e|ye|ya))?(?: gunu)?\b", t):
            return nearest(FMONTHS.index(m[2]) + 1, int(m[1]), int(m[3]) if m[3] else None), m.span(), None
        if m := re.search(rf"\b(\d{{1,3}}|{_W}) (gun|hafta|ay|yil) sonra(?:ki|ya|sina)?\b", t):
            n = _count(m[1])
            if m[2] in ("gun", "hafta"):
                return today + dt.timedelta(days=n * (7 if m[2] == "hafta" else 1)), m.span(), None
            total = today.year * 12 + today.month - 1 + n * (12 if m[2] == "yil" else 1)
            first = dt.date(total // 12, total % 12 + 1, 1)
            last = ((first + dt.timedelta(days=32)).replace(day=1) - dt.timedelta(days=1)).day
            return first.replace(day=min(today.day, last)), m.span(), None
        if m := re.search(rf"\b(?:(haftaya|gelecek hafta|onumuzdeki hafta) )?(?:bu |gelecek |onumuzdeki )?({'|'.join(FDAYS)})\b(?: gunu| gunune)?", t):
            d = today + dt.timedelta(days=(FDAYS.index(m[2]) - today.weekday()) % 7 or 7)
            if m[1] and d.isocalendar()[1] == today.isocalendar()[1]:
                d += dt.timedelta(days=7)
            return d, m.span(), None
        for pattern, n in ((r"\bobur gun\b|\bertesi gun\b", 2), (r"\byarin\b", 1), (r"\bbugun\b|\bbu (?:aksam|gece|sabah|ogle)\b", 0), (r"\bhaftaya\b|\bgelecek hafta\b", 7)):
            if m := re.search(pattern, t):
                end = m.start() + 2 if m.group().startswith("bu ") else m.end()
                return today + dt.timedelta(days=n), (m.start(), end), None
    except ValueError as exc:
        raise ValueError(str(exc) if "hatırlatıcı" in str(exc) else "Böyle bir tarih yok") from None
    return None


def _count(raw: str) -> int:
    return int(raw) if raw.isdigit() else WORDS[re.sub(r"\s+", " ", raw).replace("onbir", "on bir").replace("oniki", "on iki")]


PART = r"(?:(sabah|ogleden sonra|oglen|ogle|aksam|gece)(?:leyin|a|i)?\s+)?"
_LOC = r"(?:'?(?:de|da|te|ta))"


def find_time(t: str) -> tuple[dt.time, tuple[int, int], bool] | None:
    """(saat, konum, kesin mi). 'kesin mi' yanlışsa 1-12 arası saat gündüz/akşam belirtilmemiştir."""
    m = re.search(PART + r"(?:saat )?\b([01]?\d|2[0-3])[:.]([0-5]\d)\b" + _LOC + "?", t)
    minute = None
    if m:
        hour, minute = int(m[2]), int(m[3])
    if not m and (m := re.search(PART + rf"(?:saat )?\b(\d{{1,2}}|{_W})(?:'?\w{{0,3}})? (ceyrek|yirmi|on|bes|\d{{1,2}}) (gece|geciyor|kala|var)\b", t)):
        delta = {"ceyrek": 15, "yirmi": 20, "on": 10, "bes": 5}.get(m[3]) or int(m[3])
        hour, minute = _count(m[2]), delta
        if m[4] in ("kala", "var"):
            hour, minute = hour - 1, 60 - delta
    if not m and (m := re.search(PART + rf"(?:saat )?\b(\d{{1,2}}|{_W}) bucuk(?:ta)?\b", t)):
        hour, minute = _count(m[2]), 30
    if not m and (m := re.search(PART + rf"(?:saat )(\d{{1,2}}|{_W}){_LOC}?\b", t) or re.search(PART + rf"\b(\d{{1,2}}|{_W}){_LOC}\b", t) or
                  re.search(r"\b(sabah|ogleden sonra|oglen|ogle|aksam|gece) (\d{1,2})\b", t)):
        hour, minute = _count(m[2]), 0
    if m:
        part = m[1]
        if hour > 23 or minute > 59 or hour < 0:
            return None
        if part in ("aksam", "ogleden sonra") and hour < 12:
            hour += 12
        elif part == "gece" and 7 <= hour < 12:
            hour += 12
        elif part == "gece" and hour == 12:
            hour = 0
        elif part in ("ogle", "oglen") and 1 <= hour <= 4:
            hour += 12
        return dt.time(hour, minute), m.span(), bool(part) or hour > 12 or hour == 0
    if m := re.search(r"\b(sabah|ogleden sonra|oglen|ogle|aksam|gece)(?:leyin)?\b", t):
        return dt.time({"sabah": 9, "ogle": 12, "oglen": 12, "ogleden sonra": 15, "aksam": 19, "gece": 22}[m[1]]), m.span(), True
    return None


def when(text: str, now: dt.datetime) -> tuple[dt.datetime | None, str, str | None]:
    """'yarın 9'da doktoru ara' -> (zaman, 'doktoru ara', tekrar)."""
    t = tr_fold(text)
    if m := re.search(rf"\b(\d{{1,3}}|yarim|{_W})( bucuk)? (dakika|dk|saat) (bucuk )?sonra(?:ya)?\b", t):
        n = .5 if m[1] == "yarim" else _count(m[1])
        n += .5 if m[2] or m[4] else 0
        due = now + dt.timedelta(minutes=n * (60 if m[3] == "saat" else 1))
        return due.replace(microsecond=0), _cut(text, [m.span()]), None
    date = find_date(t, now.date())
    masked = t if not date else t[:date[1][0]] + "\0" * (date[1][1] - date[1][0]) + t[date[1][1]:]
    clock = find_time(masked)
    if not date and not clock:
        return None, text, None
    day, repeat = (date[0], date[2]) if date else (now.date(), None)
    at = clock[0] if clock else dt.time(9, 0)
    due = dt.datetime.combine(day, at)
    if due <= now and clock and not clock[2] and at.hour < 12 and due + dt.timedelta(hours=12) > now and day == now.date():
        due += dt.timedelta(hours=12)  # öğleden sonra söylenen "7'de" akşam 7'dir
    if due <= now and repeat:
        due = advance(due, repeat, now)
    elif due <= now and not date:
        due += dt.timedelta(days=1)
    return due, _cut(text, [s for s in (date and date[1], clock and clock[1]) if s]), repeat


def advance(due: dt.datetime, repeat: str, now: dt.datetime) -> dt.datetime:
    while due <= now:
        due = (due.replace(day=1) + dt.timedelta(days=32)).replace(day=due.day) if repeat == "ay" else due + dt.timedelta(days=7 if repeat == "hafta" else 1)
    return due


def _cut(text: str, spans) -> str:
    for a, b in sorted(spans, reverse=True):
        text = text[:a] + " " + text[b:]
    return re.sub(r"\s+", " ", text).strip(" ,.;:'")


_TRIGGER = re.compile(r"\bhatirlat(?=\s*(?:$|[.!?,]|lutfen|bana))|\bhatirlat(?:ir misin|abilir misin|iver|sana|in|iniz)\b|\bhatirlat(?:ma|ici)(?:yi)? (?:kur|ekle|olustur)(?:ur musun|er misin)?\b")


def _task_text(raw: str) -> str:
    t = tr_fold(raw)
    spans = [m.span() for m in _TRIGGER.finditer(t)] + [m.span() for m in re.finditer(r"\b(?:bana|beni|lutfen|diye|icin)\b|^\s*(?:hey )?alodbe\b", t)]
    text = _cut(raw, spans).strip("?! ")
    return tr.capital(re.sub(r"(\w{2,})m([ae])(?:y?[ıi]|m[ıi])$", lambda m: f"{m[1]}m{m[2]}k", text))


class Daily:
    """Veri işlemleri. Kayıt silinmez; tamamlandı/iptal olarak işaretlenir (harcama düzeltmesi dışında)."""

    def __init__(self, memory, fx=None, clock=dt.datetime.now):
        self.memory, self.fx, self.clock = memory, fx, clock

    # -- hatırlatıcı
    def add_reminder(self, text: str, due: dt.datetime, repeat: str | None = None) -> dict:
        text = text.strip()[:300]
        if not text:
            raise ValueError("Neyi hatırlatacağımı yazın")
        if due <= self.clock():
            raise ValueError("Geçmiş bir zaman için hatırlatıcı kurulamaz")
        if repeat not in (None, "gun", "hafta", "ay"):
            raise ValueError("Geçersiz tekrar")
        rid = self.memory.execute("INSERT INTO assistant_reminders(text, due_at, repeat, created_at) VALUES (?,?,?,?)",
                                  (text, due.timestamp(), repeat, time.time()))
        return self.reminder(rid)

    def reminder(self, rid: int) -> dict:
        row = self.memory.one("SELECT * FROM assistant_reminders WHERE id=?", (rid,))
        if not row:
            raise ValueError(f"#{rid} numaralı hatırlatıcı yok")
        return self._show(row)

    def _show(self, row) -> dict:
        due = dt.datetime.fromtimestamp(row["due_at"])
        label = f"{day_text(due.date(), self.clock().date())} {due:%H.%M}"
        return dict(row) | {"when": label, "repeat_label": {"gun": "her gün", "hafta": "her hafta", "ay": "her ay"}.get(row["repeat"], "")}

    def reminders(self, limit: int = 100) -> list[dict]:
        return [self._show(r) for r in self.memory.query("SELECT * FROM assistant_reminders WHERE status='bekliyor' ORDER BY due_at LIMIT ?", (limit,))]

    def close_reminder(self, rid: int, status: str) -> dict:
        row = self.reminder(rid)
        if row["status"] != "bekliyor":
            raise ValueError("Bu hatırlatıcı zaten kapalı")
        if status == "tamam" and row["repeat"]:
            now = self.clock()
            due = dt.datetime.fromtimestamp(row["due_at"])
            due = advance(due, row["repeat"], max(due, now))
            self.memory.execute("UPDATE assistant_reminders SET due_at=?, notified_at=NULL WHERE id=?", (due.timestamp(), rid))
        else:
            self.memory.execute("UPDATE assistant_reminders SET status=? WHERE id=?", (status, rid))
        return self.reminder(rid)

    def due(self) -> list[dict]:
        """Zamanı gelenler; panel bunları tamamlanana kadar gösterir, 'new' yalnızca ilk bildirimde doğrudur."""
        now = self.clock().timestamp()
        rows = self.memory.query("SELECT * FROM assistant_reminders WHERE status='bekliyor' AND due_at<=? ORDER BY due_at LIMIT 20", (now,))
        fresh = [r["id"] for r in rows if r["notified_at"] is None]
        for rid in fresh:
            self.memory.execute("UPDATE assistant_reminders SET notified_at=? WHERE id=?", (now, rid))
        return [self._show(r) | {"new": r["id"] in fresh} for r in rows]

    # -- listeler
    def add_items(self, name: str, items: list[str]) -> list[str]:
        if name not in LIST_NAMES:
            raise ValueError("Bilinmeyen liste")
        added, open_ = [], {tr_fold(r["text"]) for r in self.items(name)}
        for item in items[:50]:
            item = item.strip(" .;")[:200]
            if item and tr_fold(item) not in open_:
                self.memory.execute("INSERT INTO assistant_items(list, text, created_at) VALUES (?,?,?)", (name, item, time.time()))
                open_.add(tr_fold(item))
                added.append(item)
        return added

    def items(self, name: str) -> list[dict]:
        return [dict(r) for r in self.memory.query("SELECT * FROM assistant_items WHERE list=? AND done=0 ORDER BY id LIMIT 200", (name,))]

    def set_item(self, item_id: int, done: bool) -> None:
        if not self.memory.one("SELECT id FROM assistant_items WHERE id=?", (item_id,)):
            raise ValueError("Kayıt bulunamadı")
        self.memory.execute("UPDATE assistant_items SET done=?, done_at=? WHERE id=?", (int(done), time.time() if done else None, item_id))

    # -- harcama
    def add_money(self, kind: str, amount: float, category: str, note: str = "", day: dt.date | None = None) -> int:
        if kind not in ("gider", "gelir") or not 0 < amount < 1e10:
            raise ValueError("Tutar pozitif olmalı")
        return self.memory.execute("INSERT INTO assistant_money(kind, amount, category, note, day, created_at) VALUES (?,?,?,?,?,?)",
                                   (kind, amount, category[:40] or "diğer", note[:200], (day or self.clock().date()).isoformat(), time.time()))

    def delete_money(self, money_id: int | None = None) -> dict:
        row = self.memory.one("SELECT * FROM assistant_money WHERE id=?", (money_id,)) if money_id else \
            self.memory.one("SELECT * FROM assistant_money ORDER BY id DESC LIMIT 1")
        if not row:
            raise ValueError("Silinecek kayıt yok")
        self.memory.execute("DELETE FROM assistant_money WHERE id=?", (row["id"],))
        return dict(row)

    def money(self, start: dt.date, end: dt.date) -> dict:
        span = (start.isoformat(), end.isoformat())
        rows = [dict(r) for r in self.memory.query("SELECT * FROM assistant_money WHERE day BETWEEN ? AND ? ORDER BY day DESC, id DESC LIMIT 500", span)]
        groups = self.memory.query("SELECT category, sum(amount) AS total, count(*) AS n FROM assistant_money WHERE kind='gider' AND day BETWEEN ? AND ? "
                                   "GROUP BY category ORDER BY total DESC", span)
        sums = {r["kind"]: r["total"] for r in self.memory.query("SELECT kind, sum(amount) AS total FROM assistant_money WHERE day BETWEEN ? AND ? GROUP BY kind", span)}
        return {"rows": rows, "categories": [dict(g) for g in groups], "expense": sums.get("gider", 0), "income": sums.get("gelir", 0)}

    def month(self) -> dict:
        today = self.clock().date()
        return self.money(today.replace(day=1), today)

    # -- özet
    def briefing(self) -> str:
        now = self.clock()
        soon = [r for r in self.reminders() if r["due_at"] < dt.datetime.combine(now.date() + dt.timedelta(days=1), dt.time()).timestamp()]
        todo, shop, month = self.items("yapilacak"), self.items("alisveris"), self.month()
        lines = [f"{day_text(now.date())}, saat {now:%H.%M}."]
        lines.append("Bugünkü hatırlatıcılar:\n" + "\n".join(f"- {dt.datetime.fromtimestamp(r['due_at']):%H.%M} {r['text']}" for r in soon) if soon else "Bugün için hatırlatıcı yok.")
        lines.append(f"Yapılacaklar ({len(todo)}):\n" + "\n".join(f"- {i['text']}" for i in todo[:10]) if todo else "Yapılacaklar listeniz boş.")
        if shop:
            lines.append(f"Alışveriş listesi: {', '.join(i['text'] for i in shop[:15])}.")
        if month["expense"]:
            lines.append(f"Bu ay kaydettiğiniz harcama: {show(month['expense'])} TL.")
        return "\n\n".join(lines)

    # -- doğal dil
    def answer(self, text: str) -> dict | None:
        intent = "tarih"
        try:
            found = parse(text, self.clock())
            if not found:
                return None
            intent, args = found
            return {"intent": intent, "arguments": {k: str(v) for k, v in args.items()}, "status": "done", "text": getattr(self, "_do_" + intent)(**args)}
        except ValueError as exc:
            return {"intent": intent, "arguments": {}, "status": "error", "text": f"{exc}."}

    def tool(self, args: dict, blocked=frozenset()) -> str:
        text = str(args.get("istek", ""))[:500]
        try:
            if (found := parse(text, self.clock())) and found[0] in blocked:
                return "Bu değişikliği yalnızca kullanıcı kendi mesajıyla yapabilir."
        except ValueError:
            pass
        found = self.answer(text)
        return found["text"] if found else "Bu istek günlük araçlarla karşılanamıyor."

    def _do_remind(self, text, due, repeat):
        if not due:
            return f"“{text}” için ne zaman hatırlatayım? Örnek: yarın 9'da {tr.lower(text[:1]) + text[1:]} hatırlat" if text else \
                "Neyi, ne zaman hatırlatayım? Örnek: yarın 9'da doktoru aramamı hatırlat"
        if not text:
            raise ValueError("Zamanı anladım ama neyi hatırlatacağımı anlamadım; örneğin “yarın 9'da doktoru aramamı hatırlat” yazın")
        r = self.add_reminder(text, due, repeat)
        return f"Hatırlatıcı #{r['id']} kuruldu: {r['text']} — {r['when']}" + (f", {r['repeat_label']}" if repeat else "") + \
            ".\nBildirim panelde görünür; panel kapalıysa açtığınızda gösterilir."

    def _do_reminders(self):
        rows = self.reminders(20)
        return "Bekleyen hatırlatıcılar:\n" + "\n".join(f"- #{r['id']} {r['when']}: {r['text']}" + (f" ({r['repeat_label']})" if r["repeat"] else "") for r in rows) if rows else "Bekleyen hatırlatıcınız yok."

    def _do_reminder_close(self, rid, status):
        r = self.close_reminder(rid, status)
        if r["status"] == "bekliyor":
            return f"Tamamlandı. Sonraki tekrar: {r['when']}."
        return f"Hatırlatıcı #{rid} {'tamamlandı' if status == 'tamam' else 'iptal edildi'}: {r['text']}."

    def _do_list_add(self, name, items):
        added = self.add_items(name, items)
        return f"{tr.capital(LIST_NAMES[name])}ne eklendi: {', '.join(added)}." if added else "Bunlar listede zaten var."

    def _do_list_show(self, name):
        rows = self.items(name)
        return f"{tr.capital(LIST_NAMES[name])}:\n" + "\n".join(f"- {r['text']}" for r in rows) if rows else f"{tr.capital(LIST_NAMES[name])} boş."

    def _do_list_done(self, name, items):
        rows, done = self.items(name), []
        for raw in items:
            key = tr_fold(raw)
            hit = next((r for r in rows if tr_fold(r["text"]) == key), None) or \
                next((r for r in rows if key.startswith(tr_fold(r["text"])) and len(key) - len(r["text"]) <= 4), None)  # sütü -> süt
            if hit:
                self.set_item(hit["id"], True)
                done.append(hit["text"])
        if not done:
            raise ValueError("Listede böyle bir kayıt bulamadım")
        return f"Listeden çıkarıldı: {', '.join(done)}."

    def _do_list_clear(self, name):
        rows = self.items(name)
        for r in rows:
            self.set_item(r["id"], True)
        return f"{len(rows)} kayıt tamamlandı olarak işaretlendi; {LIST_NAMES[name]} artık boş."

    def _do_money(self, kind, amount, category, note, day):
        self.add_money(kind, amount, category, note, day)
        month = self.month()
        if kind == "gelir":
            return f"Gelir kaydedildi: {show(amount)} TL ({category}). Bu ay gelir {show(month['income'])} TL, gider {show(month['expense'])} TL."
        return f"Harcama kaydedildi: {show(amount)} TL ({category}, {day_text(day, self.clock().date())}). Bu ayki toplam: {show(month['expense'])} TL. Yanlışsa “son harcamayı sil” yazın."

    def _do_money_undo(self):
        row = self.delete_money()
        return f"Silindi: {show(row['amount'])} TL ({row['category']}, {row['day']})."

    def _do_money_report(self, start, end, title):
        m = self.money(start, end)
        if not m["rows"]:
            return f"{title} için kayıtlı harcama yok. Kaydetmek için “markete 450 TL harcadım” yazabilirsiniz."
        lines = [f"{title}: gider {show(m['expense'])} TL" + (f", gelir {show(m['income'])} TL, fark {show(m['income'] - m['expense'])} TL" if m["income"] else "") + "."]
        lines += [f"- {tr.capital(c['category'])}: {show(c['total'])} TL (%{show(100 * c['total'] / m['expense'], 0)})" for c in m["categories"]]
        return "\n".join(lines) + "\nYalnızca bana yazdığınız kayıtları gösterir."

    def _do_now(self):
        now = self.clock()
        return f"{day_text(now.date())}, saat {now:%H.%M}. (Sunucunun saati)"

    def _do_until(self, day, name):
        n = (day - self.clock().date()).days
        return f"{name}: {day_text(day)}. " + ("Bugün!" if n == 0 else f"{n} gün kaldı." if n > 0 else f"{-n} gün önceydi.")

    def _do_religious(self):
        return "Dinî bayramların tarihi her yıl değişir ve bende doğrulanmış takvim yok. Tarihi yazarsanız kalan günü hesaplarım; örneğin “9.3.2027 tarihine kaç gün var”."

    def _do_live(self, what):
        if what == "kur" and self.fx and (rate := self.fx("USD")):
            return f"Kayıtlı son dolar kuru: {show(rate['value'], 4)} TL (kaynak: {rate['source']}, tarih: {rate['valid_from']}). Anlık piyasa fiyatı değildir."
        name = {"hava": "hava durumu", "kur": "döviz kuru", "haber": "haber"}[what]
        return f"Canlı {name} kaynağım yok, bu yüzden tahmin yürütüp sizi yanıltmak istemem." + \
            (" Commerce AI > Kaynaklar bölümünde TCMB'yi onaylarsanız günlük kuru gösterebilirim." if what == "kur" else " Güncel bilgi için resmî kaynağa bakın" + (" (mgm.gov.tr)." if what == "hava" else "."))

    def _do_convert(self, value, source, target, material=None):
        return convert(value, source, target, material)

    def _do_percent(self, kind, base, rate):
        part = base * rate / 100
        if kind == "of":
            return f"{show(base)} sayısının %{show(rate)} kadarı {show(part)} eder."
        after = base - part if kind == "off" else base + part
        return f"{show(base)}, %{show(rate)} {'indirimle' if kind == 'off' else 'artışla'} {show(after)} olur ({'kazanç' if kind == 'off' else 'fark'}: {show(part)})."

    def _do_split(self, amount, people):
        if not 1 <= people <= 1000:
            raise ValueError("Kişi sayısı 1 ile 1000 arasında olmalı")
        each = round(amount / people, 2)
        return f"Kişi başı {show(each)} TL ({show(amount)} TL, {people} kişi)." + (" Kuruş farkı yuvarlamadan kaynaklanır." if abs(each * people - amount) > .004 else "")

    def _do_words(self, n):
        return f"{n}: {tr.number_words(n)}"

    def _do_spell(self, text):
        return tr.report(text, personal(self.memory))

    def _do_spell_learn(self, wrong, right):
        learn_spelling(self.memory, wrong, right)
        return f"Öğrendim: “{wrong}” yerine “{right}” yazacağım. Bundan sonraki cevaplarımı buna göre düzelteceğim."

    def _do_briefing(self):
        return self.briefing()

    def _do_help(self):
        return ("Doğrudan yapabildiklerim:\n"
                "- Hatırlatıcı: “yarın 9'da doktoru aramamı hatırlat”, “her pazartesi 10'da toplantıyı hatırlat”\n"
                "- Listeler: “alışveriş listesine süt ve ekmek ekle”, “yapılacaklar listemi göster”\n"
                "- Harcama: “markete 450 TL harcadım”, “bu ay ne kadar harcadım”\n"
                "- Tarih ve hesap: “29 Ekim'e kaç gün var”, “2 su bardağı un kaç gram”, “1.200 TL'yi 4 kişiye böl”\n"
                "- Yazım: “yazım denetle: …”; yanlışımı “X değil Y yazılır” diyerek düzeltebilirsiniz\n"
                "- Gün özeti: “bugün neyim var”\n"
                "- E-ticaret: ürün araştırma, kârlılık, gümrük, tedarikçi (Commerce AI)\n"
                "- Soru, yazı, plan ve fikir: serbestçe yazın; yerel dil modeli cevaplar\n\n"
                "Yapamadıklarım: canlı hava durumu ve haber, telefon araması, mesaj gönderme, ödeme ve satın alma. Hatırlatıcı bildirimi yalnızca bu panelde görünür.")


def personal(memory) -> dict[str, str]:
    return {r["wrong"]: r["right"] for r in memory.query("SELECT wrong, right FROM assistant_spelling ORDER BY length(wrong) DESC LIMIT 500")}


def learn_spelling(memory, wrong: str, right: str) -> None:
    wrong, right = wrong.strip(" .,'\"“”"), right.strip(" .,'\"“”")
    if not (2 <= len(wrong) <= 40 and 1 <= len(right) <= 60) or wrong == right or len(wrong.split()) > 3:
        raise ValueError("Kısa bir yanlış ve doğru yazım verin")
    if tr.lower(wrong) != tr.lower(right) and re.search(rf"(?<!\w){re.escape(tr.lower(wrong))}(?!\w)", tr.lower(right)):
        raise ValueError("Doğru yazım yanlış yazımı aynen içeremez")
    memory.execute("INSERT INTO assistant_spelling(wrong, right, created_at) VALUES (?,?,?) ON CONFLICT(wrong) DO UPDATE SET right=excluded.right, created_at=excluded.created_at",
                   (tr.lower(wrong), right, time.time()))


def convert(value: float, source: str, target: str | None, material: str | None = None) -> str:
    approx = "yaklaşık "
    if source in VOLUME:
        ml = value * VOLUME[source]
        if target in UNITS and UNITS[target][0] == "k":
            if material not in WEIGHT:
                raise ValueError("Grama çevirmek için malzemeyi yazın; örneğin “2 su bardağı un kaç gram”")
            return f"Yaklaşık {show(ml * WEIGHT[material] / 200 / UNITS[target][1], 1)} {'gram' if UNITS[target][1] == 1 else target}. (Ölçü bardağına ve malzemenin sıkışmasına göre değişir.)"
        if target in VOLUME:
            exact = {source, target} <= {"ml", "mililitre", "cl", "litre", "lt"}
            return tr.capital(f"{'' if exact else approx}{show(ml / VOLUME[target])} {LABEL.get(target, target)}.")
    if {source, target} == {"fahrenheit", "santigrat"}:
        return f"{show(value)} °F = {show((value - 32) * 5 / 9, 1)} °C." if source == "fahrenheit" else f"{show(value)} °C = {show(value * 9 / 5 + 32, 1)} °F."
    a, b = UNITS.get(source), UNITS.get(target)
    if not a or not b or a[0] != b[0]:
        raise ValueError("Bu iki birim birbirine çevrilemez")
    return f"{show(value)} {LABEL.get(source, source)} = {show(value * a[1] / b[1], 3)} {LABEL.get(target, target)}."


LABEL = {"su bardagi": "su bardağı", "cay bardagi": "çay bardağı", "kahve fincani": "kahve fincanı", "yemek kasigi": "yemek kaşığı", "corba kasigi": "çorba kaşığı",
         "tatli kasigi": "tatlı kaşığı", "cay kasigi": "çay kaşığı", "inc": "inç", "donum": "dönüm"}
_UNIT = "|".join(sorted(map(re.escape, {**VOLUME, **UNITS, "fahrenheit": 0, "santigrat": 0, "celsius": 0}), key=len, reverse=True))
_MATERIAL = "|".join(sorted(WEIGHT, key=len, reverse=True))


def _split_items(raw: str) -> list[str]:
    return [x.strip(" .'’“”\"") for x in re.split(r"\s*,\s*|\s+ve\s+|\n", raw) if x.strip(" .'’“”\"")]


def parse(text: str, now: dt.datetime) -> tuple[str, dict] | None:
    raw = re.sub(r"\s+", " ", (text or "").replace("’", "'")).strip()
    raw = re.sub(r"^(?:hey |selam )?alodbe[,:! ]+", "", raw, flags=re.I)
    if not raw or len(raw) > 1500 or raw.startswith("/"):
        return None
    t = tr_fold(raw)
    today = now.date()

    def has(*patterns):
        return any(re.search(p, t) for p in patterns)
    # Türkçe
    if m := re.match(r"(?:(?:su|bu) (?:metnin|cumlenin) )?(?:yazim(?:ini| hatalarini| yanlislarini)?|imla(?:sini)?) (?:denetle|kontrol et|duzelt)\s*[:\-]\s*(.+)", t):
        return "spell", {"text": raw[m.start(1):]}
    if len(raw) < 140 and (m := re.match(r"[\"“']?([^\"”'?]{2,40}?)[\"”']? (?:degil|yerine) [\"“']?([^\"”'?]{2,60}?)[\"”']? (?:yazilir|yazilmali|diye yazilir|seklinde yazilir|yaz|yazmalisin|diye yaz|diyeceksin|de)[.!]?$", t)):
        return "spell_learn", {"wrong": raw[m.start(1):m.end(1)], "right": raw[m.start(2):m.end(2)]}
    # hatırlatıcı
    if m := re.search(r"(?:#\s*(\d+)|\b(\d+) (?:numarali|nolu)).{0,12}hatirlat\w*.*?\b(sil|iptal|kaldir|tamam|bitti|yaptim)", t):
        return "reminder_close", {"rid": int(m[1] or m[2]), "status": "iptal" if m[3] in ("sil", "iptal", "kaldir") else "tamam"}
    if has(r"\bhatirlat(?:ici|ma)lar(?:im|imi)?\b(?!.*(?:nedir|nasil))"):
        return "reminders", {}
    if _TRIGGER.search(t):
        due, rest, repeat = when(raw, now)
        return "remind", {"text": _task_text(rest), "due": due, "repeat": repeat}
    # listeler
    if m := re.search(r"\b(alisveris|yapilacak\w*|is) list\w*|\byapilacaklar(?:a|ima|im|imi|dan|imdan)?\b", t):
        name = "alisveris" if m[1] == "alisveris" else "yapilacak"
        tail = re.search(r"\b(ekle|yaz|sil|cikar|temizle|bosalt|tamamla)(?:r misin|yiver|in)?[.!?]*$", t)
        if tail:
            if tail[1] in ("temizle", "bosalt"):
                return "list_clear", {"name": name}
            body = _cut(raw[:tail.start()], [m.span()])
            body = re.sub(r"^(?:benim|lütfen|bana|şunları|şunu)\s+|\s+(?:maddesini|kaydını|da|de)$", "", body, flags=re.I)
            if items := _split_items(body):
                return ("list_add" if tail[1] in ("ekle", "yaz") else "list_done"), {"name": name, "items": items}
        if len(t) < 70 and has(r"\bgoster", r"\bneler?\b", r"\bne var\b", r"\boku", r"\blistele", r"list(?:em|esi|emi)?[?.!]*$", r"^yapilacaklar\w*[?.!]*$"):
            return "list_show", {"name": name}
    # harcama
    if m := re.search(rf"({NUM})\s*(bin)?\s*(?:tl|lira|₺)\w*\s*(?:'?\w{{0,3}}\s+)?(?:para )?\b(harcadim|harcadik|odedim|odedik|verdim|harcama ekle|gider ekle|maas aldim|kazandim|gelir ekle)\b", t):
        kind = "gelir" if m[3] in ("maas aldim", "kazandim", "gelir ekle") else "gider"
        found = find_date(re.sub(r"\bdun\b", "    ", t), today)
        day = today - dt.timedelta(days=1) if has(r"\bdun\b") else today
        if found and found[0] > today:
            return None  # ileri tarihli ifade harcama kaydı değildir
        rest = t[:m.start()] + " " + t[m.end():]
        category = "gelir" if kind == "gelir" else next((c for c, p in CATEGORIES.items() if re.search(p, rest)), "diğer")
        return "money", {"kind": kind, "amount": num(m[1]) * (1000 if m[2] else 1), "category": "maaş" if m[3] == "maas aldim" else category, "note": raw[:200], "day": day}
    if has(r"\bson (?:harcama|gider|kayd)\w* (?:sil|iptal|geri al)"):
        return "money_undo", {}
    if has(r"\bne kadar (?:para )?harca(?:dim|misim|dik)\b", r"\bharcama(?:lar)?(?:im|imi)?(?:in)? (?:ozet|goster|liste|dokum)", r"\bharcama (?:ozetim|raporum)"):
        if has(r"\bbugun"):
            return "money_report", {"start": today, "end": today, "title": "Bugün"}
        if has(r"\bbu hafta"):
            return "money_report", {"start": today - dt.timedelta(days=today.weekday()), "end": today, "title": "Bu hafta"}
        if has(r"\bgecen ay"):
            last = today.replace(day=1) - dt.timedelta(days=1)
            return "money_report", {"start": last.replace(day=1), "end": last, "title": f"{tr.capital(MONTHS[last.month - 1])} {last.year}"}
        return "money_report", {"start": today.replace(day=1), "end": today, "title": "Bu ay"}
    if len(t) > 200:
        return None
    # tarih
    if has(r"\bsaat kac\b(?! (?:gibi|olur|dolay))", r"\bsaat kac\?*$", r"\bbugun (?:gunlerden ne|hangi gun|ayin kaci|tarih ne|ayin kac)", r"\bbugunun tarihi", r"^(?:gunlerden|tarih) ne", r"\bbugun ne gun"):
        return "now", {}
    if m := re.search(r"\bkac gun (?:kaldi|var|kalmis|sonra)\b", t):
        if has(r"ramazan|kurban|\bkandil|\bbayrama kac"):
            return "religious", {}
        if has(r"anneler gunu|babalar gunu"):
            month, n, name = (5, 2, "Anneler Günü") if "anneler" in t else (6, 3, "Babalar Günü")
            d = _nth_sunday(today.year, month, n)
            return "until", {"day": d if d >= today else _nth_sunday(today.year + 1, month, n), "name": name}
        head = t[:m.start()]
        for key, (month, day, name) in HOLIDAYS.items():
            if key in head and not re.search(rf"{key} \d{{4}}", head):
                d = dt.date(today.year, month, day)
                return "until", {"day": d if d >= today else dt.date(today.year + 1, month, day), "name": name}
        if found := find_date(head, today):
            return "until", {"day": found[0], "name": "Tarih"}
    if m := re.search(rf"\b(\d{{1,4}}|{_W}) (gun|hafta) (sonra|once)(?:si)?,? (?:hangi gun|gunlerden ne|ayin kaci|hangi tarih|ne gun)", t):
        n = _count(m[1]) * (7 if m[2] == "hafta" else 1) * (1 if m[3] == "sonra" else -1)
        return "until", {"day": today + dt.timedelta(days=n), "name": raw[m.start():m.end(3)].capitalize()}
    if (m := re.search(r"\b(?:hangi gune? (?:denk )?gel|gunlerden ne(?:ydi)?|ne gune? denk gel)", t)) and (found := find_date(t[:m.start()], today)):
        return "until", {"day": found[0], "name": "Tarih"}
    if has(r"\bhava (?:nasil|durumu)", r"\b(?:yarin|bugun) (?:yagmur|kar) yag") and not has(r"\burun|satis|etkile"):
        return "live", {"what": "hava"}
    if has(r"\b(?:dolar|euro|avro|doviz)(?: kuru)? (?:kac|ne kadar|bugun kac)", r"\bbugun (?:dolar|euro|avro) kac"):
        return "live", {"what": "kur"}
    if has(r"\b(?:son dakika|gunun haberleri|bugunku haberler|son haberler)"):
        return "live", {"what": "haber"}
    # hesap
    u = t.replace("derece fahrenheit", "fahrenheit").replace("derece celsius", "santigrat").replace("celsius", "santigrat").replace("santigrat derece", "santigrat").replace("fahrenhayt", "fahrenheit")
    u = re.sub(r"(fahrenheit) kac derece", r"\1 kac santigrat", u)
    u = re.sub(r"(\d) derece kac fahrenheit", r"\1 santigrat kac fahrenheit", u)
    if m := re.search(rf"({NUM}|yarim|{_W})\s*({_UNIT})\s*({_MATERIAL})?\w{{0,3}}\s+kac\s+({_UNIT})\b", u):
        value = .5 if m[1] == "yarim" else num(m[1]) if m[1][0].isdigit() else _count(m[1])
        return "convert", {"value": value, "source": m[2], "target": m[4], "material": m[3]}
    if m := re.search(rf"({NUM})\s*(?:tl|lira|₺)?\s*(?:'?\w{{1,4}})?\s*(?:%|yuzde )\s*({NUM})(?:'?\w{{1,3}})?\s*(kac|ne kadar|ne eder|nedir)", t):
        return "percent", {"kind": "of", "base": num(m[1]), "rate": num(m[2])}
    if m := re.search(rf"(?:%|yuzde )\s*({NUM})\s*(indirim|zam|artis)\w*.{{0,20}}?({NUM})\s*(?:tl|lira|₺)?\w*\s*(?:kac|ne kadar|ne olur)", t):
        return "percent", {"kind": "off" if m[2] == "indirim" else "add", "base": num(m[3]), "rate": num(m[1])}
    if m := re.search(rf"({NUM})\s*(?:tl|lira|₺)\s*(?:'?\w{{1,4}})?\s*(?:hesabi )?(?:%|yuzde )\s*({NUM})\s*(indirim|zam|artis)\w*\s*(?:kac|ne kadar|ne olur)", t):
        return "percent", {"kind": "off" if m[3] == "indirim" else "add", "base": num(m[1]), "rate": num(m[2])}
    if m := re.search(rf"({NUM})\s*(?:tl|lira|₺)?\s*(?:'?\w{{1,4}})?\s*(?:hesabi )?(\d{{1,4}}|{_W}) kisi(?:ye|lik)? (?:bol|paylas|kisi basi)", t):
        return "split", {"amount": num(m[1]), "people": _count(m[2])}
    if m := re.search(r"^(\d{1,3}(?:\.\d{3})+|\d{1,15})(?:'?\w{1,3})? (?:sayisi )?(?:(?:nasil )?(?:yaziyla|okunur|yazilisi)|yazi ile)", t):
        return "words", {"n": int(m[1].replace(".", ""))}
    # özet
    if has(r"^bugun (?:neyim|nelerim|ne isim|neler) var\b", r"\bgun(?:um)?(?:un)? (?:ozeti|planim)\w* ?(?:goster|ver|ne|nedir|cikar)?[?.!]*$", r"^gunumu ozetle", r"^bugunku plan(?:im|imi)?\b"):
        return "briefing", {}
    if has(r"^(?:sen )?(?:neler|ne) yapabil(?:irsin|iyorsun)\??$", r"^bana nasil yardim(?:ci)? (?:edebil|olabil)irsin\??$", r"^ozelliklerin (?:neler|ne)\??$"):
        return "help", {}
    return None
