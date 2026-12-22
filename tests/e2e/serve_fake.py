"""Tarayıcı (Playwright) testi için yerel sunucu: gerçek Core + gerçek web uygulaması, yalnızca dil modeli
sahte motordur (görev planı ve cevaplar belirlenimlidir). Kullanım: python -m tests.e2e.serve_fake PORT [TS_ADI ŞİFRE]"""
import os
import shutil
import sys
import tempfile
import time
from pathlib import Path

import uvicorn

from alodbe import config as config_mod
from alodbe.core import Core
from alodbe.web.app import create_app


def scripted_chat(messages, max_tokens=None, temperature=None, preview=None):
    """Plan istemine uzman ataması, diğer istemlere kısa cevap verir; adımlar gözle izlenebilsin diye yavaştır."""
    prompt = messages[-1]["content"]
    time.sleep(1.5)
    if "alt göreve ayır" in prompt:
        text = "1. [berna] Konuyu araştır\n2. [arin] Maliyeti hesapla"
    elif "oplantı" in prompt:
        text = "Karar: plan uygulanacak."
    else:
        text = "Merhaba, buradayım. İşi tamamladım."
    return {"text": text, "latency_ms": 1500, "model": "sahte-e2e.gguf", "finish_reason": "stop", "tokens": 8}


def main():
    port = int(sys.argv[1])
    root = Path(tempfile.mkdtemp(prefix="alodbe-e2e-"))
    (root / "config").mkdir()
    text = f"[server]\nport = {port}\n"
    if len(sys.argv) >= 4:  # uzaktan erişim testi: python -m tests.e2e.serve_fake PORT TAILSCALE_ADI ŞİFRE
        from alodbe.web.remote import hash_password
        text += f'[remote]\nenabled = true\nhosts = ["{sys.argv[2]}"]\npassword_hash = "{hash_password(sys.argv[3])}"\n'
    (root / "config" / "alodbe.toml").write_text(text, encoding="utf-8")
    config = config_mod.load(root=root)
    core = Core(config)
    # Gerçek motor nesnesi kalır (durum/sağlık uçları gerçek); yalnızca metin üretimi betiklenir.
    core.engine.runtime_available = lambda: True
    core.engine.default_model = lambda: "sahte-e2e.gguf"
    core.engine.chat = scripted_chat
    core.tasks.start()
    core.training.start()
    core.commerce.start()
    academy = os.environ.get("ALODBE_E2E_ACADEMY")
    if academy:  # Akademi V2 e2e: derlenmiş paket içe aktarılır (onay bekler)
        core.training.import_dir(Path(academy))
    try:
        uvicorn.run(create_app(core), host="127.0.0.1", port=port, log_level="warning")
    finally:
        core.commerce.stop()
        core.tasks.stop()
        core.training.stop()
        core.memory.close()
        shutil.rmtree(root, ignore_errors=True)


if __name__ == "__main__":
    main()
