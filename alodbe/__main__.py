"""ALODBE komut satırı.

  python -m alodbe serve            Paneli ve API'yi başlatır (servis bu komutu çalıştırır)
  python -m alodbe chat             Terminalde sohbet
  python -m alodbe doctor           Yapılandırma ve kaynak denetimi (JSON)
  python -m alodbe models           Kurulu ve katalogdaki modeller
  python -m alodbe download <id>    Modeli lisans onayıyla indirir
  python -m alodbe benchmark        Türkçe kalite ölçümü
  python -m alodbe backup           Yedek alır
  python -m alodbe report           Günlük gelişim raporu
  python -m alodbe rules-digest     Güvenlik kuralları özetini yazar
  python -m alodbe migrate          Veritabanı şemasını günceller ve bütünlük/sayım raporu verir (JSON)
  python -m alodbe assistant <işlem> status | check | train [--with-model] [--count N]
  python -m alodbe commerce <işlem>  status | sources | network-on | network-off | browser-on | browser-off | train | check
  python -m alodbe voice <işlem>    status | install | test | browser-on | browser-off
  python -m alodbe upgrade-config   Yapılandırmayı yeni sürüm sınırlarına getirir (yalnızca sıkılaştırır)
"""
from __future__ import annotations

import argparse
import json
import sys

from . import VERSION
from . import config as config_module


def _core(args, job=False):
    from .core import Core, setup_logging
    cfg = config_module.load(args.config, args.root)
    setup_logging(cfg)
    return Core(cfg, apply_job_limit=job)


def cmd_serve(args):
    import uvicorn
    from .web.app import create_app
    core = _core(args, job=True)
    core.start_background()
    try:
        uvicorn.run(create_app(core, on_shutdown=core.close), host=core.config.host, port=core.config.port, log_level="warning",
                    access_log=False, server_header=False)
    finally:
        core.close()


def cmd_chat(args):
    core = _core(args)
    conversation = None
    print(f"ALODBE {VERSION} — çıkmak için boş satır. Komutlar için /yardım")
    try:
        while True:
            try:
                text = input("Siz: ").strip()
            except EOFError:
                break
            if not text:
                break
            result = core.agent.chat(text, conversation)
            conversation = result["conversation_id"]
            print(f"ALODBE: {result['reply']}\n")
    finally:
        core.close()


def cmd_doctor(args):
    core = _core(args)
    try:
        report = {"health": core.health(), "modules": core.modules(), "engine": core.engine.status(),
                  "guardian": core.guardian.resources(), "rules_sha256": core.guardian.digest}
        print(json.dumps(report, ensure_ascii=False, indent=2, default=str))
        return 0 if report["health"]["status"] == "ok" else 1
    finally:
        core.close()


def cmd_models(args):
    from .intelligence.catalog import catalog
    core = _core(args)
    try:
        print("Kurulu modeller:")
        for item in core.engine.installed_models() or [{"file": "(yok)", "size_bytes": 0}]:
            print(f"  {item['file']}  {item['size_bytes'] / 1024 ** 3:.2f} GB")
        print("\nKatalog (indirme lisans onayı ister):")
        for item in catalog():
            print(f"  {item['id']:<14} {item['name']:<36} ~{item['approx_size_gb']} GB  lisans: {item['license']}")
    finally:
        core.close()


def cmd_download(args):
    from .intelligence.catalog import Downloader, find
    cfg = config_module.load(args.config, args.root)
    item = find(args.model)
    print(f"Model   : {item.name}\nKaynak  : {item.url}\nLisans  : {item.license} ({item.license_url})\n"
          f"Boyut   : ~{item.approx_size_gb} GB\nNot     : {item.notes}")
    if args.accept_license != item.license:
        answer = input(f"Lisansı kabul edip indirmek için lisans adını aynen yazın ({item.license}): ").strip()
        if answer != item.license:
            print("Onay verilmedi; indirme yapılmadı.")
            return 2
    path = Downloader(cfg.models_dir).download(item, approved_by="cli")
    print(f"İndirildi: {path}")
    return 0


