# Test raporu — ALODBE-Native-AI V1.1.0

Tarih: 2026-12-20. Bu rapordaki sonuçlar gerçekten çalıştırılmış testlerin sonuçlarıdır.
Çalıştırılamayan testler **NOT_RUN** olarak işaretlidir.

## Test ortamı (paket hazırlama ortamı)

| Öğe | Değer |
|---|---|
| İşletim sistemi | Linux x86_64. **Windows değil.** |
| Python | 3.12.3, SQLite 3.45.1 |
| llama.cpp | Kaynaktan derlenmiş Linux `llama-server` (CPU) |
| Model | Test için üretilmiş **rastgele ağırlıklı** küçük GGUF. Gerçek bir dil modeli değildir. |
| Tarayıcı | Chromium (Playwright), WebGL SwiftShader ile |
| PowerShell | pwsh 7.4.6 (Linux; yalnızca ayrıştırma ve işlev testleri) |

## Otomatik birim ve entegrasyon testleri

Komut: `python -m unittest discover -s tests -t . -v`

Gerçek motor testi için `ALODBE_TEST_LLAMA_SERVER` ve `ALODBE_TEST_GGUF` ortam değişkenleri verildi.

**Sonuç: 109 test çalıştı. 108 PASS, 0 FAIL, 1 NOT_RUN** (NOT_RUN olan test Windows Job Object testidir).

| Dosya | Test sayısı | Kapsam |
|---|---|---|
| `test_config.py` | 9 | Varsayılanlar (8765 portu, 10 GB, %85). 10 GB üst sınırı. Uzak adres reddi. |
| `test_memory.py` | 6 | Kalıcılık, kaynak zorunluluğu, FTS arama, pasifleştirme, yedek. |
| `test_guardian.py` | 16 (1 NOT_RUN) | Politika, onaylar, %85 ve 10 GB engelleri, tek çıkarım kilidi, kural özeti. |
| `test_agent.py` | 19 | Araçlar, plan, onay, ağ reddi, ofis rolü. |
| `test_academy.py` | 16 | Bilgi hattı, beceri yaşam döngüsü ve geri alma, günlük rapor, veri seti ve holdout. |
| `test_engine.py` | 5 | **Gerçek llama-server ve GGUF** ile yükleme, çıkarım, bütçe ve boşaltma. |
| `test_web.py` | 14 | Gerçek uvicorn: güvenlik başlıkları, Host, X-ALODBE ve Origin denetimleri. V1.1 uç noktaları ve 3D ofis statik dosyaları. |
| `test_v11.py` | 24 | Ayrıntılar aşağıda. |

`test_v11.py` kapsamı:

- **Kalıcı hafıza:** Gerçek bir V1.0.001 veritabanı şema 2'ye taşınır ve hiçbir veri kaybolmaz.
- **Hafıza yetkisi:** Ortak, uzman ve özel kapsamlar denetlenir.
- **Hafıza işlemleri:** Çelişki bulunur ve çözülür. Düzeltme geçmişi tutulur.
- **Hatadan öğrenme:** Düzeltme kaydı, tekrar önleme sayaçları ve performans istatistiği.
- **Görev paylaşımı:** EMRE planlar ve görevi uzmanlara dağıtır (BERNA, ARIN). Ardından BERFİN rapor yazar.
- **Görev yönetimi:** Öncelik, zamanlama, duraklatma, iptal ve yeniden deneme. %85 RAM bekletmesi. Onaydan sonra devam.
- **Toplantılar:** Yetki denetimi ve karar kaydı.
- **Durum ve akademi:** Animasyon durumları ve dinlenme kuralı. Akademi dokümanları ve programları.
- **Güncelleme yolu:** V1.0.001 yapılandırması ve veritabanı üzerinde sırasıyla şunlar çalışır: `db_check`, `upgrade-config` (12 → 10 GB), `migrate` ve `db_check --compare`. Sonuç: sorun yok. Bir kayıt silindiğinde karşılaştırma **hata verir** (çıkış kodu 1).
- **Ağ güvenliği:** Şu adreslere `fetch_url` ile erişim engellenir: 127.0.0.1:3000, localhost:8765, 10.x, 192.168.x, ::1, 169.254.169.254, 0.0.0.0, file:// ve herhangi bir sunucunun 3000 portu.

## 3D ofis tarayıcı testi (Playwright, gerçek backend)

Test sunucusu gerçek Core ve gerçek web uygulamasıyla çalıştı. Yalnızca modelin cevabı betikli bir fonksiyondan geldi; böylece durum geçişleri gözlemlenebildi.

Komutlar:
- `python -m tests.e2e.serve_fake 8799`
- `node tests/e2e/office_e2e.js`

**Sonuç: 33 PASS, 0 FAIL.** Sunucu günlüğünde hata (Traceback) sayısı 0.

Doğrulanan davranışlar:

