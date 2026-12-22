"""Yerel ses modelleri: sabit adres, boyut ve SHA256 ile indirilir. Yalnızca yönetici komutu çağırır."""
from __future__ import annotations

import hashlib
import shutil
import tarfile
import tempfile
import urllib.request
from pathlib import Path

BASE = "https://github.com/k2-fsa/sherpa-onnx/releases/download/"
FAST, FULL, SAY = "omnilingual-300m-int8", "whisper-small-int8", "piper-tr-fahrettin"
MODELS = [
    {"id": "silero-vad", "use": "konuşma var mı", "license": "MIT", "url": BASE + "asr-models/silero_vad.onnx",
     "size": 643854, "sha256": "9e2449e1087496d8d4caba907f23e0bd3f78d91fa552479bb9c23ac09cbb1fd6", "files": ["silero_vad.onnx"]},
    {"id": FAST, "use": "uyandırma adı ve hızlı komut", "license": "Apache-2.0",
     "url": BASE + "asr-models/sherpa-onnx-omnilingual-asr-1600-languages-300M-ctc-int8-2025-11-12.tar.bz2",
     "size": 292571207, "sha256": "cdcd0559c7c73efed54209a926e321afc914d046c5fdbf3665f00dc78180e5ed", "files": ["model.int8.onnx", "tokens.txt"]},
    {"id": FULL, "use": "serbest cümle ve doğrulama", "license": "MIT", "url": BASE + "asr-models/sherpa-onnx-whisper-small.tar.bz2",
     "size": 639387718, "sha256": "486a46afbb7ba798507190ffe02fea2dd726049af212e774537efac6afb210a6", "files": ["small-encoder.int8.onnx", "small-decoder.int8.onnx", "small-tokens.txt"]},
    {"id": SAY, "use": "Türkçe konuşma", "license": "CC0 (ses verisi)", "url": BASE + "tts-models/vits-piper-tr_TR-fahrettin-medium.tar.bz2",
     "size": 67212827, "sha256": "2ee3c18b5dc0a5faf913f995b027163befa6e7a6ad2f5c6b8a2e99fe1aad8b6d", "files": ["tr_TR-fahrettin-medium.onnx", "tokens.txt", "espeak-ng-data/"]},
]


def installed(root: Path, model: dict) -> bool:
    folder = Path(root) / model["id"]
    return (folder / ".ok").exists() and all((folder / f).exists() for f in model["files"])


def missing(root: Path) -> list[str]:
    return [m["id"] for m in MODELS if not installed(root, m)]


def _wanted(name: str, files: list[str]) -> str | None:
    """Arşivdeki 'klasör/dosya' yolunu hedef ada çevirir; listede yoksa None."""
    inner = name.removeprefix("./").partition("/")[2]
    return inner if inner and any(inner == f or (f.endswith("/") and inner.startswith(f)) for f in files) else None


def unpack(archive: Path, folder: Path, files: list[str]) -> None:
    with tarfile.open(archive, "r|bz2") as tar:
        for member in tar:
            inner = _wanted(member.name, files)
            if inner and member.isfile():
                member.name = inner
                tar.extract(member, folder, filter="data")


def install(root: Path, report=print, opener=urllib.request.urlopen, models=None) -> None:
    root = Path(root)
    root.mkdir(parents=True, exist_ok=True)
    for model in models or MODELS:
        if installed(root, model):
            report(f"{model['id']}: kurulu")
            continue
        need = model["size"] * 3
        if shutil.disk_usage(root).free < need:
            raise RuntimeError(f"{model['id']} için {need / 1e9:.1f} GB boş disk gerekli")
        report(f"{model['id']}: indiriliyor ({model['size'] / 1e6:.0f} MB)")
        with tempfile.TemporaryDirectory(dir=root, prefix=".indir-") as tmp:
            part, digest, total = Path(tmp) / "part", hashlib.sha256(), 0
            with opener(model["url"], timeout=60) as response, part.open("wb") as out:
                while chunk := response.read(1 << 20):
                    total += len(chunk)
                    if total > model["size"]:
                        break
                    digest.update(chunk)
                    out.write(chunk)
            if total != model["size"] or digest.hexdigest() != model["sha256"]:
                raise RuntimeError(f"{model['id']}: boyut veya SHA256 uyuşmuyor; dosya kullanılmadı")
            stage = Path(tmp) / "stage"
            stage.mkdir()
            if model["url"].endswith(".bz2"):
                unpack(part, stage, model["files"])
            else:
                part.replace(stage / model["files"][0])
            (stage / ".ok").write_text(model["sha256"], encoding="ascii")
            target = root / model["id"]
            if not all((stage / f).exists() for f in model["files"]):
                raise RuntimeError(f"{model['id']}: arşivde beklenen dosya yok")
            if target.exists():
                shutil.rmtree(target)
            stage.replace(target)
        report(f"{model['id']}: hazır")
