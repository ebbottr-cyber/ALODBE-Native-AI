# Değişiklik günlüğü

## V1.0.001 — 2026-12-20 (ilk sürüm)

### Eklenenler
- **Intelligence:** llama.cpp `llama-server` ile GGUF çıkarımı; 4096 varsayılan context (2048/8192 seçilebilir, 64K reddedilir);
  `--help` çıktısından sürüme uygun bayrak seçimi (`--load-mode none`/`--no-mmap`, `--reasoning off`, `--no-webui`, `--jinja`);
  yükleme zaman aşımı, istek zaman aşımı, boşta otomatik boşaltma; `enable_thinking: false` ve düşünme metni ayıklama;
  8 soruluk Türkçe kalite ölçümü; lisans onaylı model indirme (4 aday model).
- **Memory:** SQLite (WAL) kalıcı hafıza; kaynak zorunlu bilgiler, FTS5 arama, tercihler, dersler, öğrenme olayları,
  görevler, onaylar, değerlendirmeler, raporlar, veri setleri.
- **Agent:** hafıza destekli Türkçe sohbet, 9 araç (hafıza ara/kaydet, saat, güvenli hesap, çalışma alanı dosyaları, web getir),
  araç döngüsü (en fazla 3 adım), plan → adım görevleri (en fazla 5 adım), sohbet komutları.
- **Academy:** öğrenme hattı, açık ifadelerden tercih öğrenme, geri bildirimden başarı/hata dersleri, web kaynaklarında
  kullanıcı doğrulaması, sürümlü beceriler (taslak → izole test → onay → kullanım → geri alma), günlük rapor (DB + Markdown).
- **Model Lab:** olumlu geri bildirimli cevaplardan zaman sıralı train/holdout JSONL veri seti dışa aktarma.
- **Guardian:** koda gömülü kurallar ve SHA256 doğrulaması, ALLOW/APPROVAL/DENY politikası, tek kullanımlık onaylar,
  Windows Job Object (12 GB, KILL_ON_JOB_CLOSE, düşük öncelik), psutil ölçümü, %85 sistem RAM sınırı, tek model/tek çıkarım.
- **Autonomous:** zamanlayıcı; günlük otomatik yedek (her zaman), günlük rapor (yalnızca etkinleştirilirse).
- **Office:** 8 çalışan rolü, ortak tek model.
- **Web:** FastAPI Türkçe panel (Sohbet, Hafıza, Akademi, Modeller, Guardian, Onaylar, Ofis, Sistem), Health API,
  Host/Origin/özel başlık denetimi, CSP.
- **Windows:** install/start/stop/uninstall/backup/diagnose betikleri, çevrimdışı hash doğrulamalı bağımlılıklar,
  llama.cpp SHA256 doğrulaması, LocalService zamanlanmış görevi, güncellemede otomatik geri alma.
- **Testler:** 81 otomatik test (birim + gerçek HTTP sunucusu + gerçek llama-server entegrasyonu).

### Planlanan (bu sürümde yok)
- Model ağırlığı ince ayarı (fine-tuning), ses (Voice), Three.js 3D ofis ve PWA.
