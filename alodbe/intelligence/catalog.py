"""Aday GGUF modeller ve indirme (yalnızca kullanıcı onayıyla).

Kaynak kod paketinde model dosyası yoktur. İndirme yalnızca kullanıcı lisansı açıkça kabul
edince başlar; dosya adı, kaynak, lisans ve SHA256 özeti modelin yanına .json olarak yazılır.
Not: Aşağıdaki depo/dosya adları paket hazırlanırken internetten doğrulanamamıştır. İndirme 404
verirse modeli kaynağından elle indirip models klasörüne koyabilirsiniz; ALODBE her .gguf
dosyasını tanır ve tek bir model ailesine bağlı değildir.
"""
from __future__ import annotations

import hashlib
import json
import os
import threading
import time
import urllib.error
import urllib.request
from dataclasses import asdict, dataclass
from pathlib import Path


@dataclass(frozen=True)
class CatalogModel:
    id: str
    name: str
    family: str
    parameters: str
    repo: str
    file: str
    license: str
    license_url: str
    approx_size_gb: float
    notes: str

    @property
    def url(self) -> str:
        return f"https://huggingface.co/{self.repo}/resolve/main/{self.file}"


CATALOG: tuple[CatalogModel, ...] = (
    CatalogModel("qwen3-4b", "Qwen3 4B (Q4_K_M)", "Qwen3", "4B", "Qwen/Qwen3-4B-GGUF", "Qwen3-4B-Q4_K_M.gguf",
                 "Apache-2.0", "https://www.apache.org/licenses/LICENSE-2.0", 2.5,
                 "Önerilen başlangıç modeli: çok dilli, Türkçe destekli. Düşünme modu ALODBE'de kapalıdır."),
    CatalogModel("qwen2.5-1.5b", "Qwen2.5 1.5B Instruct (Q4_K_M)", "Qwen2.5", "1.5B", "Qwen/Qwen2.5-1.5B-Instruct-GGUF",
                 "qwen2.5-1.5b-instruct-q4_k_m.gguf", "Apache-2.0", "https://www.apache.org/licenses/LICENSE-2.0",
                 1.1, "En hafif seçenek; hızlıdır, Türkçe kalitesi 4B modellerden düşüktür."),
    CatalogModel("phi-4-mini", "Phi-4 mini Instruct (Q4_K_M)", "Phi-4", "3.8B", "unsloth/Phi-4-mini-instruct-GGUF",
                 "Phi-4-mini-instruct-Q4_K_M.gguf", "MIT", "https://opensource.org/license/mit", 2.5,
                 "Çok dilli; Türkçe kalitesi 'benchmark' ile ölçülmelidir."),
    CatalogModel("llama-3.2-3b", "Llama 3.2 3B Instruct (Q4_K_M)", "Llama 3.2", "3B",
                 "bartowski/Llama-3.2-3B-Instruct-GGUF", "Llama-3.2-3B-Instruct-Q4_K_M.gguf",
                 "Llama 3.2 Community License", "https://www.llama.com/llama3_2/license/", 2.0,
                 "Lisans kabul kullanım politikası içerir; Türkçe resmi olarak desteklenen diller arasında değildir."),
)


def find(model_id: str) -> CatalogModel:
    for item in CATALOG:
        if item.id == model_id:
            return item
    raise KeyError(f"Katalogda olmayan model: {model_id}")


def catalog() -> list[dict]:
    return [asdict(item) | {"url": item.url} for item in CATALOG]


class Downloader:
    """Tek seferde tek indirme; ilerleme panelden izlenir."""

    def __init__(self, models_dir: Path):
        self.models_dir = Path(models_dir)
        self.state: dict = {"status": "idle"}
        self._lock = threading.Lock()

    def start(self, model_id: str, accepted_license: str, approved_by: str = "panel") -> dict:
        item = find(model_id)
        if accepted_license != item.license:
            raise PermissionError(f"İndirme için '{item.license}' lisansını açıkça kabul etmelisiniz")
        if not self._lock.acquire(blocking=False):
            raise RuntimeError("Başka bir indirme sürüyor")
        self.state = {"status": "starting", "model": item.id, "file": item.file, "downloaded": 0, "total": None}
        threading.Thread(target=self._run, args=(item, approved_by), daemon=True, name="alodbe-download").start()
        return self.state

    def _run(self, item: CatalogModel, approved_by: str):
        try:
            self.download(item, approved_by)
        except Exception as exc:  # İndirme hatası panelde gösterilir.
            self.state |= {"status": "error", "error": str(exc)}
        finally:
            self._lock.release()

    def download(self, item: CatalogModel, approved_by: str) -> Path:
        self.models_dir.mkdir(parents=True, exist_ok=True)
        target = self.models_dir / item.file
        if target.exists():
            self.state |= {"status": "done", "note": "Model zaten mevcut"}
            return target
        part = target.with_suffix(target.suffix + ".part")
        digest = hashlib.sha256()
        request = urllib.request.Request(item.url, headers={"User-Agent": "ALODBE-Native-AI/1.0"})
        self.state |= {"status": "downloading"}
        try:
            with urllib.request.urlopen(request, timeout=60) as resp, part.open("wb") as out:
                total = resp.headers.get("Content-Length")
                expected = (resp.headers.get("X-Linked-ETag") or resp.headers.get("ETag") or "").strip('"')
                self.state["total"] = int(total) if total else None
                while chunk := resp.read(1024 * 1024):
                    out.write(chunk)
                    digest.update(chunk)
                    self.state["downloaded"] += len(chunk)
        except (urllib.error.URLError, OSError) as exc:
            part.unlink(missing_ok=True)
            raise RuntimeError(f"İndirme başarısız: {exc}. Modeli elle indirip models klasörüne koyabilirsiniz.") \
                from exc
        sha = digest.hexdigest()
        if len(expected) == 64 and expected != sha:
            part.unlink(missing_ok=True)
            raise RuntimeError("İndirilen dosyanın SHA256 özeti kaynakla uyuşmuyor; dosya silindi")
        os.replace(part, target)
        meta = {"id": item.id, "name": item.name, "source": item.url, "license": item.license,
                "license_url": item.license_url, "sha256": sha, "source_sha256_checked": len(expected) == 64,
                "downloaded_at": time.strftime("%Y-%m-%dT%H:%M:%S"), "approved_by": approved_by}
        target.with_suffix(target.suffix + ".json").write_text(json.dumps(meta, ensure_ascii=False, indent=2),
                                                                encoding="utf-8")
        self.state |= {"status": "done", "sha256": sha}
        return target
