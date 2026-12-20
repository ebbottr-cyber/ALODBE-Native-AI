"""Yapılandırma: config/alodbe.toml okunur, bilinmeyen anahtar ve sınır dışı değer reddedilir.

Güvenlik sınırları (12 GB RAM bütçesi, %85 sistem RAM eşiği, tek model/tek çıkarım) burada
yalnızca aşağı yönde ayarlanabilir; yukarı yönde değer verilirse ALODBE başlamaz.
"""
from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

HARD_RAM_BUDGET_GB = 12.0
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
    "backup": {"hour": 3, "keep": 14},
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
