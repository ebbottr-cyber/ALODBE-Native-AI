"""Yapılandırma: config/alodbe.toml okunur, bilinmeyen anahtar ve sınır dışı değer reddedilir.

Güvenlik sınırları (10 GB RAM bütçesi, %85 sistem RAM eşiği, tek model/tek çıkarım) burada
yalnızca aşağı yönde ayarlanabilir; yukarı yönde değer verilirse ALODBE başlamaz.
"""
from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

HARD_RAM_BUDGET_GB = 10.0
HARD_SYSTEM_RAM_PERCENT = 85.0
ALLOWED_CONTEXTS = (2048, 4096, 8192)

DEFAULTS: dict[str, dict] = {
    "server": {"host": "127.0.0.1", "port": 8765},
    "model": {
        "file": "",
        "context": 4096,
        "threads": 8,
        "max_tokens": 512,
        "temperature": 0.7,
        "idle_unload_minutes": 30,
        "load_timeout_seconds": 300,
        "request_timeout_seconds": 240,
    },
    "runtime": {"llama_server": ""},
    "guardian": {"ram_budget_gb": HARD_RAM_BUDGET_GB, "system_ram_limit_percent": HARD_SYSTEM_RAM_PERCENT},
    "internet": {"enabled": False},
    "autonomous": {"enabled": False, "daily_report_hour": 23},
    "tasks": {"max_attempts": 2, "retry_delay_seconds": 60},
    "voice": {"browser_recognition": False, "wake_word": "alodbe"},
    "backup": {"hour": 3, "keep": 14},
    # Commerce Hunter. network yalnızca yönetici tarafından açılır (LocalService config klasörüne yazamaz);
    # ayrıca her kaynak panelden tek tek izin ister.
    "commerce": {"network": False, "browser": False, "daily_hour": 7, "min_interval_seconds": 20,
                 "daily_requests_per_source": 200, "cpu_limit_percent": 85},
    # Telefondan erişim: yalnızca Tailscale (tailscale serve) üzerinden, şifreli. remote-access.ps1 ile ayarlanır.
    "remote": {"enabled": False, "hosts": [], "password_hash": "", "session_hours": 12},
}


class ConfigError(ValueError):
    pass


@dataclass
class Config:
    root: Path
    data_dir: Path
    models_dir: Path
    host: str
    port: int
    model: dict
    llama_server: Path
    ram_budget_bytes: int
    system_ram_limit_percent: float
    internet_enabled: bool
    autonomous_enabled: bool
    daily_report_hour: int
    backup_hour: int
    backup_keep: int
    source: Path | None = None
    raw: dict = field(default_factory=dict)

    @property
    def database(self) -> Path:
        return self.data_dir / "alodbe.sqlite3"

    @property
    def workspace(self) -> Path:
        return self.data_dir / "workspace"


def _merge(values: dict) -> dict:
    merged: dict[str, dict] = {}
    for section, items in values.items():
        if section not in DEFAULTS:
            raise ConfigError(f"Bilinmeyen bölüm: [{section}]")
        if not isinstance(items, dict):
            raise ConfigError(f"[{section}] bir tablo olmalı")
        for key in items:
            if key not in DEFAULTS[section]:
                raise ConfigError(f"Bilinmeyen anahtar: [{section}] {key}")
    for section, items in DEFAULTS.items():
        merged[section] = {**items, **values.get(section, {})}
    return merged


def _number(value, name, low, high, kind=float):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ConfigError(f"{name} sayı olmalı")
    if kind is int and not isinstance(value, int):
        raise ConfigError(f"{name} tam sayı olmalı")
    if not low <= value <= high:
        raise ConfigError(f"{name} {low} ile {high} arasında olmalı (verilen {value})")
    return kind(value)