def cmd_benchmark(args):
    from .intelligence import benchmark
    core = _core(args)
    try:
        summary = benchmark.run(core.engine, core.memory)
        print(json.dumps({k: v for k, v in summary.items() if k != "results"}, ensure_ascii=False, indent=2))
        for row in summary["results"]:
            print(f"- [{row['score']:.2f}] {row['soru']} → {row['cevap'][:120]!r}")
        return 0
    finally:
        core.close()


def cmd_backup(args):
    from .backup import create_backup
    core = _core(args)
    try:
        print(create_backup(core.memory, core.config, args.reason))
        return 0
    finally:
        core.close()


def cmd_report(args):
    core = _core(args)
    try:
        print(core.academy.daily_report()["content"])
        return 0
    finally:
        core.close()


def cmd_rules_digest(args):
    from .guardian.guardian import rules_digest
    print(rules_digest())
    return 0


def cmd_migrate(args):
    from .memory.store import Memory, SCHEMA_VERSION
    cfg = config_module.load(args.config, args.root)
    memory = Memory(cfg.database)
    try:
        report = {"schema": memory.one("PRAGMA user_version")["user_version"], "expected": SCHEMA_VERSION,
                  "migrated_from": memory.migrated_from, "integrity": memory.one("PRAGMA integrity_check")["integrity_check"],
                  "counts": memory.counts()}
    finally:
        memory.close()
    print(json.dumps(report))  # ASCII: Windows kod sayfasından bağımsız
    return 0 if report["integrity"] == "ok" and report["schema"] == SCHEMA_VERSION else 1


def cmd_upgrade_config(args):
    cfg_path = config_module.Path(args.config) if args.config else \
        config_module.Path(args.root or ".").resolve() / "config" / "alodbe.toml"
    changes = config_module.upgrade_file(cfg_path)
    config_module.load(args.config, args.root)  # doğrulama
    print(json.dumps({"file": str(cfg_path), "changes": changes}))  # ASCII: Windows kod sayfasından bağımsız
    return 0


def cmd_remote(args):
    """Telefondan erişim ayarı. Şifre komut satırında değil, standart girdiden (tek satır) okunur."""
    from .web.remote import hash_password
    cfg_path = config_module.Path(args.config) if args.config else \
        config_module.Path(args.root or ".").resolve() / "config" / "alodbe.toml"
    current = config_module.load(args.config, args.root).raw["remote"]
    if args.action == "enable":
        if not args.host:
            raise config_module.ConfigError("--host gerekli (Tailscale adı)")
        if args.keep_password and current["password_hash"]:
            digest = current["password_hash"]
        else:
            # Bayt olarak okunur ve UTF-8 çözülür: Windows kod sayfasından bağımsız (remote-access.ps1 UTF-8 gönderir).
            password = sys.stdin.buffer.readline().decode("utf-8-sig").rstrip("\r\n")
            digest = hash_password(password)
        config_module.write_remote(cfg_path, True, [args.host], digest, args.session_hours)
    elif args.action == "disable":
        config_module.write_remote(cfg_path, False, current["hosts"], current["password_hash"], current["session_hours"])
    remote = config_module.load(args.config, args.root).raw["remote"]
    print(json.dumps({"enabled": remote["enabled"], "hosts": remote["hosts"],
                      "password_set": bool(remote["password_hash"]), "session_hours": remote["session_hours"]}))
    return 0


