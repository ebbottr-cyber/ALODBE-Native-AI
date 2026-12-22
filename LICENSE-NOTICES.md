# Üçüncü taraf bileşenler

| Bileşen | Lisans | Not |
|---|---|---|
| llama.cpp (ggml-org) | MIT | Kurulumda resmi GitHub sürümünden indirilir; pakete dahil değildir |
| FastAPI | MIT | wheelhouse |
| Starlette | BSD-3-Clause | wheelhouse |
| Uvicorn | BSD-3-Clause | wheelhouse |
| Pydantic / pydantic-core | MIT | wheelhouse |
| psutil | BSD-3-Clause | wheelhouse |
| openpyxl, et_xmlfile | MIT | wheelhouse |
| Pillow | MIT-CMU (HPND) | wheelhouse |
| Playwright, Chromium | Apache-2.0, BSD-3-Clause ve diğerleri | İsteğe bağlı (`-WithBrowser`); pakete dahil değildir |
| LightGBM, River, NumPy, SciPy | MIT, BSD-3-Clause | İsteğe bağlı (`-WithML`); pakete dahil değildir |
| sherpa-onnx, ONNX Runtime, NumPy | Apache-2.0, MIT, BSD-3-Clause | İsteğe bağlı (`-WithVoice`); pakete dahil değildir |
| espeak-ng (sherpa-onnx içinde ve ses modelinin verisinde) | GPL-3.0 | İsteğe bağlı (`-WithVoice`); pakete dahil değildir, kaynağından indirilir |
| Ses modelleri: Omnilingual ASR 300M, Whisper small, Silero VAD, Piper tr_TR-fahrettin | Apache-2.0, MIT, MIT, CC0 (ses verisi) | İsteğe bağlı (`-WithVoice`); pakete dahil değildir |
| anyio, idna, h11, click, typing-extensions, typing-inspection, annotated-types, annotated-doc, opentelemetry-api | MIT / BSD / Apache-2.0 / PSF | wheelhouse (lisans metinleri her tekerleğin içindedir) |

Model dosyaları pakete dahil değildir. Her modelin lisansı indirme öncesinde gösterilir ve
`models\<dosya>.gguf.json` içine kaydedilir.