def load(path: Path | None = None, root: Path | None = None) -> Config:
    root = Path(root or os.environ.get("ALODBE_ROOT") or Path.cwd()).resolve()
    path = Path(path) if path else root / "config" / "alodbe.toml"
    values: dict = {}
    if path.exists():
        with path.open("rb") as handle:
            values = tomllib.load(handle)
    cfg = _merge(values)
    server, model, guardian = cfg["server"], cfg["model"], cfg["guardian"]

    host = server["host"]
    if host not in ("127.0.0.1", "localhost", "::1"):
        raise ConfigError("Panel yalnızca 127.0.0.1 üzerinde çalışır (server.host)")
    port = _number(server["port"], "server.port", 1024, 65535, int)

    if model["context"] not in ALLOWED_CONTEXTS:
        raise ConfigError(f"model.context şu değerlerden biri olmalı: {ALLOWED_CONTEXTS}")
    _number(model["threads"], "model.threads", 1, 64, int)
    _number(model["max_tokens"], "model.max_tokens", 16, 4096, int)
    _number(model["temperature"], "model.temperature", 0.0, 2.0)
    _number(model["idle_unload_minutes"], "model.idle_unload_minutes", 0, 1440, int)
    _number(model["load_timeout_seconds"], "model.load_timeout_seconds", 10, 3600, int)
    _number(model["request_timeout_seconds"], "model.request_timeout_seconds", 10, 3600, int)
    if not isinstance(model["file"], str):
        raise ConfigError("model.file metin olmalı")

    budget = _number(guardian["ram_budget_gb"], "guardian.ram_budget_gb", 1, HARD_RAM_BUDGET_GB)
    limit = _number(guardian["system_ram_limit_percent"], "guardian.system_ram_limit_percent",
                    30, HARD_SYSTEM_RAM_PERCENT)

    for section, key in (("internet", "enabled"), ("autonomous", "enabled")):
        if not isinstance(cfg[section][key], bool):
            raise ConfigError(f"{section}.{key} true veya false olmalı")
    report_hour = _number(cfg["autonomous"]["daily_report_hour"], "autonomous.daily_report_hour", 0, 23, int)
    backup_hour = _number(cfg["backup"]["hour"], "backup.hour", 0, 23, int)
    keep = _number(cfg["backup"]["keep"], "backup.keep", 1, 365, int)
    _number(cfg["tasks"]["max_attempts"], "tasks.max_attempts", 1, 5, int)
    _number(cfg["tasks"]["retry_delay_seconds"], "tasks.retry_delay_seconds", 5, 3600, int)
    if not isinstance(cfg["voice"]["browser_recognition"], bool):
        raise ConfigError("voice.browser_recognition true veya false olmalı")
    if not isinstance(cfg["voice"]["wake_word"], str) or not cfg["voice"]["wake_word"].strip():
        raise ConfigError("voice.wake_word boş olamaz")

    commerce = cfg["commerce"]
    for key in ("network", "browser"):
        if not isinstance(commerce[key], bool):
            raise ConfigError(f"commerce.{key} true veya false olmalı")
    _number(commerce["daily_hour"], "commerce.daily_hour", 0, 23, int)
    _number(commerce["min_interval_seconds"], "commerce.min_interval_seconds", 5, 3600, int)
    _number(commerce["daily_requests_per_source"], "commerce.daily_requests_per_source", 1, 2000, int)
    _number(commerce["cpu_limit_percent"], "commerce.cpu_limit_percent", 20, 95, int)

    _check_remote(cfg["remote"])

    exe = "llama-server.exe" if os.name == "nt" else "llama-server"
    llama = cfg["runtime"]["llama_server"]
    llama_path = Path(llama) if llama else root / "runtime" / "llama" / exe
    if not llama_path.is_absolute():
        llama_path = root / llama_path

    data_dir = Path(os.environ.get("ALODBE_DATA") or root / "data")
    return Config(
        root=root, data_dir=data_dir, models_dir=root / "models", host=host, port=port,
        model=dict(model), llama_server=llama_path, ram_budget_bytes=int(budget * 1024 ** 3),
        system_ram_limit_percent=limit, internet_enabled=cfg["internet"]["enabled"],
        autonomous_enabled=cfg["autonomous"]["enabled"], daily_report_hour=report_hour,
        backup_hour=backup_hour, backup_keep=keep, source=path if path.exists() else None, raw=cfg,
    )


def _check_remote(remote: dict) -> None:
    from .web.remote import valid_hash, valid_remote_host
    if not isinstance(remote["enabled"], bool):
        raise ConfigError("remote.enabled true veya false olmalı")
    hosts = remote["hosts"]
    if not isinstance(hosts, list) or not all(isinstance(h, str) and valid_remote_host(h) for h in hosts):
        raise ConfigError("remote.hosts yalnızca Tailscale adları (ör. sunucu.tailnet.ts.net) içerebilir")
    _number(remote["session_hours"], "remote.session_hours", 1, 72, int)
    if not isinstance(remote["password_hash"], str):
        raise ConfigError("remote.password_hash metin olmalı")
    if remote["enabled"]:
        if not hosts:
            raise ConfigError("remote.enabled = true için en az bir Tailscale adı gerekir (remote-access.ps1)")
        if not valid_hash(remote["password_hash"]):
            raise ConfigError("remote.enabled = true için geçerli bir şifre özeti gerekir (remote-access.ps1)")


REMOTE_HEADER = "# --- Uzaktan erişim (remote-access.ps1 tarafından yazılır; elle değiştirmeyin) ---"


