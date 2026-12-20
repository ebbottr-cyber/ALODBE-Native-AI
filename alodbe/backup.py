"""Otomatik ve elle yedekleme: SQLite çevrimiçi yedek API'si + yapılandırma + model meta dosyaları.

Model .gguf dosyaları yedeğe alınmaz (büyük ve yeniden indirilebilir); kaynak/lisans/özet
bilgileri .json meta dosyalarıyla yedeklenir.
"""
from __future__ import annotations

import shutil
import time
import zipfile
from pathlib import Path


def create_backup(memory, config, reason: str = "manual") -> Path:
    backups = config.data_dir / "backups"
    backups.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    work = backups / f".tmp-{stamp}"
    work.mkdir()
    try:
        memory.backup_to(work / "alodbe.sqlite3")
        target = backups / f"alodbe-backup-{stamp}-{reason}.zip"
        with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as archive:
            archive.write(work / "alodbe.sqlite3", "data/alodbe.sqlite3")
            if config.source and config.source.exists():
                archive.write(config.source, "config/alodbe.toml")
            for meta in sorted(config.models_dir.glob("*.gguf.json")) if config.models_dir.exists() else []:
                archive.write(meta, f"models/{meta.name}")
    finally:
        shutil.rmtree(work, ignore_errors=True)
    prune(backups, config.backup_keep)
    memory.set_maintenance("last_backup", str(time.time()))
    memory.set_maintenance("last_backup_path", str(target))
    return target


def prune(backups: Path, keep: int):
    files = sorted(backups.glob("alodbe-backup-*.zip"), key=lambda p: p.stat().st_mtime, reverse=True)
    for old in files[keep:]:
        old.unlink(missing_ok=True)


def list_backups(config) -> list[dict]:
    backups = config.data_dir / "backups"
    if not backups.exists():
        return []
    return [{"file": p.name, "size_bytes": p.stat().st_size, "modified": p.stat().st_mtime}
            for p in sorted(backups.glob("alodbe-backup-*.zip"), key=lambda p: p.stat().st_mtime, reverse=True)]
