"""ALODBE-Native-AI dağıtım paketini (zip) oluşturur.

Kullanım: python tools/build_package.py --wheelhouse <windows tekerlek klasörü> [--out dist]
- PowerShell betikleri Windows PowerShell 5.1 için UTF-8 BOM ile yazılır.
- __pycache__ ve model dosyaları pakete girmez.
- Tüm dosyaların SHA256 özetleri SHA256SUMS.txt içine yazılır (install.ps1 doğrular).
"""
from __future__ import annotations

import argparse
import hashlib
import shutil
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from alodbe import VERSION  # noqa: E402

NAME = "ALODBE-PERSONAL-AI-V2-COMMERCE-HUNTER-COMPLETE"
UPPER = {"install.ps1", "update.ps1", "start.ps1", "stop.ps1", "healthcheck.ps1", "train.ps1", "backup.ps1", "rollback.ps1"}  # Windows adları büyük/küçük harf ayırmaz
INCLUDE = ["alodbe", "tests", "config", "scripts", "tools", "academy_src", "docs", "healthcheck.ps1", "train.ps1", "rollback.ps1", "install.ps1", "update.ps1", "remote-access.ps1", "start.ps1", "stop.ps1", "uninstall.ps1",
           "backup.ps1", "diagnose.ps1", "requirements.txt", "requirements.lock", "requirements-browser.lock", "requirements-ml.lock", "requirements-voice.lock", "README.md", "CHANGELOG.md",
           "SECURITY.md", "TEST_REPORT.md", "LICENSE-NOTICES.md", ".gitignore"]
SKIP_SUFFIX = {".pyc", ".gguf", ".part"}
SKIP_DIRS = {"__pycache__", "e2e"}  # tarayıcı testi Node/Playwright gerektirir; depoda kalır, pakete girmez


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--wheelhouse", required=True)
    parser.add_argument("--out", default=str(ROOT / "dist"))
    args = parser.parse_args()
    wheels = sorted(Path(args.wheelhouse).glob("*.whl"))
    if not wheels:
        raise SystemExit("wheelhouse boş")
    out = Path(args.out)
    stage = out / NAME
    if stage.exists():
        shutil.rmtree(stage)
    stage.mkdir(parents=True)
    for item in INCLUDE:
        src = ROOT / item
        if src.is_dir():
            for path in sorted(src.rglob("*")):
                if path.is_file() and not SKIP_DIRS & set(path.parts) and path.suffix not in SKIP_SUFFIX:
                    copy(path, stage / path.relative_to(ROOT))
        else:
            name = item[:-4].upper() + ".ps1" if item in UPPER else item
            copy(src, stage / name)
    (stage / "wheelhouse").mkdir()
    for wheel in wheels:
        shutil.copy2(wheel, stage / "wheelhouse" / wheel.name)
    files = sorted(p for p in stage.rglob("*") if p.is_file())
    lines = [f"{sha256(p)}  {p.relative_to(stage).as_posix()}" for p in files]
    (stage / "SHA256SUMS.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    target = out / f"{NAME}.zip"
    target.unlink(missing_ok=True)
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for path in sorted(p for p in stage.rglob("*") if p.is_file()):
            archive.write(path, f"ALODBE-V{VERSION}/{path.relative_to(stage).as_posix()}")
    print(f"{target}  {target.stat().st_size} bayt  sha256={sha256(target)}  dosya={len(files) + 1}")
    return 0


def copy(src: Path, dst: Path):
    dst.parent.mkdir(parents=True, exist_ok=True)
    if src.suffix.lower() == ".ps1":
        text = src.read_text(encoding="utf-8-sig").replace("\r\n", "\n").replace("\n", "\r\n")
        dst.write_bytes(b"\xef\xbb\xbf" + text.encode("utf-8"))
    else:
        shutil.copy2(src, dst)


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


if __name__ == "__main__":
    sys.exit(main())