- **3D görüntü:** WebGL ile 3D ofis açılır. 10 karakter çipi görünür. Tuval boş değildir (renk örneklemesiyle doğrulandı).
- **Etkileşim:** 3D karaktere tıklamak (raycast) özel sohbeti açar.
- **Durum animasyonları:** Konuşuyor → Hazır geçişi. Görev verildiğinde EMRE "Düşünüyor", BERNA ve ARIN "Çalışıyor" olur. Bitişte "Kutluyor" görülür.
- **Diğer ekranlar:** Görev paylaşımı (berna, arin). Toplantıda karakterler toplantı salonuna gider.
- **Ayarlar:** Gece modu ve yüksek kalite.
- **Arayüz:** 14 ekran sorunsuz açılır. Çalışan kartları görünür.
- **Mobil:** Varsayılan kalite düşüktür.
- **2D yedek görünüm:** WebGL kapalıyken 2D görünüm açılır ve tıklama ile sohbet çalışır.
- **Konsol:** JavaScript hatası yok.

## PowerShell denetimleri

| Denetim | Sonuç |
|---|---|
| Tüm `.ps1` dosyalarının (8 dosya, `update.ps1` dahil) ayrıştırıcı ile sözdizimi denetimi | PASS |
| `Resolve-InstallRoot` (InstallDir düzeltmesi): açık yol, betik klasörü, `ALODBE_ROOT`, varsayılan yol ve yabancı klasör reddi | PASS (pwsh 7, Linux) |
| Paket `SHA256SUMS.txt` doğrulama döngüsü | PASS (paketleme bölümüne bakın) |

## Paketleme denetimleri

Paket ayrı bir boş klasöre açıldı ve aşağıdaki denetimler yapıldı.

| Denetim | Sonuç |
|---|---|
| `SHA256SUMS.txt` (PowerShell `Get-FileHash`) | PASS. 87 dosya denetlendi, 0 uyuşmazlık. |
| Açılmış paketin testleri, temiz venv ve `python -I` ile | PASS. 109 test çalıştı, 2 NOT_RUN. NOT_RUN olanlar: Windows Job Object testi ve gerçek motor testi (bu çalıştırmada model yolu verilmedi). |
| Windows tekerlekleriyle çevrimdışı kurulum çözümlemesi | PASS. 15 paket çözümlendi. Kullanılan seçenekler: `--platform win_amd64 --no-index --require-hashes`. |

## NOT_RUN (çalıştırılamadı)

| Öğe | Neden | Sunucuda nasıl doğrulanır |
|---|---|---|
| `update.ps1` ve `install.ps1`'in gerçek Windows çalıştırması, otomatik geri dönüş | Windows yok. Python adımları (db_check, upgrade-config, migrate, compare) Linux'ta test edildi. | `update.ps1` çıktısı ve `data\logs\update-*.log` |
| `start.ps1` / `stop.ps1` Windows çalıştırması | Windows yok. Kök bulma mantığı pwsh ile test edildi. | `C:\ALODBE-Native-AI\start.ps1` |
| Windows Job Object 10 GB sınırı | Yalnızca Windows'ta çalışır. | `update.ps1`, testleri ve `/api/guardian` denetimini otomatik çalıştırır. |
| Qwen3-4B ile gerçek davranış: plan kalitesi, Türkçe, görev atama doğruluğu | Hazırlama ortamında gerçek model yok. | Panel → Görevler'de bir görev verin. |
| Gerçek mikrofon, SAPI Türkçe sesleri, "ALODBE" uyandırma kelimesi | Ses donanımı ve Windows yok. | Panel → Sesli asistan |
| Vikipedi araştırması (gerçek internet) | Hazırlama ağında engelli. Uç nokta ve ret yolu test edildi. | `[network] internet = true`, ardından Akademi |
| Gerçek GPU'suz Windows tarayıcısında 3D performansı | Ortam yok. SwiftShader ile çalıştı. | Kalite: düşük/orta |

## Tamamlanan ve eksik özellikler

**Tamamlanan (test edildi):**
- 3D ofis ve 2D yedek görünüm
- 10 karakter ve durum animasyonları
- Özel sohbet
- Hiyerarşik görevler
- Toplantılar
- Hafıza v2 (yetki, çelişki, geçmiş)
- Hatadan öğrenme
- Akademi (doküman, programlar, öz-gelişim önerisi ve onay)
- 15 ekran
- 10 GB ve %85 sınırları
- Güncelleme betiği ve veritabanı göçü
- InstallDir düzeltmesi
- URL güvenliği

**Kısmi:**
- **Sesli asistan:** Sesli cevap çalışıyor. Tarayıcı ses tanıma isteğe bağlı ve bulut kullanabilir.

**Eksik (planned):**
- Çevrimdışı konuşma tanıma (whisper.cpp)
- Gerçek model eğitimi (fine-tuning)
- "Öğreniyor" durumunu tetikleyen arka plan öğrenme işi
