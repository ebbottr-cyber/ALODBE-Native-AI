"""Konuşma metni: uyandırma adı, sayılar, komut onarımı ve seslendirme metni. Model gerektirmez."""
from __future__ import annotations

import datetime as dt
import re
from difflib import SequenceMatcher

from ..academy.training import tr_fold
from ..assistant import turkish as tr
from ..assistant.daily import parse as parse_daily
from ..commerce.intents import parse as parse_trade

STOP = {"dur", "sus", "yeter", "kes", "sessiz ol", "tamam dur", "dur artik", "konusma", "tamam yeter"}
ONES = {w: i for i, w in enumerate(["sifir", "bir", "iki", "uc", "dort", "bes", "alti", "yedi", "sekiz", "dokuz"])}
TENS = {w: 10 * i for i, w in enumerate(["", "on", "yirmi", "otuz", "kirk", "elli", "altmis", "yetmis", "seksen", "doksan"]) if w}
BIG = {"yuz": 100, "bin": 1000, "milyon": 10 ** 6, "milyar": 10 ** 9}
VALUES = ONES | TENS | BIG
UNITS = r"lira|tl|su|yemek|cay|tatli|kisi|gun|hafta|ay|yil|dakika|saat|gram|kilo|metre|derece|adet|numara|dolar|euro"
# İçerik taşımayan, sık söylenen komutlar: küçük duyma hataları en yakın kalıba çekilir.
PHRASES = ["saat kaç", "bugün neyim var", "bugün günlerden ne", "bu ay ne kadar harcadım", "bugün ne kadar harcadım", "bu hafta ne kadar harcadım",
           "alışveriş listemi göster", "alışveriş listemde ne var", "yapılacaklar listemi göster", "hatırlatıcılarımı göster", "neler yapabilirsin",
           "günümü özetle", "bugün hava nasıl", "dolar kaç", "bugünkü fırsatları göster"]
EXACT = ["son harcamayı sil"]  # değiştiren komut: yalnızca neredeyse birebir duyulursa
CONTENT = {"remind", "list_add", "list_done", "money", "spell", "spell_learn", "reminder_close"}


LATIN = str.maketrans("авеосктмрнухилдбгзпјáàéíóúčžāīū", "aveosktmrnuhildbgzpjaaeiouçcaiu")


def latin(text: str) -> str:
    """Çok dilli model bazen aynı sesi Kiril ya da başka dilin harfiyle yazar: 'aвo bе' -> 'avo be'."""
    return text.replace("i̇", "i").translate(LATIN)


def _distance(a: str, b: str) -> int:
    row = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        prev, row[0] = row[0], i
        for j, y in enumerate(b, 1):
            prev, row[j] = row[j], min(row[j] + 1, row[j - 1] + 1, prev + (x != y))
    return row[-1]


def wake(text: str, name: str = "alodbe") -> tuple[bool, str]:
    """'Alogbe, saat kaç' -> (True, 'saat kaç'). En çok iki harf yanlış duyulmasına izin verir."""
    words = text.split()
    start = 1 if words and re.sub(r"\W", "", tr_fold(words[0])) in ("hey", "selam", "merhaba") else 0
    name, best = tr_fold(name), None
    for size in (1, 2, 3):
        joined = re.sub(r"[^a-z0-9]", "", tr_fold("".join(words[start:start + size])))
        if len(words) < start + size or not joined or joined[0] not in {name[0], "o"}:
            continue
        gap = _distance(joined, name)
        if gap <= 2 and abs(len(joined) - len(name)) <= 1 and (best is None or gap < best[0]):
            best = (gap, size)
    return (True, " ".join(words[start + best[1]:]).strip(" ,.;:!-")) if best else (False, text)


def digits(text: str) -> str:
    """'dört yüz elli lira' -> '450 lira', 'dokuzda' -> "9'da". Yalnız 'bir' ve 'yüz' birimsizse dokunulmaz."""
    words, out, i = text.split(), [], 0

    def split(word):
        if re.fullmatch(r"\W*[Yy]üzde\W*", word):
            return None
        m = re.fullmatch(rf"({'|'.join(sorted(VALUES, key=len, reverse=True))})(?:'?([dt][ae]n?))?([,.?!]*)", tr_fold(word))
        return (m[1], m[2], m[3]) if m else None
    while i < len(words):
        total = current = 0
        j, tail, last = i, "", None
        while j < len(words) and (part := split(words[j])):
            value = VALUES[part[0]]
            if last is not None and value < 100 and (value >= last if value < 10 else last < 100):
                break  # "iki üç" iki ayrı sayıdır
            if value >= 1000:
                total, current = total + (current or 1) * value, 0
            elif value == 100:
                current = (current or 1) * 100
            else:
                current += value
            last, j = value, j + 1
            tail = ("'" + words[j - 1][len(part[0]):].lstrip("'") if part[1] else part[2])
            if part[1] or part[2]:
                break
        following = tr_fold(words[j]) if j < len(words) else ""
        if j == i or (j == i + 1 and split(words[i])[0] in ("bir", "yuz") and not re.match(UNITS, following)):
            out.append(words[i])
            i += 1
        else:
            out.append(f"{total + current}{tail}")
            i = j
    return " ".join(out)