def cmd_academy(args):
    """Akademi V2 paketleri: içe aktarma (onay bekler), durum, onay/ret, geri alma. Sınavlar panelden çalışır."""
    from .core import Core
    cfg = config_module.load(args.config, args.root)
    core = Core(cfg)
    training = core.training  # sınav iş parçacığı başlatılmaz; yalnızca veritabanı işlemleri
    try:
        if args.action == "import":
            if not args.path:
                raise config_module.ConfigError("academy import KLASÖR gerekli")
            result = training.import_dir(config_module.Path(args.path))
            out = {"added_items": result["added_items"], "added_questions": result["added_questions"],
                   "packs": {p["pack"]: {"added": p["added"], "skipped": p["skipped"]} for p in result["packs"]}}
        elif args.action == "status":
            out = training.status() | {"packs_detail": [
                {"id": p["id"], "agent": p["agent"], "status": p["status"], "items": p["item_count"],
                 "pending": p["new_items"], "conflicts": p["conflicts"]} for p in training.packs()]}
        elif args.action == "approve":
            ids = args.pack or [p["id"] for p in training.packs() if p["status"] == "pending"]
            out = training.approve(ids)
        elif args.action == "reject":
            out = training.reject(args.pack)
        elif args.action == "rollback":
            out = training.rollback(args.pack or None)
        else:
            raise config_module.ConfigError(args.action)
    finally:
        core.memory.close()
    print(json.dumps(out, default=str))  # ASCII: Windows kod sayfasından bağımsız
    return 0


def cmd_assistant(args):
    """Kişisel asistan: durum, kurulum denetimi ve kendi kendine eğitim."""
    from .assistant.evaluate import self_check, train
    from .core import Core
    cfg = config_module.load(args.config, args.root)
    core = Core(cfg)
    try:
        if args.action == "status":
            status = core.assistant.study.status()
            result = {k: status[k] for k in ("enabled", "model_ready", "areas")} | {"ok": True}
        elif args.action == "check":
            result = self_check(core.assistant)
        else:
            result = train(core.assistant, args.with_model, args.count, cfg.data_dir / "reports")
        print(json.dumps(result, default=str))
        return 0 if result["ok"] else 1
    finally:
        core.close()


def cmd_commerce(args):
    """Commerce Hunter yönetimi. Ağ erişimi yalnızca buradan (yönetici) açılır; kaynak izinleri panelden verilir."""
    cfg_path = config_module.Path(args.config) if args.config else \
        config_module.Path(args.root or ".").resolve() / "config" / "alodbe.toml"
    cfg = config_module.load(args.config, args.root)
    if args.action.startswith(("network-", "browser-")):
        current, on = cfg.raw["commerce"], args.action.endswith("-on")
        network = on if args.action.startswith("network") else current["network"]
        browser = on if args.action.startswith("browser") else current["browser"]
        config_module.write_commerce(cfg_path, network, browser)
        current = config_module.load(args.config, args.root).raw["commerce"]
        print(json.dumps({"network": current["network"], "browser": current["browser"]}))
        return 0
    from .core import Core
    core = Core(cfg)
    c = core.commerce
    try:
        if args.action == "status":
            print(json.dumps(c.status(), default=str))
        elif args.action == "sources":
            sys.stdout.reconfigure(encoding="utf-8")
            print(c.source_report())
        elif args.action == "check":
            from .commerce.evaluate import self_check
            result = self_check(c)
            print(json.dumps(result))
            return 0 if result["ok"] else 1
        elif args.action == "train":
            from .commerce.evaluate import train
            result = train(c, core.engine if args.with_model else None, cfg.data_dir / "reports")
            print(json.dumps(result, default=str))
            return 0 if result["ok"] else 1
    finally:
        core.close()
    return 0


def cmd_voice(args):
    """Yerel ses: model indirme, deneme ve tarayıcı tanıma izni (yalnızca yönetici)."""
    sys.stdout.reconfigure(encoding="utf-8")
    cfg_path = config_module.Path(args.config) if args.config else \
        config_module.Path(args.root or ".").resolve() / "config" / "alodbe.toml"
    cfg = config_module.load(args.config, args.root)
    if args.action.startswith("browser-"):
        config_module.write_switches(cfg_path, "voice", {"browser_recognition": args.action == "browser-on"})
        print(json.dumps({"browser_recognition": config_module.load(args.config, args.root).raw["voice"]["browser_recognition"]}))
        return 0
    from .voice import models
    if args.action == "install":
        models.install(cfg.models_dir / "voice", lambda line: print(line, flush=True))
        return 0
    from .core import Core
    core = Core(cfg)
    try:
        if args.action == "test":
            from .voice.check import self_check
            result = self_check(core.voice)
            print(json.dumps(result, ensure_ascii=False))
            return 0 if result["ok"] else 1
        print(json.dumps(core.voice.status(), ensure_ascii=False))
    finally:
        core.close()
    return 0


