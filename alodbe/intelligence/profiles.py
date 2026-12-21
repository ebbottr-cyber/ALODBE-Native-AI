"""Çalışma profilleri. Dengeli profil kurulumdaki ayarları aynen kullanır."""

PROFILES = {
    "fast": {"name": "Hızlı", "history": 4, "facts": 2},
    "balanced": {"name": "Dengeli", "history": 10, "facts": 5},
    "training": {"name": "Eğitim", "history": 14, "facts": 8},
}


def settings_for(model: dict, profile: str) -> dict:
    if profile not in PROFILES:
        raise ValueError("Bilinmeyen çalışma profili")
    settings = dict(model)
    if profile == "fast":
        settings.update(threads=min(6, model["threads"]), context=2048,
                        max_tokens=min(256, model["max_tokens"]))
    elif profile == "training":
        settings.update(threads=min(10, model["threads"]), context=8192, max_tokens=1024)
    return settings


def profiles(model: dict) -> dict:
    result = {}
    for key, info in PROFILES.items():
        cfg = settings_for(model, key)
        result[key] = info | {k: cfg[k] for k in ("threads", "context", "max_tokens")}
    return result