def _repair(text: str) -> str:
    key = re.sub(r"[^a-z0-9]", "", tr_fold(text))
    for phrases, limit in ((PHRASES, .82), (EXACT, .94)):
        score, phrase = max((SequenceMatcher(None, key, re.sub(r"[^a-z0-9]", "", tr_fold(p)), autojunk=False).ratio(), p) for p in phrases)
        if score >= limit:
            return phrase
    for pattern, new in ((r"\bhatırla(?:r?d\w*|tı\w*|ta)[.!?]*$", "hatırlat"), (r"\bal[ıi]ş ?veri\w* ?[lr]ist", "alışveriş list"), (r"(?<=\w)ekle$", " ekle"), (r"\bekli[.]?$", "ekle"),
                         (r"\bka+ç ?g[uü]n ?var", "kaç gün var"), (r"\b(?:listere|listeli|isteli)\b[.]?", "listele"), (r"(ürünleri?) liste(?:de)?[.]?$", r"\1 listele"), (r"\bmar[cjz]\w*", "marjlı")):
        text = re.sub(pattern, new, text)
    return re.sub(r"\s+", " ", text)


def command(text: str, now: dt.datetime | None = None) -> tuple[str, str] | None:
    """Belirlenimli komutsa (metin, niyet). Onarılmış metin yalnızca anlamı tamsa kabul edilir."""
    now = now or dt.datetime.now()
    plain = text.strip(" .")
    fixed = _repair(plain)
    for candidate in dict.fromkeys((fixed, digits(fixed), plain, digits(plain))):
        try:
            found = parse_daily(candidate, now) or parse_trade(candidate)
        except ValueError:
            continue
        if found and not (found[0] == "remind" and not found[1].get("due")):
            return candidate, found[0]
    return None


def is_stop(text: str) -> bool:
    return re.sub(r"[^a-z ]", "", tr_fold(text)).strip() in STOP


def understand(heard: str, awake: bool, only_wake: bool, name: str = "alodbe") -> dict:
    """Tarayıcı tanımasının metni için: yerel motorla aynı kararlar."""
    woke, rest = wake(heard, name)
    if is_stop(rest):
        return {"kind": "stop", "text": rest}
    if not woke and (only_wake or not awake):
        return {"kind": "ignored", "text": ""}
    if not rest:
        return {"kind": "wake", "text": ""}
    found = command(rest)
    return {"kind": "command", "text": found[0] if found else rest}


def empty(text: str) -> bool:
    """Tanıma motorunun gürültüden uydurduğu metin."""
    key = re.sub(r"[^a-z ]", "", tr_fold(text)).strip()
    return not re.search(r"[a-z]{2}", key) or key in ("altyazi mk", "altyazi m k") or key.startswith(("izlediginiz icin tesekkur", "abone olmayi unutmayin"))


def brief(question: str, reply: str) -> str:
    """Hazır cevabın kulağa uygun kısası. Tutar, tarih ve uyarılar korunur; ekrana ait notlar okunmaz."""
    if re.search(r"\bsaat kac", tr_fold(question)) and (m := re.search(r"saat (\d\d?[.:]\d\d)", reply)):
        return f"Saat {m[1]}."
    lines = [line for line in reply.replace("(Sunucunun saati)", "").splitlines() if not re.match(r"\s*(?:\(.*\)\s*$|Bildirim panelde görünür)", line)]
    return "\n".join(lines).strip() or reply


def spoken(text: str) -> str:
    """Yazıyı okunacak hâle getirir: sayı, saat, yüzde, para, işaret ve bağlantılar."""
    text = re.sub(r"```.*?(?:```|\Z)", " Kod parçasını ekranda görebilirsiniz. ", text, flags=re.S)
    text = re.sub(r"https?://\S+", "bağlantı", text)
    text = re.sub(r"^\s*(?:[-*•]|#{1,6})\s+", "", text, flags=re.M)
    text = re.sub(r"[*_`|]+", " ", text).replace("ALODBE", "Alodbe")
    text = re.sub(r"#(\d+)", r"\1 numara", text)
    text = re.sub(r"(?:₺\s?)(\d[\d.,]*\d|\d)", r"\1 lira", text)
    text = re.sub(r"\b(?:TL|TRY)\b|₺", "lira", text)
    text = re.sub(r"\bUSD\b|\$", "dolar", text).replace("€", " avro").replace("°C", " derece").replace("°F", " fahrenhayt")
    text = re.sub(r"%\s?(?=\d)", "yüzde ", text)
    text = re.sub(r"\s+[—–-]\s+|\s*→\s*|\s*·\s*", ", ", text).replace("=", " eşittir ")

    def clock(m):
        hour, minute = int(m[1]), int(m[2])
        return f"{tr.number_words(hour)}{' ' + tr.number_words(minute) if minute else ''}"
    text = re.sub(r"(?<![\d.,])([01]?\d|2[0-3])[.:]([0-5]\d)(?![\d]|[.,]\d)", clock, text)

    def number(m):
        whole, _, part = m[0].partition(",")
        zeros = len(part) - len(part.lstrip("0")) if part.strip("0") else 0
        return tr.number_words(int(whole.replace(".", ""))) + (" virgül " + "sıfır " * zeros + tr.number_words(int(part)) if part.strip("0") else "")
    text = re.sub(r"\d{1,3}(?:\.\d{3})+(?:,\d+)?|\d{1,15}(?:,\d+)?", number, text)
    text = re.sub(r"(?<=[a-zçğıöşü])'(?=[a-zçğıöşü])", "", text)  # "dokuz'da" bitişik okunur
    text = re.sub(r"[^\w\s.,;:!?'’()-]", " ", text)
    text = re.sub(r"\s*\n+\s*", lambda m: ". ", text.strip())
    return re.sub(r"([.,:;!?])[\s.,]*(?=[.,])|\s+(?=[.,;!?])", r"\1", re.sub(r"[ \t]+", " ", text)).strip()
