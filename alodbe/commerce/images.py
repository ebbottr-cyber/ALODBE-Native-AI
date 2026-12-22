"""Image Matcher: dHash + renk imzasıyla yerel görsel eşleştirme. Büyük görsel modeli kullanmaz."""
from __future__ import annotations

import io
from pathlib import Path

MAX_PIXELS = 40_000_000


def load(data: bytes):
    import warnings
    from PIL import Image
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            image = Image.open(io.BytesIO(data), formats=("JPEG", "PNG", "WEBP", "GIF"))
            if image.width * image.height > MAX_PIXELS:
                raise ValueError("Görsel çok büyük")
            return image.convert("RGB")
    except ValueError:
        raise
    except Exception as exc:  # Pillow bozuk dosyada farklı hata türleri yükseltir.
        raise ValueError("Görsel okunamadı") from exc


def signature(image) -> str:
    """16 haneli dHash + 4x4 renk ızgarası (48 bayt)."""
    gray = image.convert("L").resize((9, 8))
    px = list(gray.tobytes())
    bits = 0
    for y in range(8):
        for x in range(8):
            bits = bits << 1 | (px[y * 9 + x] > px[y * 9 + x + 1])
    return f"{bits:016x}" + image.resize((4, 4)).tobytes().hex()


def similarity(a: str, b: str) -> float:
    """0-1. dHash yakınlığı %70, renk yakınlığı %30."""
    if not a or not b or len(a) != len(b):
        return 0.0
    distance = (int(a[:16], 16) ^ int(b[:16], 16)).bit_count()
    ca, cb = bytes.fromhex(a[16:]), bytes.fromhex(b[16:])
    color = 1 - sum(abs(x - y) for x, y in zip(ca, cb)) / (255 * len(ca))
    return max(0.0, 1 - distance / 32) * 0.7 + color * 0.3


def save_thumb(image, path: Path):
    path.parent.mkdir(parents=True, exist_ok=True)
    thumb = image.copy()
    thumb.thumbnail((320, 320))
    thumb.save(path, "JPEG", quality=80)
