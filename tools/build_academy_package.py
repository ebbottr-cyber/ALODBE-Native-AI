"""Uygulama sürümüne göre adlandırılmış Akademi paketini oluşturur.

Kullanım: python tools/build_academy_package.py --wheelhouse <windows tekerlek klasörü> [--out dist]

İçerik (ALODBE-ACADEMY-V2/):
  install.ps1, verify.ps1, rollback.ps1      academy_package/ içinden (UTF-8 BOM + CRLF, Windows PowerShell 5.1)
  TRAINING-REPORT.md, TEST-RESULTS.md        academy_package/ içinden (gerçek sayılar ve gerçek test sonuçları)
  manifest.json                              derleme aracının ürettiği manifest + uygulama bilgisi
  academy/packs/*.json, academy/exams/*.json ajan başına eğitim veri setleri ve AYRI sınav dosyaları
  app/ALODBE-Native-AI-V<sürüm>/             uygulama paketi (tools/build_package.py; kendi SHA256SUMS.txt'si ile)
  checksums.sha256                           kendisi hariç bütün dosyaların SHA-256 özetleri
"""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from alodbe import VERSION  # noqa: E402
from tools.build_package import NAME as APP_NAME, copy, sha256  # noqa: E402

NAME = "ALODBE-ACADEMY-V2"
SCRIPTS = ["30-Gunluk-Egitim.md", "install.ps1", "verify.ps1", "rollback.ps1", "TRAINING-REPORT.md", "TEST-RESULTS.md"]


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--wheelhouse", required=True)
    parser.add_argument("--out", default=str(ROOT / "dist"))
    args = parser.parse_args()
    out = Path(args.out)
    stage = out / NAME
    if stage.exists():
        shutil.rmtree(stage)
    (stage / "app").mkdir(parents=True)

    work = out / "_app"
    subprocess.run([sys.executable, str(ROOT / "tools" / "build_package.py"), "--wheelhouse", args.wheelhouse,
                    "--out", str(work)], check=True)
    shutil.copytree(work / APP_NAME, stage / "app" / APP_NAME)
    shutil.rmtree(work)

    academy = stage / "academy"
    subprocess.run([sys.executable, str(ROOT / "tools" / "build_academy.py"), str(ROOT / "academy_src"), str(academy)],
                   check=True)
    manifest = json.loads((academy / "manifest.json").read_text(encoding="utf-8"))
    (academy / "manifest.json").unlink()
    manifest["files"] = {f"academy/{k}": v for k, v in manifest["files"].items()}
    manifest["app"] = {"name": APP_NAME, "version": VERSION, "path": f"app/{APP_NAME}"}
    manifest["notes"] = ["Eğitim kayıtları onay bekler; kullanıcı onayı olmadan etkin hafızaya girmez.",
                         "Model ağırlıkları değişmez; bu bir fine-tuning işlemi değildir.",
                         "İçerik yapay zekâ tarafından genel bilgiyle hazırlandı; kaynaklardan birebir doğrulanmadı."]
    (stage / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    for name in SCRIPTS:
        copy(ROOT / "academy_package" / name, stage / name)

    files = sorted(p for p in stage.rglob("*") if p.is_file())
    lines = [f"{sha256(p)}  {p.relative_to(stage).as_posix()}" for p in files]
    (stage / "checksums.sha256").write_text("\n".join(lines) + "\n", encoding="utf-8")
    target = out / f"{APP_NAME}-Akademi.zip"
    target.unlink(missing_ok=True)
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for path in sorted(p for p in stage.rglob("*") if p.is_file()):
            archive.write(path, f"{NAME}/{path.relative_to(stage).as_posix()}")
    print(f"{target}  {target.stat().st_size} bayt  sha256={sha256(target)}  dosya={len(files) + 1}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
