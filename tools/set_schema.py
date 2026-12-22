"""rollback.ps1 yardımcısı: şema 4 veritabanını, HİÇBİR satırı silmeden, şema 3 bekleyen eski sürüme açar.

Şema 4 yalnızca commerce_* tabloları ekler; eski sürüm bunları görmezden gelir. Yeniden güncellemede göç
aynı tabloları korur (CREATE ... IF NOT EXISTS). Kullanım: python -I tools/set_schema.py <veritabanı>
"""
import sqlite3
import sys


def main(path: str) -> int:
    db = sqlite3.connect(f"file:{path}?mode=rw", uri=True)
    try:
        version = db.execute("PRAGMA user_version").fetchone()[0]
        if version == 4:
            db.execute("PRAGMA user_version=3")
            db.commit()
        elif version != 3:
            print(f"Beklenmeyen şema: {version}")
            return 1
        print(db.execute("PRAGMA integrity_check").fetchone()[0])
        return 0
    finally:
        db.close()


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