def main(argv=None) -> int:
    # Windows'ta yönlendirilmiş çıktı ANSI kod sayfası kullanır; Türkçe karakter yazılamazsa çökme yerine kaçış yazılır.
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="backslashreplace")
    parser = argparse.ArgumentParser(prog="alodbe", description=f"ALODBE Native AI {VERSION}")
    parser.add_argument("--root", default=None, help="Kurulum kökü (varsayılan: ALODBE_ROOT veya çalışma klasörü)")
    parser.add_argument("--config", default=None, help="Yapılandırma dosyası")
    parser.add_argument("--version", action="version", version=VERSION)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("serve").set_defaults(func=cmd_serve)
    sub.add_parser("chat").set_defaults(func=cmd_chat)
    sub.add_parser("doctor").set_defaults(func=cmd_doctor)
    sub.add_parser("models").set_defaults(func=cmd_models)
    download = sub.add_parser("download")
    download.add_argument("model")
    download.add_argument("--accept-license", default="", help="Lisans adını aynen yazarak onay verir")
    download.set_defaults(func=cmd_download)
    sub.add_parser("benchmark").set_defaults(func=cmd_benchmark)
    backup = sub.add_parser("backup")
    backup.add_argument("--reason", default="manual")
    backup.set_defaults(func=cmd_backup)
    sub.add_parser("report").set_defaults(func=cmd_report)
    sub.add_parser("rules-digest").set_defaults(func=cmd_rules_digest)
    sub.add_parser("migrate").set_defaults(func=cmd_migrate)
    sub.add_parser("upgrade-config").set_defaults(func=cmd_upgrade_config)
    remote = sub.add_parser("remote", help="Telefondan erişim (Tailscale) ayarı")
    remote.add_argument("action", choices=["status", "enable", "disable"])
    remote.add_argument("--host", default="")
    remote.add_argument("--session-hours", type=int, default=12)
    remote.add_argument("--keep-password", action="store_true")
    remote.set_defaults(func=cmd_remote)
    academy = sub.add_parser("academy", help="Akademi V2 eğitim paketleri")
    academy.add_argument("action", choices=["import", "status", "approve", "reject", "rollback"])
    academy.add_argument("path", nargs="?", default="")
    academy.add_argument("--pack", action="append", default=[])
    academy.set_defaults(func=cmd_academy)
    assistant = sub.add_parser("assistant", help="Kişisel asistan ve kendi kendine eğitim")
    assistant.add_argument("action", choices=["status", "check", "train"])
    assistant.add_argument("--with-model", action="store_true", help="train: gerçek dil modeliyle çalışma ve ayrı sınav")
    assistant.add_argument("--count", type=int, default=20, choices=range(0, 101), metavar="0-100")
    assistant.set_defaults(func=cmd_assistant)
    commerce = sub.add_parser("commerce", help="Commerce Hunter yönetimi")
    commerce.add_argument("action", choices=["status", "sources", "network-on", "network-off", "browser-on", "browser-off", "train", "check"])
    commerce.add_argument("--with-model", action="store_true", help="train: gerçek dil modeliyle uzmanlık sınavı")
    commerce.set_defaults(func=cmd_commerce)
    speech = sub.add_parser("voice", help="Yerel sesli komut ve cevap")
    speech.add_argument("action", choices=["status", "install", "test", "browser-on", "browser-off"])
    speech.set_defaults(func=cmd_voice)
    args = parser.parse_args(argv)
    try:
        return args.func(args) or 0
    except config_module.ConfigError as exc:
        print(f"Yapılandırma hatası: {exc}", file=sys.stderr)
        return 2
    except ValueError as exc:
        if args.command != "remote":
            raise
        print(f"Hata: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
