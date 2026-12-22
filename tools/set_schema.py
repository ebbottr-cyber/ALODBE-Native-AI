"""rollback.ps1 yardımcısı: veritabanını, HİÇBİR satırı silmeden, şema 3 veya 4 bekleyen eski sürüme açar.

Şema 4 yalnızca commerce_*, şema 5 yalnızca assistant_* tabloları ekler; eski sürüm bunları görmezden gelir. Yeniden güncellemede göç
aynı tabloları korur (CREATE ... IF NOT EXISTS). Kullanım: python -I tools/set_schema.py <veritabanı> <hedef şema: 3 veya 4>
"""
import sqlite3
import sys


def main(path: str, target: int = 3) -> int:
    if target not in (3, 4, 5):
        print(f"Desteklenmeyen hedef: {target}")
        return 1
    db = sqlite3.connect(f"file:{path}?mode=rw", uri=True)
    try:
        version = db.execute("PRAGMA user_version").fetchone()[0]
        if target < version <= 5:
            db.execute(f"PRAGMA user_version={target}")
            db.commit()
        elif version != target:
            print(f"Beklenmeyen şema: {version}")
            return 1
        print(db.execute("PRAGMA integrity_check").fetchone()[0])
        return 0
    finally:
        db.close()


if __name__ == "__main__":
    sys.exit(main(sys.argv[1], int(sys.argv[2]) if len(sys.argv) > 2 else 3))
