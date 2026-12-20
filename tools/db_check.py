"""ALODBE veritabanı denetimi (yalnızca standart kütüphane; güncellemeden önce eski Python ile de çalışır).

Kullanım:
  python -I tools/db_check.py VERITABANI                  -> JSON: bütünlük, şema, tablo sayıları
  python -I tools/db_check.py VERITABANI --compare ONCE.json -> sonra >= önce değilse çıkış kodu 1 (veri kaybı)

Veritabanı salt okunur açılır; hiçbir şey yazılmaz.
"""
from __future__ import annotations

import json
import sqlite3
import sys
from pathlib import Path

SKIP_PREFIX = ("sqlite_", "facts_fts")  # iç tablolar ve FTS gölge tabloları


def inspect(path: Path) -> dict:
    if not path.is_file():
        raise SystemExit(f"Veritabanı bulunamadı: {path}")
    db = sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True)
    try:
        integrity = db.execute("PRAGMA integrity_check").fetchone()[0]
        version = db.execute("PRAGMA user_version").fetchone()[0]
        tables = [r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")
                  if not r[0].startswith(SKIP_PREFIX)]
        counts = {t: db.execute(f'SELECT count(*) FROM "{t}"').fetchone()[0] for t in tables}
        active_facts = db.execute("SELECT count(*) FROM facts WHERE active=1").fetchone()[0] if "facts" in counts else 0
    finally:
        db.close()
    return {"path": str(path), "integrity": integrity, "schema": version, "counts": counts, "active_facts": active_facts}


def compare(before: dict, after: dict) -> list[str]:
    problems = []
    if after["integrity"] != "ok":
        problems.append(f"bütünlük: {after['integrity']}")
    for table, n in before["counts"].items():
        if table not in after["counts"]:
            problems.append(f"{table} tablosu kayboldu")
        elif after["counts"][table] < n:
            problems.append(f"{table}: {n} -> {after['counts'][table]} (kayıt azaldı)")
    if after["active_facts"] < before["active_facts"]:
        problems.append(f"etkin bilgi: {before['active_facts']} -> {after['active_facts']}")
    return problems


def main(argv: list[str]) -> int:
    # Windows'ta yönlendirilmiş çıktı ANSI kod sayfası kullanır; JSON ASCII kaçışlı yazılır (Türkçe karakter çökmesi olmaz).
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="backslashreplace")
    if not argv:
        print(__doc__)
        return 2
    report = inspect(Path(argv[0]))
    if len(argv) >= 3 and argv[1] == "--compare":
        before = json.loads(Path(argv[2]).read_text(encoding="utf-8-sig"))
        report["problems"] = compare(before, report)
        print(json.dumps(report))
        return 1 if report["problems"] else 0
    print(json.dumps(report))
    return 0 if report["integrity"] == "ok" else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
