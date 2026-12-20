# Test raporu — ALODBE-Native-AI V1.0.001

Tarih: 2026-12-20. Bu rapordaki sonuçlar gerçekten çalıştırılmış testlerdir. Çalıştırılamayanlar **NOT_RUN** olarak işaretlidir.

## Test ortamı (paket hazırlama ortamı)

| Öğe | Değer |
|---|---|
| İşletim sistemi | Linux x86_64 (glibc 2.39) — **Windows değil** |
| Python | 3.12.3, SQLite 3.45.1 |
| Bağımlılıklar | `requirements.lock` hash doğrulamalı kurulum (fastapi 0.168.3, uvicorn 0.58.0, psutil 7.2.2, pydantic 2.14.4) |
| llama.cpp | `b13527` etiketinden kaynaktan derlenmiş Linux `llama-server` (CPU) |
| Model | Testler için üretilmiş **rastgele ağırlıklı** küçük GGUF (llama mimarisi, 2 katman, 0.45 MB). Gerçek dil modeli değildir |

## Otomatik testler

Komut: `python -m unittest discover -s tests -t . -v`
(gerçek motor testi için `ALODBE_TEST_LLAMA_SERVER` ve `ALODBE_TEST_GGUF` verildi).
Sonuç: **81 test çalıştı — 80 PASS, 0 FAIL, 1 NOT_RUN (Windows'a özgü)**.
Aynı sonuç, oluşturulan zip paketinin çıkarılmış kopyasında, temiz bir venv ile de alındı.

| Dosya | Test sayısı | Sonuç | Kapsam |
|---|---|---|---|
| `test_config.py` | 8 | PASS | Varsayılanlar (8765, 4096, 12 GB, %85, internet/otonom kapalı), 8192 kabul / 64K ret, 12 GB ve %85 üst sınırları, uzak adres ret, bilinmeyen anahtar ret |
| `test_memory.py` | 6 | PASS | Yeniden açılışta kalıcılık, kaynak zorunluluğu, Türkçe FTS arama, pasifleştirme, yabancı veritabanı reddi, yedek kopya |
| `test_guardian.py` | 16 | 15 PASS, 1 NOT_RUN | Politika (DENY/APPROVAL), internet kapalıyken ağ reddi, kural özeti uyuşmazlığında başlamama, tek kullanımlık onay, %85 ve 12 GB engeli (psutil taklidiyle), model yükleme tahmini, tek çıkarım kilidi, gerçek bellek ölçümü, Job Object yapı boyutu (144 bayt) |
| `test_agent.py` | 19 | PASS | Araç çağrısı ayrıştırma, plan, güvenli hesap (kod çalıştırma ve aşırı büyük üs reddi), çalışma alanı kaçış engeli, modelsiz dürüst cevap, komutlar, tercih öğrenme, hafıza getirme, araç döngüsü, silme/üzerine yazma onayı, ağ reddi/onayı, plan görevi, onayda duran görev, ofis rolü |
| `test_academy.py` | 16 | PASS | Bilgi hattı aşamaları, web kaynağı doğrulaması, geri bildirim → ders, beceri yaşam döngüsü ve geri alma, başarısız izole test, model taslağının yalnızca taslak kalması, günlük rapor, zaman sıralı veri seti + holdout, yedek içeriği ve budama, zamanlayıcı, düşünme metni ayıklama, Türkçe puanı, 8 çalışan |
| `test_engine.py` | 5 | PASS | Sahte sunucuyla süreç yaşam döngüsü ve bayraklar; çöken sunucu hatası; yol kaçışı reddi; **gerçek llama-server + GGUF ile yükleme, çıkarım, bellek bütçesi ve boşaltma** |
| `test_web.py` | 11 | PASS | Gerçek uvicorn sunucusu: Health API, güvenlik başlıkları, yabancı Host reddi, X-ALODBE/Origin zorunluluğu, belge uç noktalarının kapalı olması, panel ve statik dosyalar, sohbet/geri bildirim/hafıza akışı, lisanssız indirme reddi, onay uç noktaları, planlanan modüllerin "planned" görünmesi |

## Elle yapılan uçtan uca denetimler (Linux)

| Denetim | Sonuç |
|---|---|
| `python -m alodbe --root <test> serve` + `/api/health` | PASS — `status: ok`, DB `ok` |
| Panelden model yükleme (gerçek llama-server, rastgele GGUF) ve sohbet | PASS — llama-server `--load-mode none --no-webui --reasoning off --jinja -c 4096` ile başladı, cevap döndü (rastgele ağırlık olduğundan anlamsız metin; beklenen) |
| SIGTERM ile kapatma → llama-server alt sürecinin sonlanması | PASS (ilk denemede alt süreç açık kalıyordu; uvicorn kapanış sırası düzeltildi ve yeniden doğrulandı) |
| Panel (Chromium/Playwright) tüm sekmeler | PASS — 8 sekme açıldı, JavaScript hatası 0 |
| `doctor`, `rules-digest` komutları | PASS |
| Paket `SHA256SUMS.txt` doğrulama döngüsü (PowerShell 7, Linux) | PASS — 75 dosya |
| Tüm `.ps1` dosyalarının PowerShell ayrıştırıcısı ile sözdizimi denetimi | PASS — 7 dosya |
| Windows tekerlekleriyle çevrimdışı kurulum çözümlemesi (`pip --dry-run --platform win_amd64 --no-index --require-hashes`) | PASS — 15 paket |

## NOT_RUN (çalıştırılamadı)

| Öğe | Neden | Sunucuda nasıl doğrulanır |
|---|---|---|
| `install.ps1`, `start.ps1`, `stop.ps1`, `uninstall.ps1`, `backup.ps1`, `diagnose.ps1` gerçek Windows çalıştırması | Hazırlama ortamında Windows yok; yalnızca sözdizimi denetlendi | `install.ps1` çalıştırın; çıktı ve `data\logs\install-*.log` |
| Windows Job Object bellek sınırının uygulanması (`test_memory_limit_enforced_on_windows`) | Yalnızca Windows'ta çalışır | `install.ps1` testleri Windows'ta otomatik çalıştırır; sağlıkta `job_object: true` görülmeli |
| 12 GB bütçenin gerçek model altında Windows'ta ölçülmesi | Windows ve gerçek model yok | Model yükledikten sonra Guardian sekmesi / `diagnose.ps1` |
| llama.cpp Windows paketinin GitHub'dan indirilmesi ve SHA256 doğrulaması | Hazırlama ortamından GitHub sürüm API'sine erişim engelli | `install.ps1` adım 4 |
| Katalogdaki model URL'lerinin (Hugging Face) erişilebilirliği ve indirme | Hazırlama ortamından huggingface.co erişimi engelli | Panel → Modeller → İndir |
| Gerçek bir 1.5B–4B modelle **Türkçe kalite ölçümü** | Gerçek model indirilemedi | Panel → Modeller → Türkçe kalite ölçümü |
| Gerçek modelle düşünme metni sızıntısı denetimi | Gerçek model yok (ayıklama işlevi birim testlerle doğrulandı) | Kalite ölçümündeki "Düşünme sızıntısı" sütunu |
| Uzun süreli kararlılık (boşta boşaltma 30 dk, günlük yedek saati) | Zaman gerektirir; mantık birim testleriyle doğrulandı | Birkaç gün çalıştırıp `diagnose.ps1` |

## Bilinen sınırlamalar

- Türkçe kalite ölçümü basit ve açıklanabilir bir göstergedir (dil oranı + beklenen kelime + sızıntı); insan değerlendirmesinin yerini tutmaz.
- Tercih öğrenme yalnızca açık ifadelerden yapılır ("Benim adım …", "kısa cevap ver", "bana … diye hitap et").
- Model ağırlığı eğitimi bu sürümde yoktur; Model Lab yalnızca doğrulanmış veri seti hazırlar.
