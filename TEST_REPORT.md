# Test raporu — ALODBE Personal AI V2 Sesli komut (V2.2.0)

Tarih: 2026-12-22. **PASS** yalnızca gerçekten çalıştırılıp geçen testtir. Çalıştırılamayanlar **NOT_RUN** olarak işaretlidir.

Ortam: Linux x86_64 (**Windows değil**), 4 çekirdek, Python 3.12.3, Chromium (Playwright), pwsh 7.4.6. Ses modelleri gerçek, dil modeli sahtedir.

| Test grubu | Sonuç |
|---|---|
| Birim ve entegrasyon (`unittest`) | 258 test: **254 PASS, 0 FAIL, 4 atlandı** (gerçek llama-server/GGUF gerektiren iki test, Windows Job Object, gerçek ses testi). Gerçek ses testi ayrıca çalıştırıldı: **PASS** |
| Ses paketleri kurulu değilken ses ve panel testleri | **PASS** |
| Sesli asistan paneli, betikli mikrofon | **31/31 PASS** |
| Günlük yaşam, Commerce AI, 3D ofis, Akademi, uzaktan erişim (regresyon) | **25/25, 52/52, 33/33, 15/15, 11/11 PASS** |
| Tarayıcıdan sunucuya gerçek ses zinciri (kayıttan mikrofon, gerçek tanıma ve ses) | Son koşuda **5/5 komut anlaşıldı** |
| Kurulum zinciri, taklit Windows komutlarıyla: 2.1.0 → 2.2.0 `-WithVoice`, bozuk güncellemede geri dönüş, ayar, durdurma, yedek, geri dönüş, yeniden yükseltme, sıfırdan kurulum | **PASS** (HEALTHCHECK yalnızca Linux'ta olmayan Job Object nedeniyle hata verdi) |
| 1.2.2 → 2.2.0, geri dönüş, yeniden yükseltme | **PASS** |
| Gerçek insan sesi, gerçek mikrofon, ev ortamı, telefon | **NOT_RUN** |
| Gerçek Windows Server 2022 (`-WithVoice` dâhil) | **NOT_RUN** |
| Gerçek 8B modelle sesli cevap süresi | **NOT_RUN** |

- Tanıma testlerinde konuşan, bilgisayar sesidir (iki farklı Türkçe ses). İnsan sesindeki başarı ölçülmedi.
- Eklenen gürültüde (sessiz konuşan seste yaklaşık 10 dB) "Alodbe" adı bazı denemelerde kaçtı; ad duyulmazsa komut çalışmaz.
- Tanıma süresi: sabit komutta 0,3–0,5 sn, diğerlerinde 1–3,2 sn. Buna yarım saniyelik konuşma sonu beklemesi eklenir. Model yüklemesi 3–17 sn sürdü.
- Kurulum zinciri, ses paketi yokken oluşan bir hatayı yakaladı (500 yanıtı); düzeltilip zincir baştan çalıştırıldı.

---

## Arşiv · V2.1.0 sonuçları

# Test raporu — ALODBE Personal AI V2 Kişisel Asistan (V2.1.0)

Tarih: 2026-12-22. **PASS** yalnızca gerçekten çalıştırılıp geçen testtir. Çalıştırılamayanlar **NOT_RUN** olarak işaretlidir.

Ortam: Linux x86_64 (**Windows değil**), Python 3.12.3, Chromium (Playwright), pwsh 7.4.6. Dil modeli yok; sohbet ve eğitim testleri betikli sahte motorla yapıldı.

| Test grubu | Sonuç |
|---|---|
| Birim ve entegrasyon (`unittest`) | 237 test: **234 PASS, 0 FAIL, 3 NOT_RUN** (gerçek llama-server/GGUF gerektiren iki test, Windows Job Object) |
| Günlük yaşam paneli, masaüstü ve iPhone 13 boyutu | **25/25 PASS** |
| Commerce AI, 3D ofis ve Akademi panelleri (regresyon) | **52/52, 33/33, 15/15 PASS** |
| Türkçe komut ve yazım senaryoları | **78/78 PASS** |
| Doğru belgeyi bulma | **65/66** (bulunamayan: `turkce.32.sinav`) |
| Kurulum zinciri, taklit Windows komutlarıyla: 2.0.0 → 2.1.0, bozuk güncellemede otomatik geri dönüş, ayar, durdurma, yedek, geri dönüş, yeniden yükseltme, sıfırdan kurulum | **PASS** |
| 1.2.2 → 2.1.0, geri dönüş, yeniden yükseltme | **PASS** |
| Gerçek 8B modelin Türkçesi, sınav puanı ve kendi kendine eğitimden kazancı | **NOT_RUN** (VPS'te: `TRAIN.ps1 -WithModel -Count 20`) |
| Gerçek Windows Server 2022 kurulumu | **NOT_RUN** |

- Belge bulma ilk ölçümde 57/66 idi. Bunun üzerine arama sözcükleri eklendi; bu yüzden 65/66 bağımsız bir başarı ölçümü değildir.
- Kendi kendine eğitimde sınananlar: yanlıştan ders çıkarma, zararlı dersin reddi, çözülemeyen soruda ders eklenmemesi, düzeltmelerin önceliği, gece saati ve soru sınırı, RAM ve kullanıcı etkinliğinde bekleme.
- Zincirde HEALTHCHECK yalnızca Job Object nedeniyle hata verdi (Linux'ta yoktur).
- Bilgi bankası metinleri gösterilen kurumlardan birebir doğrulanmadı.

---

## Arşiv · V2.0.0 sonuçları

# Test raporu — ALODBE Personal AI V2 Commerce Hunter (V2.0.0)

Tarih: 2026-12-22. **PASS** yalnızca gerçekten çalıştırılıp geçen testtir. Çalıştırılamayanlar **NOT_RUN** olarak işaretlidir.

Ortam: Linux x86_64 (**Windows değil**), Python 3.12.3, Chromium (Playwright), pwsh 7.4.6. Dil modeli yok; sohbet testleri betikli sahte motorla yapıldı.

## Özet

| Test grubu | Sonuç |
|---|---|
| Birim ve entegrasyon (`unittest`) | 209 test: **206 PASS, 0 FAIL, 3 NOT_RUN** (gerçek llama-server/GGUF gerektiren iki test, Windows Job Object) |
| Commerce AI paneli, masaüstü ve iPhone 13 boyutu | **52/52 PASS** |
| 3D ofis paneli (regresyon) | **33/33 PASS** |
| Akademi V2 paneli (regresyon) | **15/15 PASS** |
| Kurulum betikleri, taklit Windows komutlarıyla | **PASS** (aşağıda) |
| Gerçek Windows Server 2022 kurulumu | **NOT_RUN** |
| Canlı pazaryeri, TCMB, Google Trends, AliExpress API | **NOT_RUN** ([erişim raporu](docs/VERI-KAYNAGI-ERISIM-RAPORU.md)) |
| Gerçek 8B modelle sohbet ve e-ticaret sınavı | **NOT_RUN** (VPS'te: `TRAIN.ps1 -WithModel`) |

## İstenen 18 test

| Test | Sonuç | Nasıl sınandı |
|---|---|---|
| Mevcut sohbet | PASS | Eski sohbet testleri; ticari olmayan mesaj modele gidiyor. Gerçek modelle NOT_RUN |
| Araç kullanımı | PASS | 12 doğal dil komutu aracı çalıştırıp sonucu kaydediyor; 43 cümlelik senaryo 43/43 (18'i ticari komut, 25'i komut sayılmaması gereken cümle) |
| İnternet erişimi | PASS (yerel sunucu) / canlı NOT_RUN | İzin yokken istek çıkmıyor; HTTP istemcisi yerel sunucuyla çalışıyor |
| Veri kaynakları erişimi | Canlı NOT_RUN | robots.txt, CAPTCHA, giriş, 403, 429 ve yönlendirme davranışı yerel sunucuyla PASS |
| Ürün eşleştirme | PASS | Anahtar kelime ve görsel benzerliği, test verisiyle |
| Kârlılık | PASS | Elle hesaplanmış değerler, başabaş fiyatı, üç senaryo |
| Vergi | PASS | Vergi matrahı, KDV ayrımı, tarihli ve GTİP'e özel oran. Oranların güncelliği doğrulanmadı |
| Hafıza | PASS | Göçte ve geri dönüşte kayıt korunuyor |
| Öğrenme | PASS | Taslak, sınama, onay, geri çekme. LightGBM/River yalnızca **simüle** veriyle |
| Görev kuyruğu | PASS | Duraklat, sürdür, iptal, yeniden dene, yinelenen görev |
| Otomatik araştırma | PASS | Saatlik/günlük program ve yerel sunucuyla uçtan uca keşif |
| RAM/CPU kullanımı | PASS (sınır mantığı) | %85 RAM ve CPU sınırında yeni görev başlamıyor. VPS'te gerçek tüketim NOT_RUN |
| Panel | PASS | 18 bölüm, Excel dışa aktarma, konsol hatası yok |
| Mobil | PASS | iPhone 13 boyutunda taşma yok. Gerçek telefonda NOT_RUN |
| Yeniden başlatma | PASS | Yarım görev kuyruğa dönüyor, veri korunuyor |
| Hata kurtarma | PASS | Kontrollü yeniden deneme; bozuk güncellemede otomatik geri dönüş |
| Prompt injection | PASS | Sayfa metnindeki talimat puanı, izinleri veya kuralları değiştirmiyor |
| Gerçek satın alma engeli | PASS | Eylemler DENY; araç ve uç nokta yok; sepet/ödeme/giriş/mesaj adresleri kapalı |

## Kurulum zinciri

pwsh üzerinde, gerçek V1.2.2 paketi kurularak çalıştırıldı. Zamanlanmış görev, icacls, port, Job Object yanıtı ve yönetici denetimi **taklittir**;
Linux tekerlekleri kullanıldı. Uygulama, testler, veritabanı göçü ve HTTP servisi gerçektir.

| Adım | Sonuç |
|---|---|
| V1.2.2 kurulumu ve hafıza kaydı ekleme | PASS |
| Bilerek bozulan güncelleme: otomatik V1.2.2'ye dönüş, kayıt yerinde | PASS |
| INSTALL.ps1 ile 1.2.2 → 2.0.0, şema 3 → 4, kayıt yerinde | PASS |
| HEALTHCHECK, TRAIN -WithModel (model yok, dürüstçe bildirildi), ağ iznini kapatma, STOP, START, BACKUP | PASS |
| ROLLBACK.ps1: 2.0.0 → 1.2.2, hafıza ve ürün kaydı yerinde | PASS |
| Yeniden 2.0.0'a yükseltme, ürün kaydı yerinde | PASS |
| Sıfırdan 2.0.0 kurulumu | PASS |
| `-WithBrowser`, `-WithML` seçeneklerinin indirmesi; llama.cpp indirmesi | NOT_RUN |

Bu zincir gerçek bir hatayı ortaya çıkardı ve düzeltildi: Commerce denetimi yeni güvenlik özeti yazılmadan çalıştığı için her güncelleme geri alınıyordu.

## Bilgi bankası sınavı

16 soruda doğru belgeyi bulma: 16/16. İlk ölçüm 15/16 idi; bulunamayan "replika ürün" sorusu için belge genişletildi. Bu nedenle sonuç
bağımsız bir başarı ölçümü değildir. Yerel modelin bu sorulara verdiği cevaplar ölçülmedi (NOT_RUN).

---

## Arşiv · Aşağıdaki sonuçlar önceki sürümlere aittir

# Native AI 1.2.2 — Hız ve Eğitim doğrulaması

- Linux x86_64 ve Python 3.12 ile `python -m unittest discover -s tests -t . -v` çalıştırıldı.
- 161 testten 158 tanesi geçti. Hata yok. Gerçek llama-server ve GGUF gerektiren iki test ile
  Windows Job Object testi atlandı. Windows Server üzerinde kurulum, güncelleme ve gerçek Qwen hızı doğrulanmadı.
- Yeni kontroller profil değişimi, seçili modeli koruma, akış, gecikme, önbellek kapsamı ve geçersizleştirme,
  onay ve geri alma, gece saatleri ve kaynak denetimi, tekrar ve puan farklarını kapsar.
- Chromium'da betikli modelle üç profil, sohbet ve onay sonrası çalışma, sabah özeti, tarayıcı bildirim çağrısı ve okundu durumu sınandı. 390 piksel genişliğinde ana alan taşmadı.
- 540 onaylı ders bulunan geçici SQLite veritabanında aynı ARIN sorgusunun 500 tekrarlı 5 turdaki medyanı
  doğrudan FTS ile 349,61 µs, sıcak önbellekle 7,16 µs oldu. Bu bir model veya uçtan uca sohbet ölçümü değildir.
- Akademi içeriği 11 paket, 540 kayıt ve 213 ayrı sınav sorusudur. İçerik sürümü 2.0.0 olarak kaldı.

---

## Arşiv · Aşağıdaki sonuçlar önceki 1.2.0 sürümüne aittir

# Test raporu — ALODBE-Native-AI V1.2.0 (Akademi V2)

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

**Sonuç: 143 test çalıştı. 142 PASS, 0 FAIL, 1 NOT_RUN** (NOT_RUN olan test Windows Job Object testidir).

| Dosya | Test sayısı | Kapsam |
|---|---|---|
| `test_config.py` | 9 | Varsayılanlar (8765 portu, 10 GB, %85). 10 GB üst sınırı. Uzak adres reddi. |
| `test_memory.py` | 6 | Kalıcılık, kaynak zorunluluğu, FTS arama, pasifleştirme, yedek. |
| `test_guardian.py` | 16 (1 NOT_RUN) | Politika, onaylar, %85 ve 10 GB engelleri, tek çıkarım kilidi, kural özeti. |
| `test_agent.py` | 19 | Araçlar, plan, onay, ağ reddi, ofis rolü. |
| `test_academy.py` | 16 | Bilgi hattı, beceri yaşam döngüsü ve geri alma, günlük rapor, veri seti ve holdout. |
| `test_engine.py` | 5 | **Gerçek llama-server ve GGUF** ile yükleme, çıkarım, bütçe ve boşaltma. |
| `test_web.py` | 14 | Gerçek uvicorn: güvenlik başlıkları, Host, X-ALODBE ve Origin denetimleri. V1.1 uç noktaları ve 3D ofis statik dosyaları. |
| `test_v11.py` | 24 | Ayrıntılar aşağıda. Güncelleme yolu artık şema 3'ü bekler. |
| `test_remote.py` | 16 | Telefondan erişim (V1.1.1). Ayrıntılar aşağıda. |
| `test_academy_v2.py` | 18 | Akademi V2 (V1.2.0): şema 3 göçü, onay merkezi, sınavlar (gerçek llama-server dahil), yeniden eğitim, CLI, API. Ayrıntılar aşağıda. |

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

## V1.1.0 Windows güncelleme hatası ve düzeltmesi

Kullanıcının sunucusunda `update.ps1`, `test_update_steps_preserve_data` testinde durdu. Otomatik geri dönüş doğru çalıştı ve sürüm 1.0.001 veri kaybı olmadan geri yüklendi.

- **Neden:** Windows'ta yönlendirilmiş Python çıktısı ANSI kod sayfasını kullanır. `db_check.py`, Türkçe karakterli JSON ("kayıt azaldı") yazarken çöktü.
- **Yeniden üretme:** Linux'ta cp1252 çıktı benzetimiyle aynı hata alındı (`UnicodeEncodeError`).
- **Düzeltme:** Makinenin okuduğu JSON çıktıları ASCII-kaçışlı yazılıyor. Ayrıca çıktı akışlarında `errors=backslashreplace` kullanılıyor.
- **Doğrulama:** Aynı benzetimle düzeltilmiş sürüm doğru JSON üretti. Testte çıktının ASCII olduğu da denetleniyor.

## Telefondan erişim testleri (V1.1.1)

**Birim ve entegrasyon testleri (`test_remote.py`, 16 test, gerçek uvicorn).** Doğrulananlar:

- **Şifre:** Özetleniyor ve doğrulanıyor. Kısa şifre reddediliyor.
- **Adlar:** Yalnızca `.ts.net` adları kabul ediliyor. TOML enjeksiyonu reddediliyor.
- **Yapılandırma:** Yazılırken geri kalanı (yorumlar dahil) korunuyor.
- **Komut satırı:** Türkçe karakterli şifre standart girdiden bozulmadan okunuyor.
- **Oturum:** Girişsiz istekte API 401 veriyor, sayfa `/login`'e yönlendiriyor. Çerez HttpOnly, Secure, SameSite=Strict ve 12 saat. Çıkıştan sonra oturum geçersiz oluyor; sahte çerez reddediliyor.
- **Kilitlenme:** 5 hatalı denemeden sonra giriş 429 veriyor ve kilit süre dolunca açılıyor.
- **Origin denetimi:** Uzaktan isteklerde yalnızca `https://<Tailscale adı>` kabul ediliyor.
- **Reddedilen istekler:** Funnel istekleri, yabancı adlar ve yerel Host ile yönlendirilmiş istekler. Uzaktan erişim kapalıyken Tailscale adıyla hiçbir sayfa açılmıyor.
- **Yerel erişim:** Şifresiz çalışmaya devam ediyor.

**Telefon tarayıcı testi (`tests/e2e/remote_e2e.js`): 11 PASS, 0 FAIL.**

Testte Pixel 7 benzetimi kullanıldı. Tarayıcı, `tailscale serve` gibi davranan bir HTTPS vekil (`tests/e2e/tailscale_like_proxy.py`) üzerinden bağlandı.

Doğrulanan akış:
1. Girişsiz açılınca giriş sayfasına yönlendirme.
2. Yanlış şifrenin reddi.
3. Doğru şifreyle giriş ve güvenli çerez.
4. Telefonda 3D ofisin açılması (WebGL, düşük kalite).
5. Karakterle sohbet.
6. Güvenlik ekranında "Uzaktan" bağlantı bilgisi.
7. Çıkış.

Konsolda JavaScript hatası görülmedi.

Not: Bu test ortamındaki tarayıcı, adla açılan yerel HTTPS bağlantılarını kesiyor. Bu yüzden tarayıcı vekile `https://127.0.0.1` ile bağlandı ve vekil Tailscale adını Host/Origin olarak iletti. Origin denetiminin kendisi birim testleriyle doğrulandı.

## Kullanıcı sunucusunda gerçek Windows çalıştırması (2026-12-20)

`ALODBE-ACADEMY-V2.zip` paketi (SHA256 `e5ac7cca…`) kullanıcının Windows Server sunucusunda `install.ps1` ile kuruldu. Çıktıyı kullanıcı paylaştı.

- **Güncelleme:** 1.1.1'den 1.2.0'a geçildi.
  - Veritabanı şema 2'den 3'e taşındı ve veri kaybı olmadı: 10 konuşma, 30 mesaj, 5 etkin bilgi korundu.
  - Testler: 143 test çalıştı; sonuç `OK (skipped=7)`.
  - Atlanan 7 test: Windows'ta çalışmayan sahte sunucu testleri (4), gerçek model testleri (2) ve yalnızca Windows dışında anlamlı olan bir test (1).
  - **Windows Job Object testi gerçekten geçti.**
- **Sağlık:** Sürüm 1.2.0, hafıza ok, Job Object 10 GB, 10 karakter.
- **İçe aktarma:** 540 kayıt ve 213 soru eklendi; hepsi onay bekliyor.
- **Doğrulama:** `verify.ps1` başarılı: 11 paket manifestle eşleşti, etkin hafızada onaysız kayıt 0.
- **İlk iki deneme başarısızdı:**
  - Nedeni: Tailscale serve dinleyicisi "port kullanılıyor" olarak algılandı.
  - Sonuç: Değişiklik yapılmadan durdu; servis eski sürümle yeniden başladı.
  - Bu hata `e514da0` commit'inde düzeltildi.

## Akademi V2 testleri (V1.2.0)

Ayrıntılı liste: `ALODBE-ACADEMY-V2.zip` içindeki `TEST-RESULTS.md` (kaynağı: `academy_package/TEST-RESULTS.md`).

- **`test_academy_v2.py` (18 PASS):**
  - Şema 3 göçü
  - Onay bekleyen kayıtların hafızaya ve istemlere girmemesi
  - Tekrarsız onay ve doğru kapsam
  - Ret ve geri alma (silmeden, kullanıcı bilgisine dokunmadan)
  - Tam paketin içe aktarımı
  - Sınav geçme ve kalma (%85), tekrar eğitim planı, haftalık rapor
  - Model yokken ve RAM %85'teyken sınav başlamaması; iptal; yarıda kalan sınavın puansız `failed` olması
  - Gerçek llama-server ile sınav hattı
  - CLI ve API
- **Akademi tarayıcı testi (`tests/e2e/academy_e2e.js`): 15/15 PASS.** Doğrulananlar:
  - Onay merkezinin listelenmesi
  - İnceleme ve tek kayıt reddi
  - Seçili paketin onayı
  - Sınavın gerçekten çalışması ve betikli cevaplarla "kaldı" sonucu
  - Cevap ayrıntıları, tekrar planı, "yapılmadı" gösterimi ve haftalık rapor
  - Telefon görünümü
  - JavaScript hatası olmaması
- **Kurulum benzetimi:** V1.1.1 (şema 2) verisinde şu adımlar çalıştı: göç, veri kaybı denetimi, içe aktarma (540 kayıt, 213 soru), idempotent yeniden içe aktarma, durum ve manifest eşleşmesi, onay, geri alma ve yeniden kurulum.
- **Gerçek sınav puanı:** **NOT_RUN.** Sunucudaki gerçek modelle hiçbir ajan sınavı çalıştırılmadı.

## PowerShell denetimleri

| Denetim | Sonuç |
|---|---|
| Tüm `.ps1` dosyalarının (12 dosya; `update.ps1`, `remote-access.ps1` ve Akademi paketinin `install/verify/rollback.ps1` betikleri dahil) ayrıştırıcı ile sözdizimi denetimi | PASS |
| `Resolve-InstallRoot` (InstallDir düzeltmesi): açık yol, betik klasörü, `ALODBE_ROOT`, varsayılan yol ve yabancı klasör reddi | PASS (pwsh 7, Linux) |
| `Get-ConflictingListener`: Tailscale serve dinleyicisi (100.x, fd7a:…) yok sayılır; 127.0.0.1 ve 0.0.0.0'daki diğer süreçler yakalanır (sahte bağlantılarla) | PASS (pwsh 7, Linux) |
| Paket `SHA256SUMS.txt` doğrulama döngüsü | PASS (paketleme bölümüne bakın) |

## Paketleme denetimleri

Paket ayrı bir boş klasöre açıldı ve aşağıdaki denetimler yapıldı.

| Denetim | Sonuç |
|---|---|
| `SHA256SUMS.txt` (PowerShell `Get-FileHash`) | PASS. Uygulama paketinde 107 dosya, 0 uyuşmazlık. |
| `ALODBE-ACADEMY-V2` `checksums.sha256` | PASS. 136 dosya, 0 uyuşmazlık. |
| Açılmış paketin testleri, temiz venv ve `python -I` ile | PASS. 143 test çalıştı, 1 NOT_RUN (Windows Job Object). |
| Windows tekerlekleriyle çevrimdışı kurulum çözümlemesi | PASS. 15 paket çözümlendi. Kullanılan seçenekler: `--platform win_amd64 --no-index --require-hashes`. |

## NOT_RUN (çalıştırılamadı)

| Öğe | Neden | Sunucuda nasıl doğrulanır |
|---|---|---|
| `update.ps1`, `install.ps1` ve Akademi `install/verify/rollback.ps1` betiklerinin gerçek Windows çalıştırması, otomatik geri dönüş | Windows yok. Python adımları (db_check, upgrade-config, migrate, compare) Linux'ta test edildi. | `update.ps1` çıktısı ve `data\logs\update-*.log` |
| `start.ps1` / `stop.ps1` Windows çalıştırması | Windows yok. Kök bulma mantığı pwsh ile test edildi. | `C:\ALODBE-Native-AI\start.ps1` |
| Windows Job Object 10 GB sınırı | Yalnızca Windows'ta çalışır. | `update.ps1`, testleri ve `/api/guardian` denetimini otomatik çalıştırır. |
| Qwen3-4B ile gerçek davranış: plan kalitesi, Türkçe, görev atama doğruluğu, **Akademi seviye sınavı puanları** | Hazırlama ortamında gerçek model yok. | Panel → Görevler'de bir görev verin. |
| Gerçek mikrofon, SAPI Türkçe sesleri, "ALODBE" uyandırma kelimesi | Ses donanımı ve Windows yok. | Panel → Sesli asistan |
| Vikipedi araştırması (gerçek internet) | Hazırlama ağında engelli. Uç nokta ve ret yolu test edildi. | `[network] internet = true`, ardından Akademi |
| Gerçek GPU'suz Windows tarayıcısında 3D performansı | Ortam yok. SwiftShader ile çalıştı. | Kalite: düşük/orta |
| `remote-access.ps1` ve gerçek Tailscale (`tailscale serve`, HTTPS sertifikası, gerçek telefon) | Hazırlama ortamında Tailscale ve Windows yok. Betik yalnızca sözdizimi denetiminden geçti. Tailscale davranışı test vekiliyle benzetildi. | `remote-access.ps1` çalıştırın, ardından adresi telefonda açın. |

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
- Telefondan şifreli erişim (Tailscale), V1.1.1
- Windows güncelleme hatası düzeltmesi, V1.1.1
- Akademi V2: eğitim onay merkezi, seviye sınavları, tekrar eğitim planı, haftalık rapor (V1.2.0)

**Kısmi:**
- **Sesli asistan:** Sesli cevap çalışıyor. Tarayıcı ses tanıma isteğe bağlı ve bulut kullanabilir.

**Eksik (planned):**
- Çevrimdışı konuşma tanıma (whisper.cpp)
- Gerçek model eğitimi (fine-tuning). Akademi V2 bilinçli olarak hafıza tabanlıdır.
- Akademi içeriğinin hedef sayılara ulaşması (şu an hedefin yaklaşık %2–20'si) ve kaynaklardan doğrulanması
- "Öğreniyor" durumunu tetikleyen arka plan öğrenme işi
