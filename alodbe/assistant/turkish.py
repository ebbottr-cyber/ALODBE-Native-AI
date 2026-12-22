"""Türkçe dil kalitesi: ek üretimi, sayı okuma, yazım denetimi ve model cevabının denetlenmesi.

Kurallar bilinçli olarak dardır: yalnızca kesin yanlışlar kendiliğinden düzeltilir. Bağlama bağlı olanlar
(ör. 'bende' / 'ben de') düzeltilmez, yalnızca uyarılır. Kod, bağlantı ve tırnak içi metne dokunulmaz."""
from __future__ import annotations

import re

VOWELS = "aeıioöuüâîû"
HARD = "fstkçşhp"
# Kalın ünlüyle bitse de ince ek alan yaygın sözcükler (alkol -> alkole, Kemal -> Kemal'e)
SOFT = {"kemal", "cemal", "hilal", "bilal", "iclal", "zuhal", "saat", "kalp", "gol", "rol", "alkol", "petrol", "kontrol", "hal", "ihlal",
        "ideal", "normal", "festival", "terminal", "hayal", "meşgul", "dikkat", "seyahat", "sıhhat", "şefkat", "harf", "sembol", "protokol"}
ONES = ["", "bir", "iki", "üç", "dört", "beş", "altı", "yedi", "sekiz", "dokuz"]
TENS = ["", "on", "yirmi", "otuz", "kırk", "elli", "altmış", "yetmiş", "seksen", "doksan"]


def lower(text: str) -> str:
    return text.replace("I", "ı").replace("İ", "i").lower()


def capital(text: str) -> str:
    return (("İ" if text[0] == "i" else text[0].upper()) + text[1:]) if text else text