def write_remote(path: Path, enabled: bool, hosts: list[str], password_hash: str, session_hours: int = 12) -> None:
    """[remote] bölümünü yeniden yazar; dosyanın geri kalanı (yorumlar dahil) korunur. Sonuç yeniden doğrulanır."""
    import re
    from .web.remote import normalize_host, valid_hash, valid_remote_host
    hosts = [normalize_host(h) for h in hosts]
    if not all(valid_remote_host(h) for h in hosts):
        raise ConfigError("Yalnızca Tailscale adları (ör. sunucu.tailnet.ts.net) kabul edilir")
    if password_hash and not valid_hash(password_hash):
        raise ConfigError("Geçersiz şifre özeti")
    path = Path(path)
    text = path.read_text(encoding="utf-8-sig") if path.exists() else ""
    text = text.replace(REMOTE_HEADER + "\n", "")
    kept, skipping = [], False
    for line in text.splitlines():
        header = re.match(r"^\s*\[([A-Za-z_]+)\]\s*(#.*)?$", line)
        if header:
            skipping = header.group(1) == "remote"
        if not skipping:
            kept.append(line)
    text = "\n".join(kept).rstrip() + "\n"
    quoted = ", ".join(f'"{h}"' for h in hosts)
    block = (f"\n{REMOTE_HEADER}\n[remote]\nenabled = {'true' if enabled else 'false'}\nhosts = [{quoted}]\n"
             f'password_hash = "{password_hash}"\nsession_hours = {int(session_hours)}\n')
    candidate = text + block
    values = tomllib.loads(candidate)
    _merge(values)
    _check_remote({**DEFAULTS["remote"], **values.get("remote", {})})
    tmp = path.with_suffix(".toml.tmp")
    tmp.write_text(candidate, encoding="utf-8")
    tmp.replace(path)


def write_commerce(path: Path, network: bool, browser: bool | None = None) -> None:
    write_switches(path, "commerce", {"network": network} | ({} if browser is None else {"browser": browser}))


def write_switches(path: Path, section: str, values: dict[str, bool]) -> None:
    """Bir bölümün açık/kapalı anahtarlarını yazar (yalnızca yönetici betiği çağırır); diğer satırlar korunur."""
    import re
    path = Path(path)
    lines = path.read_text(encoding="utf-8-sig").splitlines() if path.exists() else []
    start = next((i for i, line in enumerate(lines) if re.match(rf"^\s*\[{section}\]", line)), None)
    if start is None:
        # [remote] bloğu dosya sonunda yönetilir; önüne eklemek yerine sona yeni bölüm eklemek TOML'da geçerlidir.
        lines += ["", f"[{section}]"]
        start = len(lines) - 1
    end = next((i for i in range(start + 1, len(lines)) if re.match(r"^\s*\[", lines[i])), len(lines))
    for key, value in values.items():
        text = f"{key} = {'true' if value else 'false'}"
        at = next((i for i in range(start + 1, end) if re.match(rf"^\s*{key}\s*=", lines[i])), None)
        if at is None:
            lines.insert(start + 1, text)
            end += 1
        else:
            comment = lines[at].partition("#")[2]
            lines[at] = text + (f"  #{comment}" if comment else "")
    candidate = "\n".join(lines).rstrip() + "\n"
    _merge(tomllib.loads(candidate))
    tmp = path.with_suffix(".toml.tmp")
    tmp.write_text(candidate, encoding="utf-8")
    tmp.replace(path)


def upgrade_file(path: Path) -> list[str]:
    """Eski sürüm yapılandırmasını yeni sınırlara getirir; yalnızca sıkılaştırır, asla gevşetmez.

    V1.0.001 -> V1.1.0: RAM bütçesi üst sınırı 12 GB'tan 10 GB'a indi. Daha yüksek değer 10'a çekilir.
    Dosyanın geri kalanı (yorumlar dahil) korunur. Değişiklik listesi döner.
    """
    import re
    path = Path(path)
    if not path.exists():
        return []
    text = path.read_text(encoding="utf-8-sig")
    changes = []
    match = re.search(r"(?m)^(\s*ram_budget_gb\s*=\s*)([0-9.]+)", text)
    if match and float(match.group(2)) > HARD_RAM_BUDGET_GB:
        text = text[:match.start(2)] + str(int(HARD_RAM_BUDGET_GB)) + text[match.end(2):]
        changes.append(f"guardian.ram_budget_gb {match.group(2)} -> {int(HARD_RAM_BUDGET_GB)}")
    text = text.replace("en fazla 12 GB RAM", "en fazla 10 GB RAM")
    if changes:
        path.write_text(text, encoding="utf-8")
    return changes