def number_words(n: int) -> str:
    """1453 -> 'bin dört yüz elli üç'"""
    if n < 0:
        return "eksi " + number_words(-n)
    if n == 0:
        return "sıfır"
    if n >= 10 ** 15:
        raise ValueError("Sayı çok büyük")
    parts = []
    for value, name in ((10 ** 12, "trilyon"), (10 ** 9, "milyar"), (10 ** 6, "milyon"), (1000, "bin")):
        if n >= value:
            head, n = divmod(n, value)
            parts.append(name if value == 1000 and head == 1 else f"{number_words(head)} {name}")
    if n >= 100:
        parts.append("yüz" if n < 200 else f"{ONES[n // 100]} yüz")
        n %= 100
    parts += [TENS[n // 10], ONES[n % 10]]
    return " ".join(p for p in parts if p)


def _spoken(word: str) -> str:
    """Ekin uyacağı okunuş: rakamda son okunan sözcük."""
    digits = re.findall(r"\d+", word)
    if word and word[-1].isdigit() and digits:
        return number_words(int(digits[-1]) or (int(digits[-2]) if len(digits) > 1 else 0)).split()[-1]
    return lower(re.findall(r"\w+", word)[-1]) if re.search(r"\w", word) else ""


def suffix(word: str, case: str) -> str:
    """Özel ad ve sayılara doğru ek: suffix('Trendyol','de') -> "Trendyol'da". case: de, den, e, i, in, le"""
    spoken = _spoken(word)
    vowels = [c for c in spoken if c in VOWELS]
    if not vowels:
        return word
    last = vowels[-1]
    thin = last in "eiöüî" or spoken in SOFT
    ends_vowel, hard = spoken[-1] in VOWELS, spoken[-1] in HARD
    two = "e" if thin else "a"
    rounded = last in "oöuüû"
    four = ("ü" if thin else "u") if rounded else ("i" if thin else "ı")
    if case in ("de", "den"):
        out = ("t" if hard else "d") + two + ("n" if case == "den" else "")
    elif case == "e":
        out = ("y" if ends_vowel else "") + two
    elif case == "i":
        out = ("y" if ends_vowel else "") + four
    elif case == "in":
        out = ("n" if ends_vowel else "") + four + "n"
    elif case == "le":
        out = ("y" if ends_vowel else "") + "l" + two
    else:
        raise ValueError(f"Bilinmeyen ek: {case}")
    return f"{word}'{out}"


# Yalnızca her bağlamda yanlış olan biçimler. Sonundaki '*' ek almış hâllerin de aynı kökle düzeltileceğini belirtir.
MISSPELLED = {
    "herkez*": "herkes", "yalnış*": "yanlış", "yanlız*": "yalnız", "şöför*": "şoför", "birşey*": "bir şey", "bişey*": "bir şey", "herşey*": "her şey",
    "hiçbirşey*": "hiçbir şey", "hiç bir": "hiçbir", "bir çok": "birçok", "bir kaç": "birkaç", "yada": "ya da", "orjinal*": "orijinal", "süpriz*": "sürpriz",
    "supriz*": "sürpriz", "egzos*": "egzoz", "traş*": "tıraş", "makina": "makine", "makinalar": "makineler", "poaça*": "poğaça", "döküman*": "doküman",
    "entellektüel*": "entelektüel", "restorant": "restoran", "restorantlar*": "restoranlar", "insiyatif*": "inisiyatif", "eşortman*": "eşofman", "ünvan*": "unvan", "müsade*": "müsaade",
    "mahsül*": "mahsul", "klavuz*": "kılavuz", "pantalon*": "pantolon", "hoşgeldin*": "hoş geldin", "hoşbulduk": "hoş bulduk", "hoşçakal*": "hoşça kal",
    "malesef": "maalesef", "tabiki": "tabii ki", "tabi ki": "tabii ki", "haftasonu*": "hafta sonu", "asvalt*": "asfalt", "meyva": "meyve", "çünki": "çünkü",
    "deyil*": "değil", "zerafet*": "zarafet", "metod": "metot", "ambülans*": "ambulans", "antreman*": "antrenman", "aliminyum*": "alüminyum",
    "elektiri*": "elektri", "şarz*": "şarj", "şevkat*": "şefkat", "vejeteryan": "vejetaryen", "karnıbahar*": "karnabahar", "acenta": "acente",
    "stajer*": "stajyer", "sandiviç*": "sandviç", "yapıcam": "yapacağım", "edicem": "edeceğim", "gelicem": "geleceğim", "gidicem": "gideceğim",
    "olucak": "olacak", "yapıcaz": "yapacağız", "farket*": "fark et", "farkeder*": "fark eder", "farkedi*": "fark edi", "birsürü": "bir sürü",
    "bugünki": "bugünkü", "dünki": "dünkü", "aynen öylede": "aynen öyle de", "ilkkez": "ilk kez", "biran önce": "bir an önce", "peşpeşe": "peş peşe",
    "yurtdışı*": "yurt dışı", "yurtiçi*": "yurt içi", "arasıra": "ara sıra", "terkedi*": "terk edi", "ardarda": "art arda", "yanısıra": "yanı sıra",
    "icin": "için", "degil": "değil", "cunku": "çünkü", "nasil": "nasıl", "guzel": "güzel", "turkce": "Türkçe", "turkiye": "Türkiye", "kullanici": "kullanıcı",
    "gunluk": "günlük", "butun": "bütün", "boyle": "böyle", "soyle": "şöyle", "oyle": "öyle", "musteri": "müşteri", "urun": "ürün", "urunler": "ürünler",
    "Istanbul": "İstanbul", "Izmir": "İzmir",
}
NAMES = ("Türkiye", "İstanbul", "Ankara", "İzmir", "Bursa", "Antalya", "Çin", "Almanya", "Avrupa", "Trendyol", "Hepsiburada", "Alibaba", "Google", "WhatsApp",
         "Instagram", "YouTube", "Facebook", "Atatürk", "Berfin", "Emre")
_CASE = r"(?:[dt][ae]n?|y[aeıiuü]|n[ıiuü]n|[ae]|[ıiuü]n?|yl[ae]|l[ae])"
_NAME = re.compile(rf"\b({'|'.join(NAMES)})({_CASE})\b")
_NAME_OK = {"Çini", "Çine", "Çin", "Emrede"}
_QUESTION = re.compile(r"\b(\w*(?:[ıiuü]yor(?:lar)?|[ae]ca[k]|[ae]cek|m[ıiuü]ş)|var|yok|değil|olur|olmaz)(m[ıiuü](?:y[ıiuü][mz]|s[ıiuü]n(?:[ıiuü]z)?|yd[ıiuü])?)\b", re.I)
_PROTECT = re.compile(r"```.*?(?:```|\Z)|`[^`\n]*`|https?://\S+|\S+@\S+\.\S+|\"[^\"\n]{0,200}\"|“[^”\n]{0,200}”|‘[^’\n]{0,200}’", re.S)
_FOREIGN = re.compile(r"[\u0400-\u04ff\u0600-\u06ff\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af]")
_ENGLISH = set("the is are was were and of to you your with this that for not can will should have has it in on from which there their be as if or but".split())
_TURKISH_LOANS = {"in", "on", "as", "can"}  # Türkçede de geçen yazılışlar sayılmaz
_LANG_REQUEST = re.compile(r"ingilizce|english|çeviri|çevir|tercüme|çince|japonca|korece|rusça|arapça|almanca|fransızca|translate|kod|script|python|sql", re.I)
_SPELL_TALK = re.compile(r"yazım|yazıl[ıi]r|imla|doğru mu yaz|nasıl yaz|noktalama|heceleme", re.I)
_SENTENCE = re.compile(r"[^.!?\n]+(?:[.!?]+(?=\s|$)|(?=\n)|$)|\n")

LABELS = {"yabanci_harf": "Türkçe dışı harf", "yabanci_dil": "Başka dilde cümle", "aksansiz": "Türkçe harfler kullanılmamış", "tekrar": "Aynı cümle tekrarı",
          "yazim": "Yazım yanlışı", "soru_eki": "Bitişik soru eki", "kesme": "Eksik kesme işareti", "noktalama": "Noktalama", "yuzde": "Yüzde işaretinin yeri",
          "kisisel": "Kişisel sözlük", "yarim": "Yarım kalan cümle", "hitap": "Sen/siz karışması", "de_da": "Olası de/da hatası"}
SEVERE = {"yabanci_harf", "yabanci_dil", "aksansiz"}
HINTS = {"yazim": "yazımı TDK'ye göre denetle", "soru_eki": "soru eki mi'yi ayrı yaz", "kesme": "özel ada gelen çekim ekini kesmeyle ayır",
         "tekrar": "aynı cümleyi tekrarlama", "hitap": "hitabı (sen/siz) değiştirme", "yarim": "daha kısa yaz ve cümleyi tamamla",
         "yabanci_harf": "yalnızca Türk alfabesi kullan", "yabanci_dil": "İngilizce cümle kurma", "aksansiz": "ç, ğ, ı, ö, ş, ü harflerini kullan",
         "yuzde": "yüzde işaretini sayının önüne koy"}

STYLE = ("Türkçe kuralları: Doğal, akıcı ve kurallı cümle kur; özne ile yüklem uyumlu olsun, cümleyi yüklemle bitir. Kısa cümle yaz, çeviri kokan "
         "kalıp ve gereksiz tekrar kullanma. Soru eki mi ile bağlaç olan de ve ki ayrı yazılır. Yabancı sözcük yerine yerleşik Türkçesini seç. "
         "Kullanıcı nasıl hitap ediyorsa (sen/siz) baştan sona aynı hitabı koru. Önce sorunun cevabını ver, sonra gerekirse açıkla.")


def _case_like(sample: str, value: str) -> str:
    if len(sample) > 1 and sample.upper() == sample and sample.lower() != sample:
        return value.replace("i", "İ").upper()
    return capital(value) if sample[:1].isupper() else value


def _compile():
    rules = []
    for wrong, right in MISSPELLED.items():
        body = re.escape(wrong.rstrip("*")).replace(r"\ ", r"\s+")
        # re.I, i/ı/İ/I harflerini eş sayar; büyük harfle yazılmış yanlışlar da yakalanır.
        rules.append((re.compile(rf"\b({body})" + (r"(\w*)\b" if wrong.endswith("*") else r"()\b"), re.I), right))
    return rules


_RULES = _compile()


def _segments(text: str):
    """(metin, korunur mu) parçaları."""
    at = 0
    for m in _PROTECT.finditer(text):
        if m.start() > at:
            yield text[at:m.start()], False
        yield m.group(), True
        at = m.end()
    if at < len(text):
        yield text[at:], False


def _fix_segment(s: str, personal: dict[str, str], found: list[dict]) -> str:
    def replace(pattern, code, make):
        nonlocal s

        def one(m):
            new = make(m)
            if new != m.group():
                found.append({"code": code, "wrong": m.group().strip(), "right": new.strip()})
            return new
        s = pattern.sub(one, s)
    for wrong, right in personal.items():
        replace(re.compile(rf"(?<!\w){re.escape(wrong)}(?!\w)", re.I), "kisisel", lambda m, r=right: _case_like(m.group(), r) if r[:1].islower() else r)
    for pattern, right in _RULES:
        replace(pattern, "yazim", lambda m, r=right: _case_like(m[1], r) + m[2])
    replace(_QUESTION, "soru_eki", lambda m: f"{m[1]} {m[2]}")
    replace(_NAME, "kesme", lambda m: m.group() if m.group() in _NAME_OK else f"{m[1]}'{m[2]}")
    replace(re.compile(r"\bTürkçe'([a-zçğıöşü]+)"), "kesme", lambda m: "Türkçe" + m[1])
    replace(re.compile(r"(?<![\d.,])(\d+(?:[.,]\d+)?) ?%(?![\w%])(?! ?\d)"), "yuzde", lambda m: "%" + m[1])
    replace(re.compile(r"(?<=\w) +([,;!?])(?!\d)"), "noktalama", lambda m: m[1])
    replace(re.compile(r"(?<=[a-zçğıöşü]),(?=[a-zçğıöşü])"), "noktalama", lambda m: ", ")
    replace(re.compile(r"([!?])\1+"), "noktalama", lambda m: m[1])
    replace(re.compile(r"\b(ve|ile|olarak|için|veya|ama)\s+\1\b"), "tekrar", lambda m: m[1])
    return s


def correct(text: str, personal: dict[str, str] | None = None) -> tuple[str, list[dict]]:
    """Kesin yanlışları düzeltir; (yeni metin, düzeltmeler)."""
    found: list[dict] = []
    out = "".join(s if keep else _fix_segment(s, personal or {}, found) for s, keep in _segments(text))
    return out, found


def _plain(text: str) -> str:
    return "".join(s for s, keep in _segments(text) if not keep)


def warnings(text: str, request: str = "") -> list[dict]:
    """Otomatik düzeltilemeyen sorunlar."""
    plain, out = _plain(text), []
    if not _LANG_REQUEST.search(request):
        if (hits := _FOREIGN.findall(plain)) and not _FOREIGN.search(request):
            out.append({"code": "yabanci_harf", "wrong": "".join(hits)[:20]})
        for sentence in re.split(r"[.!?\n]+", plain):
            words = re.findall(r"[a-zçğıöşü']+", lower(sentence).replace("ı", "i"))
            english = [w for w in words if w in _ENGLISH - _TURKISH_LOANS]
            if len(english) >= 3 and len(english) / len(words) >= .2:
                out.append({"code": "yabanci_dil", "wrong": sentence.strip()[:80]})
                break
        letters = [c for c in lower(plain) if c.isalpha()]
        if len(letters) >= 120 and sum(c in "çğışöü" for c in letters) / len(letters) < .02 and not any(w["code"] == "yabanci_dil" for w in out):
            out.append({"code": "aksansiz", "wrong": plain.strip()[:60]})
    low = lower(plain)
    if re.search(r"\b(?:sen|sana|seni|senin|sende)\b", low) and re.search(r"\b(?:siz|size|sizi|sizin|sizde)\b", low):
        out.append({"code": "hitap", "wrong": "sen / siz"})
    if m := re.search(r"\b(ben|sen|biz|siz)de\s+(?:\w+\s+){0,3}?\w+(?:[dt][ıiuü][mk]|yor[uü][mz]|ece[ğg]im|aca[ğg][ıi]m)\b", low):
        out.append({"code": "de_da", "wrong": m.group(), "right": f"'{m[1]} de' (dahi anlamındaysa ayrı yazılır)"})
    return out


def dedupe(text: str) -> tuple[str, int]:
    """Aynı uzun cümlenin yinelenmesini kaldırır (küçük modellerde döngü belirtisi)."""
    if "```" in text or "|" in text:
        return text, 0
    seen, out, removed = set(), [], 0
    for m in _SENTENCE.finditer(text):
        key = re.sub(r"\W+", " ", lower(m.group())).strip()
        if len(key) > 25 and key in seen:
            removed += 1
            continue
        seen.add(key)
        out.append(m.group())
    return (re.sub(r"\n{3,}", "\n\n", "".join(out)).strip(), removed) if removed else (text, 0)


def finish(text: str) -> str:
    """Uzunluk sınırında kesilen cevabı son tam cümlede bitirir ve bunu söyler."""
    ends = [m.end() for m in re.finditer(r"[.!?](?=\s|$)", text) if not re.search(r"(?:^|\s)\d+\.$", text[:m.end()])]
    if text.count("```") % 2 or not ends or ends[-1] < len(text) * .5:
        return text.rstrip() + "…\n\n(Cevap uzunluk sınırında kesildi; \"devam et\" yazabilirsiniz.)"
    return text[:ends[-1]].rstrip() + "\n\n(Cevap uzunluk sınırında kısaltıldı; \"devam et\" yazabilirsiniz.)"


def polish(text: str, request: str = "", personal: dict[str, str] | None = None, truncated: bool = False) -> tuple[str, list[dict]]:
    """Model cevabının son denetimi. (düzeltilmiş metin, sorunlar); 'agir' sorunlar yeniden yazım gerektirir."""
    issues = []
    text, removed = dedupe(text)
    if removed:
        issues.append({"code": "tekrar", "wrong": f"{removed} cümle"})
    if not _SPELL_TALK.search(request) and not _LANG_REQUEST.search(request):
        text, fixes = correct(text, personal)
        issues += fixes
        if text[:1].islower() and text[:4] != "http":
            text = capital(text)
    issues += warnings(text, request)
    if truncated:
        text = finish(text)
        issues.append({"code": "yarim", "wrong": ""})
    return text, issues


def severe(issues: list[dict]) -> list[str]:
    return sorted({i["code"] for i in issues} & SEVERE)


def report(text: str, personal: dict[str, str] | None = None) -> str:
    """Kullanıcının metni için yazım denetimi."""
    fixed, fixes = correct(text, personal)
    lines = [f"Düzeltilmiş metin:\n{fixed}"] if fixes else ["Kesin bir yazım yanlışı bulmadım."]
    if fixes:
        lines.append("Düzeltmeler:\n" + "\n".join(f"- {LABELS[f['code']]}: “{f['wrong']}” → “{f['right']}”" for f in fixes[:30]))
    if extra := warnings(text):
        lines.append("Göz atmanız gerekenler:\n" + "\n".join(f"- {LABELS[w['code']]}: “{w['wrong']}”" + (f" → {w['right']}" if w.get("right") else "") for w in extra))
    lines.append("Bu denetim sınırlı bir kural listesine dayanır; bütün yanlışları yakalamaz.")
    return "\n\n".join(lines)
