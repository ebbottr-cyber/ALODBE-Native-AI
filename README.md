# ALODBE Personal AI V2 — Commerce Hunter ve Kişisel Asistan (V2.1.0)

ALODBE, Windows Server üzerinde **tamamen yerel** çalışan, Türkçe konuşan bir yapay zekâ ofisidir.
Dil modeli doğrudan **llama.cpp** (`llama-server`) ile GGUF dosyasından ve yalnızca CPU üzerinde çalışır.
**Ollama ve Hermes kullanılmaz. Ücretli API gerekmez.**
Trading sistemleriyle (ALODBEBTC, BEALOD, ETRE, 3000 portu) hiçbir bağlantısı yoktur.

V1.1.0'ın ana sayfası **3D AI Ofis**tir. Ofis tarayıcıda Three.js ile çizilir. Ofiste on özgün, küresel robot karakter çalışır.
On karakterin hepsi tek bir ortak modeli sırayla kullanır.

> Bu sürümde **olanlar** ve **henüz olmayanlar** ayrı ayrı yazılmıştır. Panel, uygulanmamış özellikleri
> "planned" olarak gösterir; çalışıyormuş gibi göstermez.

## 2.1.0 · Kişisel asistan

Sohbette hatırlatıcı, listeler, harcama ve tarih hesabı; 33 konuluk günlük yaşam ve Türkçe bilgi bankası; her cevapta Türkçe denetimi; gece çalışan ve dersini sınamadan
kullanmayan **kendi kendine eğitim**. Ayrıntılar ve sınırlar: [docs/KISISEL-ASISTAN.md](docs/KISISEL-ASISTAN.md).

## 2.0.0 · Commerce Hunter

Mevcut asistana Çin'den tedarik ve Türkiye'de satış için ürün araştırması eklenir. Model, hafıza, sohbet, ofis ve Akademi aynen korunur.

### VPS'te kurulum veya güncelleme

1. ZIP dosyasını `C:\ALODBE-Native-AI` **dışında** bir klasöre çıkarın, ör. `C:\Kurulum`.
2. PowerShell'i **yönetici olarak** açın ve çalıştırın:

```powershell
cd C:\Kurulum\ALODBE-V2.1.0
powershell -NoProfile -ExecutionPolicy Bypass -File .\INSTALL.ps1
```

Eski sürüm (1.0.001–2.0.0) bulunursa önce yedek alınır, sonra güncellenir. Testler, veri kaybı veya sağlık denetimi başarısız olursa eski
sürüm otomatik geri yüklenir. Kurulu 8B modeliniz ve llama.cpp değiştirilmez.

| Seçenek | Etkisi |
|---|---|
| `-CommerceNetwork` / `-NoCommerceNetwork` | Pazaryeri araştırması için internet iznini sormadan açar / kapatır |
| `-WithBrowser` | Playwright + Chromium kurar (internet gerekir) |
| `-WithML` | Deneysel LightGBM + River kurar (internet gerekir) |

| Betik | İş |
|---|---|
| `UPDATE.ps1` | Paketten güncelleme; kurulum klasöründen yalnızca yukarıdaki ayarları değiştirme |
| `START.ps1`, `STOP.ps1` | Servisi başlatma, durdurma |
| `HEALTHCHECK.ps1` | Salt okunur sağlık denetimi (sorun varsa çıkış kodu 1) |
| `TRAIN.ps1 [-WithModel] [-Count 20]` | Kendi kendine eğitim ve değerlendirme; istenirse yerel modelle çalışma ve sınav |
| `BACKUP.ps1` | Elle yedek |
| `ROLLBACK.ps1` | Önceki sürüme dönüş; hafıza silinmez |

Kullanım, veri türleri ve **bilinen sınırlar**: [docs/COMMERCE-HUNTER.md](docs/COMMERCE-HUNTER.md).
Kaynak erişim durumu: [docs/VERI-KAYNAGI-ERISIM-RAPORU.md](docs/VERI-KAYNAGI-ERISIM-RAPORU.md). Testler: [TEST_REPORT.md](TEST_REPORT.md).

Satın alma, sipariş, ödeme ve tedarikçiye mesaj gönderme **yoktur**. ALODBEBTC, BEALOD, ETRE ve 3000 portuna dokunulmaz.

## 1.2.2 · Hız ve Eğitim

Mevcut kurulumu güncellemek için **ALODBE-Native-AI-V1.2.2-Akademi.zip** arşivini uygulama klasörü dışında açın.
Yönetici PowerShell'de **ALODBE-ACADEMY-V2** dizinine geçin ve çalıştırın.

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\install.ps1
```

Bu dış betik mevcut uygulamayı yedekler, günceller ve Akademi içeriğini onay bekleyecek şekilde ekler. Eski onaylar korunur.
GitHub'ın otomatik kaynak arşivinde Windows bağımlılıkları yoktur. Yeni bir makineye ilk kurulum için
önce bu paket içindeki `app\ALODBE-Native-AI-V1.2.2\install.ps1` betiğini çalıştırın, sonra dış betiği kullanın.

Panelde **Hız ve Eğitim** ekranı tüm ajanların profilini değiştirir. Seçim yeniden başlatmada korunur.
Çıkarım ve sınav sırasında profil değişmez. Geçişten sonraki ilk istek modeli yeniden yüklediği için daha uzun sürebilir.

| Profil | Bağlam | Varsayılan yanıt üst sınırı | Geçmiş mesaj | Hafıza kaydı |
|---|---:|---:|---:|---:|
| Hızlı | 2048 | en çok 256 | 4 | 2 |
| Dengeli (başlangıç) | TOML | TOML | 10 | 5 |
| Eğitim | 8192 | 1024 | 14 | 8 |

Hızlı profil 6, Eğitim 10 iş parçacığına kadar kullanabilir. TOML'deki CPU üst sınırı her zaman geçerlidir.
Hızlı mod geçmişi ve bilgi alıntılarını kısaltır. Uzun sorularda Dengeli veya Eğitim profilini seçin.
10 GB ve sistem RAM %85 üst sınırları korunur. Yeterli kaynak yoksa Guardian model yüklenmesini engeller.
Modelin ürettiği yanıtlar önbelleğe alınmaz. Ajan ve sorgu bazlı en fazla 96 hafıza araması tutulur.
Model izin verdiğinde sohbet önizlemesi akışla gelir. Panel son isteğin üretim hızını veya süre ve token sayısından
hesaplanan istek ortalamasını gösterir. **Modeller** ekranında aynı modelle her profili ayrı ölçebilirsiniz.

### Tekrarlar ve sonuçlar

1. Akademi ekranında kullanmak istediğiniz dersleri inceleyip ilgili paketi onaylayın.
2. **Şimdi çalış** düğmesi uygun bir ajanı ve geçilmemiş seviyeyi seçer. Başarısızlıklar için konu bazlı tekrar planı açılır.
   Sonraki tamamlanmış sınavda bir konudaki soruların tümü doğru olursa o konunun önceki planları kapanır.
3. Eğitim profili ve tekrar sınavları sözcük, kavram grubu ve konu eşleşmesiyle onaylı derslerden ek bilgi getirir.
   Bu yerel aramada ayrıca bir embedding modeli kullanılmaz. Sınav referansları isteme eklenmez.
   Öğrenme hafıza tabanlıdır. Model ağırlıkları değişmez. Puanlama Türkçe olumsuzluk kuralları ve anahtar kelimelerle yapılır.
4. **Gece sınavları otomatik başlar.** Bu program genel otonom görevlerden bağımsızdır. Uygulama
   çalışırken sunucu saatine göre 01.00–05.00 arasında onaylı dersleri olan ajanları sırayla çalıştırır.
   Ajan başına gecede en fazla bir sınav başlar. Başlangıçlar arasında en az 15 dakika vardır.
   CPU %70 veya üzerindeyse, öncelikli görev ya da model çıkarımı sürüyorsa veya RAM sınırına ulaşılmışsa
   yeni sınav ertelenir. Saat 05.00 sonrasında yeni soruya geçilmez. Çalışan model isteği tamamlanabilir.
   Etkin motor profili korunur. Her gece yeni soru üretilmez. Uygun seviye kalmadığında sınav başlatılmaz.
   Hız ve Eğitim ekranındaki kutuyu kaldırmak otomatik çalışmayı kapatır ve çalışan gece sınavını iptal eder.
5. **Sabah 07.00** itibarıyla panelde sınavlar, sonuçlar, kullanılan dersler ve tekrar planları gösterilir.
   Saatler sunucuya aittir. Gece boyunca servis tamamen kapalıysa çalışma kaydı oluşmaz.
   Gece programı çalıştıysa ama sınav yapılamadıysa özet gerekçeyi gösterir. Bekleyen özetler yeniden
   başlatma sonrasında da oluşturulur. Okudum düğmesi bildirimi kapatır, son 30 özet panelde kalır.
6. **Tarayıcı bildirimini aç** düğmesi, desteklenen masaüstü tarayıcılarında tek seferlik izin ister.
   Panel sekmesi açık ve oturum etkin olmalıdır. Bildirimde ders adları görünebilir. Sekme kapalıysa
   okunmamış özet panel açıldığında görünür. Harici bir mesaj servisi kullanılmaz.

## Hedef sistem

| Öğe | Değer |
|---|---|
| İşletim sistemi | Windows Server 2022 (x64), 18 mantıksal CPU, 24 GB RAM |
| Python | 3.12 x64, `C:\Python312\python.exe` (yalnızca venv oluşturmak için; site-packages'a dokunulmaz) |
| Kurulum klasörü | `C:\ALODBE-Native-AI` |
| Panel | `http://127.0.0.1:8765` (sunucunun kendisinden). Telefondan: Tailscale ile, şifreli (aşağıda) |
| Model | `Qwen3-4B-Q4_K_M.gguf` (veya herhangi bir 1.5B–4B GGUF), llama.cpp CPU |
| RAM | ALODBE en fazla **10 GB** kullanır (Windows Job Object ile sert sınır) |
| Sistem RAM sınırı | Sistem RAM'i **%85**'e ulaşırsa yeni ağır görev başlatılmaz |
| Eşzamanlılık | **1 model** ve **1 çıkarım**; on karakter aynı modeli sırayla kullanır (on ayrı model yüklenmez) |

## Akademi V2 — eğitim onay merkezi ve seviye sınavları (V1.2.0)

Akademi V2, on ajan ve ortak eğitim için hazırlanmış **eğitim paketlerini** ve **ayrı sınav sorularını** getirir.

- **Bu bir model eğitimi (fine-tuning) değildir.** Model ağırlıkları değişmez. Onaylanan kayıtlar ilgili ajanın hafızasına yazılır ve cevaplarda bağlam olarak kullanılır.
- Paketler içe aktarıldığında her kayıt **onay bekler**. Panelde **Akademi → Eğitim onay merkezi** ekranında her paket için şunlar görünür: ajan, konu, yeni kayıt sayısı, türler, kaynaklar, çelişkiler, sınav durumu. Kayıtlar tek tek incelenip reddedilebilir. Seçilen paketler toplu onaylanır.
- **Onaylanmayan hiçbir kayıt etkin hafızaya girmez.** Uzman paketleri yalnızca o uzmanın hafızasına, ortak paket ortak hafızaya yazılır.
- Her kayıtta kaynak, alan (konu), zorluk ve doğrulama durumu bulunur. V2.0.0 içeriği yapay zekâ tarafından genel bilgiyle hazırlanmıştır ve kaynaklardan birebir doğrulanmamıştır; bu yüzden doğrulama durumu **onay_bekliyor**dur.
- **5 seviye** vardır: Temel, Mesleki, İleri, Uzman senaryoları, Uygulamalı değerlendirme. Her seviyenin sınavı vardır.
  - Sınavlar kurulu dil modeliyle **gerçekten** çalıştırılır: tek tek, sistem RAM'i %85 üstündeyse bekleyerek.
  - Geçme eşiği **%85**'tir ve bütün soruların cevaplanması gerekir.
  - Puanlama anahtar kelime ölçütüyle yapılır; bu kaba bir ölçümdür.
  - Çalıştırılmamış sınava puan verilmez. Servis yeniden başlarsa yarıda kalan sınav puansız "başarısız" olur.
- Başarısız konu için **tekrar eğitim planı** ve ajanın öğrenme programında "Tekrar: konu" maddesi oluşur.
- **Haftalık rapor** düğmesi `data\reports\haftalik-<tarih>.md` dosyasını yazar. Günlük rapor eskisi gibi çalışır.
- Komut satırı: `python -m alodbe academy import KLASÖR | status | approve --pack ID | reject --pack ID | rollback [--pack ID]`.

Kurulum `ALODBE-Native-AI-V1.2.2-Akademi.zip` paketiyle yapılır (içinde `install.ps1`, `verify.ps1`, `rollback.ps1` vardır). Uygulama V1.2.2 değilse paket önce güncelleme yapar.

## Telefondan erişim (V1.1.1)

Panel telefondan **Tailscale** ile açılır. Tailscale, sunucu ile telefonunuz arasında ücretsiz ve özel bir bağlantı kurar.

- Sunucuda port **internete açılmaz**; Windows Güvenlik Duvarı değiştirilmez.
- Panel yalnızca Tailscale hesabınızdaki cihazlardan açılır. Tailscale Funnel (herkese açık bağlantı) kullanılmaz; ALODBE bu tür istekleri ayrıca reddeder.
- Telefondan girişte **şifre** istenir. Şifre en az 10 karakterdir ve yalnızca özeti (PBKDF2) saklanır.
- Oturum 12 saat sürer. 5 dakika içinde 5 hatalı denemeden sonra giriş kilitlenir.
- Sunucunun kendisinden (`127.0.0.1`) erişim eskisi gibi şifresizdir.

**Kurulum:**

1. Sunucuya Tailscale'i kurun: https://tailscale.com/download/windows. Görev çubuğundaki simgeden oturum açın.
2. Telefona **Tailscale** uygulamasını (App Store / Google Play) kurun ve **aynı hesapla** girin.
3. Sunucuda Yönetici PowerShell'de şunu çalıştırın ve bir şifre belirleyin:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File C:\ALODBE-Native-AI\remote-access.ps1
```

4. Betiğin yazdığı adresi telefonda açın, örneğin `https://sunucu-adi.tailXXXX.ts.net:8765`. Ardından şifreyle giriş yapın.

İlk kurulumda Tailscale, HTTPS sertifikasını onaylamanız için bir bağlantı gösterebilir. Bu bağlantıyı açıp onaylayın.

| Komut | İş |
|---|---|
| `remote-access.ps1` | Erişimi açar (veya şifreyi değiştirir) |
| `remote-access.ps1 -Islem Durum` | Durumu gösterir |
| `remote-access.ps1 -Islem Kapat` | Telefondan erişimi kapatır |

Güvenlik ekranında, bağlantının yerel mi yoksa uzaktan mı olduğu görünür. Uzaktan bağlanıldığında üst çubukta **Çıkış** düğmesi çıkar.

## Yalnızca uygulamayı güncelleme

1. V2.1.0 ZIP dosyasını kullanın.
2. Bu klasörü **`C:\ALODBE-Native-AI` dışında** bir klasöre çıkarın.
3. Yönetici PowerShell'de paket klasöründen şunu çalıştırın:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\update.ps1
```

`update.ps1` şu adımları sırayla yapar:

1. Paketin SHA256 bütünlüğünü doğrular.
2. Otomatik yedek alır: zip yedeği, ayrıca veritabanı, yapılandırma ve `install.json` kopyası (`data\backups\preupdate-<zaman>`).
3. Güncellemeden önce SQLite bütünlüğünü denetler ve tablo kayıtlarını sayar.
4. Yeni uygulamayı ve yeni venv'i kurar (çevrimdışı, hash doğrulamalı).
5. Yapılandırmayı yükseltir: `ram_budget_gb` en fazla 10 olur. Bu adım ayarları yalnızca sıkılaştırır.
6. Gerekirse eski veritabanını şema 4'e taşır (yalnızca ekleme yapar). Ardından bütünlüğü ve **veri kaybını** denetler: hiçbir tablonun kayıt sayısı azalmamalıdır.
7. Regresyon testlerini ve V1.1 testlerini çalıştırır. Testler kalıcı hafızayı, hatadan öğrenmeyi, görev paylaşımını, göçü ve Windows'ta RAM sınırını kapsar.
8. Servisi başlatır ve dört denetim yapar:
   - sürüm;
   - hafıza veritabanı;
   - Job Object sınırı (en fazla 10 GB);
   - 3D ofis uç noktası.

Herhangi bir adım başarısız olursa **otomatik geri dönüş** yapılır:
- Şunlar geri yüklenir: eski uygulama, venv, veritabanı, yapılandırma ve `install.json`.
- Eski sürüm yeniden başlatılır.

Güncelleme şunları **değiştirmez**:
- `models` (kurulu GGUF);
- `runtime` (llama.cpp);
- 3000 portu ve diğer servisler.

Tek komutla güncelleme için GitHub Release sayfasındaki komutu kullanın.

## Yeni kurulum

```powershell
cd C:\Kurulum\ALODBE-V2.1.0
powershell -NoProfile -ExecutionPolicy Bypass -File .\INSTALL.ps1
```

`install.ps1` V1.0.001 ile aynı adımları izler:

1. Paket doğrulama.
2. Python denetimi.
3. Port denetimi.
4. venv kurulumu.
5. llama.cpp kurulumu ve SHA256 doğrulaması.
6. Testler.
7. LocalService görevi.
8. Sağlık denetimi.

Mevcut bir kurulum bulunursa `update.ps1` çalıştırılır.

## 3D AI Ofis

**Odalar.** Ofiste cam bölmeli şu alanlar vardır:
- genel müdür odası;
- müdür yardımcısı odası;
- 8 uzman çalışma masası;
- toplantı salonu;
- akademi / araştırma merkezi;
- sunucu odası;
- dinlenme alanı;
- lobi.

**Canlı ekranlar.** Masa monitörleri, görev panosu, toplantı ekranı, akademi ekranı ve sunucu ekranı backend'den gelen canlı veriyi gösterir. Sunucu ekranında RAM, CPU ve model durumu görünür.

**Görünüm ayarları.**
- Gündüz/gece modu otomatik olarak saate göre değişir.
- Fare veya dokunmatikle sahne döndürülür ve yakınlaştırılır.
- Kalite düşük, orta ya da yüksek seçilir; mobilde varsayılan düşüktür.
- WebGL yoksa aynı gerçek veriyle **2D yedek görünüm** açılır.

**İşleme yeri.** 3D sahne **kullanıcının tarayıcısında** işlenir; sunucuya grafik yükü binmez.

**Sohbet.** Bir karaktere tıklayınca o karakterle **özel sohbet** açılır.

### Karakterler

| Karakter | Rol | Renk | Çalışma alanı |
|---|---|---|---|
| ALODBE-EMRE (E) | Genel Yönetici | lacivert-altın | Genel müdür odası |
| BERFİN (K) | Yönetici Yardımcısı | inci beyazı-altın | Yardımcı odası |
| SEVİL (K) | Kişisel Asistan | lavanta | Masa 1 |
| BERNA (K) | Araştırma | zümrüt | Masa 2 |
| ARIN (K) | Finans | roz altın | Masa 3 |
| SİNEM (K) | Sosyal Medya | mercan | Masa 4 |
| ORHAN (E) | Yazılım | elektrik mavisi | Masa 5 |
| ETHEM (E) | Siber Güvenlik | antrasit | Masa 6 |
| EFE (E) | Operasyon | turuncu | Masa 7 |
| ORHAN Y (E) | Veri Analisti | gümüş | Masa 8 |

Her karakterin şunları vardır:
- kendi rol istemi ve kişiliği;
- yüz ifadeleri;
- ses profili (perde ve hız);
- çalışma alanı;
- yetki kontrollü uzman hafızası.

Tasarımlar özgündür: küre gövde, yüz vizörü ve aksan halkası.
- Kadın karakterlerde kulak kapsülleri ve taç halkası vardır.
- Erkek karakterlerde anten ve kulaklıklar vardır.
- Yöneticilerde altın rozet vardır.

**Animasyonlar gerçek durumlara bağlıdır.** Durumlar backend'de `agent_state` tablosunda tutulur.

| Durum | Ne zaman | Görünüm |
|---|---|---|
| Konuşuyor | sohbet cevabı üretirken | ağız hareketi, zıplama |
| Düşünüyor | EMRE görev planlarken; BERFİN rapor yazarken | yörüngede noktalar |
| Çalışıyor | alt görev yürütürken | monitöre döner; masa ekranında görev görünür |
| Öğreniyor | (bu sürümde tetikleyen iş yok; aşağıdaki nota bakın) | akademiye gider, holo halka |
| Toplantıda | toplantıya katılırken | toplantı salonuna uçar |
| Kutluyor | görev başarıyla bitince (20 saniye) | zıplama, dönme, konfeti |
| Dinleniyor | 15 dakikadan uzun boşta kalınca | dinlenme alanına gider, gözleri kapalı |
| Onay bekliyor | riskli araç kullanıcı onayı beklerken | sarı nabız halkası |

Karakterler yakın hedeflere yuvarlanarak gider. Uzak hedeflere itici ışığıyla uçarak gider.

> Not: "Öğreniyor" durumu modelde ve 3D sahnede hazırdır. Ancak bu sürümde onu tetikleyen bir arka plan öğrenme işi yoktur.
> Akademi işlemleri, kullanıcı başlattığında anında yapılır.

### Hiyerarşi ve görevler

**ALODBE-EMRE (genel yönetici)**
- Hedefi en fazla 5 alt göreve böler.
- Her alt görevi uygun uzmana atar.
- Ona atanan iş, anahtar kelimeye göre bir uzmana yönlendirilir.

**Uzmanlar**
- Alt görevleri sırayla çalışır.
- Her uzman, önceki uzmanların sonuçlarını bağlam olarak alır.

**BERFİN (yönetici yardımcısı)**
- Görevi takip eder ve sonuç raporunu yazar.
- Toplantıları düzenler. Toplantıyı yalnızca EMRE veya BERFİN düzenleyebilir.

**Görev kuyruğu**
- Öncelik 1–5 arasıdır.
- Görev ileri bir saate zamanlanabilir.
- Görev tekrarlanabilir; aralık en az 1 saattir.
- Görev duraklatılabilir, devam ettirilebilir, iptal edilebilir ve yeniden denenebilir.

**Hatalar**
- Geçici hatalar (model meşgul, zaman aşımı) güvenli şekilde yeniden denenir.
- Kalıcı bir hatada görev başarısız olur ve hata ders olarak kaydedilir.

**Onay**
- Riskli işlemler (dosya silme, üzerine yazma, internet) Güvenlik ekranında kullanıcı onayı bekler.
- Onaydan sonra görev **kaldığı yerden devam eder**.

**Bellek koruması**
- Sistem RAM'i %85'e ulaşmışsa yeni görev başlatılmaz.
- Bekletme nedeni Görevler ekranında görünür.

**ALODBE'nin kendi başlattığı görevler**
- Öz-gelişim önerileri yalnızca `[autonomous] enabled = true` ise çalışır. Gece sınavlarını Hız ve Eğitim ekranı yönetir.

## Hafıza (şema v2)

**Hafıza türleri**
- bilgi (uzun süreli);
- yöntem (prosedürel);
- deneyim;
- görev;
- kısa süreli: süresi dolunca pasifleşir.

Tercihler ayrı bir tabloda tutulur.

**Kapsamlar ve yetki.** Yetki kontrolü backend'de yapılır.

| Kapsam | Kim görür |
|---|---|
| `shared` (ortak ofis) | herkes |
| `employee` (uzman hafızası) | sahibi ve yöneticiler |
| `private` | yalnızca yöneticiler |

Bir uzman, `hatirla` aracıyla yalnızca kendi uzman hafızasına yazabilir.

**Kaynak ve güven.** Her bilginin bir kaynağı ve güven puanı vardır. Bilgiler sistem istemine güven puanıyla verilir.

**Çelişki tespiti.** Aynı konuda farklı sayı veya olumlu/olumsuz ifade içeren bilgiler Hafıza ekranında listelenir.
Kullanıcı üç seçenekten birini seçer: "A doğru", "B doğru" veya "İkisi de geçerli".

**Düzeltme ve silme.**
- Düzeltme yeni bir sürüm oluşturur; eski sürüm geçmişte saklanır.
- Silme, bilgiyi pasifleştirir.
- Her şey yeniden başlatmada korunur.

## Hatadan öğrenme ve kendini geliştirme

**Hata kaydı.** Sohbette **Düzelt** düğmesine basınca:
- soru, yanlış cevap, doğru cevap ve uzman ile bir hata kaydı oluşur;
- doğrulanmış doğru bilgi kaydedilir;
- bir ders kaydedilir.

**Tekrarın önlenmesi.** Benzer bir soru gelince doğru cevap sistem istemine eklenir.
- Model doğru cevap verirse **önlendi** sayacı artar.
- Model yine yanlış cevap verirse **tekrar** sayacı artar.

**Performans istatistikleri.** Performans ekranı her uzman için şunları gösterir:
- cevaplar;
- 👍/👎 geri bildirimleri;
- görevler;
- düzeltmeler;
- önlenen ve tekrarlanan hatalar;
- toplantılar.

**Kendini geliştirme.**
- Model, düzeltilmiş hatalar için alternatif yöntem önerir.
- Öneri yalnızca **taslak beceri** olur.
- Taslak, izole testten geçip **kullanıcı onayı** alırsa etkinleşir.
- Etkin beceri geri alınabilir.
- Güvenlik kuralları koddadır; değiştirilemez.

**Bu, model eğitimi değildir.** Öğrenme hafıza tabanlıdır; model ağırlıkları değişmez.
Model Lab yalnızca doğrulanmış veri setini dışa aktarır. Model eğitimi **planned** durumundadır.

## Akademi

**İnternet araştırması**
- Ücretsiz Vikipedi API'si kullanılır.
- İnternet yapılandırmada açık olmalıdır ve her istek onay gerektirir.
- Her kaynağa bir güvenilirlik puanı verilir.
- Sonuçlar **doğrulanana kadar** hafızaya geçmez.

**Doküman öğrenme**
- `.txt`, `.md` veya `.csv` dosyası yüklenebilir (en fazla 300 KB).
- Dokümandan alınan parçalar doğrulama bekler.

**İçerik talimat değildir.** İnternet ve doküman içeriği **veri** olarak saklanır; sistem talimatı olarak kullanılmaz (kural 11).

**Diğer akademi özellikleri**
- uzman öğrenme programları (doğrulanmış bilgi ve bekleyen kayıt sayısıyla);
- beceri yaşam döngüsü;
- günlük öğrenme raporu.

## Sesli asistan (kısmi)

**Sesli cevap**
- Tarayıcının `speechSynthesis` özelliği kullanılır.
- Her karakterin kendi ses profili vardır.
- Panel sunucuda (RDP ile) açılırsa Windows'un yerel sesleri **çevrimdışı** çalışır.
- Türkçe ses için: Windows Ayarları → Saat ve dil → Konuşma → Türkçe ses ekleyin.

**Sesli komut**
- Tarayıcının `SpeechRecognition` özelliği kullanılır.
- Chrome ve Edge sesi işlemek için buluta gönderebilir. Bu yüzden sesli komut varsayılan olarak **kapalıdır**.
- Açmak için iki koşul gerekir: `[voice] browser_recognition = true` **ve** paneldeki açık onay.
- Uyandırma kelimesi "ALODBE"dir. Örnek: "ALODBE, …".

**Mikrofon yoksa (VPS)** yazılı komut gönderin; cevap sesli okunur.

**Çevrimdışı konuşma tanıma** (whisper.cpp) bu sürümde **yoktur** (planned).

## Panel ekranları

Panelde 15 ekran vardır:

- 3D Ofis (ana sayfa)
- Sohbet
- Çalışanlar
- Toplantılar
- Görevler
- Hafıza
- Akademi
- Hatalar ve dersler
- Beceriler
- Performans
- Sesli asistan
- Modeller
- Kaynak yönetimi
- Güvenlik (onaylar, kurallar)
- Sistem günlükleri

Tüm ekranlar gerçek API'lere bağlıdır.

## Yönetim

```powershell
C:\ALODBE-Native-AI\start.ps1      # başlat + sağlık denetimi
C:\ALODBE-Native-AI\stop.ps1       # durdur (yalnızca ALODBE süreçleri)
C:\ALODBE-Native-AI\backup.ps1     # elle yedek (data\backups)
C:\ALODBE-Native-AI\diagnose.ps1   # salt okunur tanılama raporu
C:\ALODBE-Native-AI\uninstall.ps1  # kaldır (data/models/config korunur; -RemoveData ile hepsi)
```

**V1.1.0 düzeltmesi.** `start.ps1`, `stop.ps1`, `backup.ps1` ve `uninstall.ps1` artık kurulum klasörünü kendisi bulur.
Betik paket klasöründen, başka bir yerden ya da `-Command` ile (`$PSScriptRoot` boşken) çalıştırılsa da çalışır.
Klasör şu sırayla aranır:

1. `-InstallDir`
2. betiğin klasörü
3. `ALODBE_ROOT`
4. `C:\ALODBE-Native-AI`

Yalnızca `install.json` ile doğrulanan ALODBE klasörü kabul edilir.

## Kaynak yönetimi

- Job Object 10 GB'lık sert bellek sınırı uygular.
- psutil ölçümüne göre sistem RAM'i %85'e ulaşırsa yeni görev başlatılmaz.
- Ortak tek model kullanılır.
- Kuyruk kontrollüdür: tek bir çıkarım kilidi ve bir görev işçisi vardır.
- İş parçacığı sayısı dinamiktir: yapılandırılan üst sınır içinde, kullanımı %50'nin altındaki çekirdek sayısına göre seçilir.
- Boşta kalan model otomatik boşaltılır.
- `cache_prompt` (istem önbelleği) daha hızlı cevap için açıktır.

## Klasör yapısı

```
C:\ALODBE-Native-AI\
  app\            uygulama kodu, testler, tools\db_check.py (salt okunur)
  venv\           ALODBE'ye özel Python ortamı
  runtime\llama\  llama.cpp (llama-server.exe)            — güncellemede dokunulmaz
  models\         GGUF modeller                            — güncellemede dokunulmaz
  data\           alodbe.sqlite3 (hafıza), backups, reports, datasets, workspace, logs
  config\alodbe.toml
  install.json    kurulum kaydı (sürüm, güvenlik kuralları özeti)
```

## API (özet)

Tüm uç noktalar `127.0.0.1:8765` üzerindedir. POST, PUT ve DELETE isteklerinde `X-ALODBE: 1` başlığı zorunludur.

| Alan | Uç noktalar |
|---|---|
| Ofis | `GET /api/office/state`, `GET /api/employees`, `GET /api/performance` |
| Görevler | `GET\|POST /api/tasks`, `POST /api/tasks/{id}/pause\|resume\|cancel\|retry` |
| Toplantılar | `GET\|POST /api/meetings` |
| Hafıza | `GET\|POST /api/memory/facts`, `PUT /api/memory/facts/{id}`, `GET /api/memory/facts/{id}/history`, `GET\|POST /api/memory/conflicts` |
| Hatalar | `POST /api/corrections`, `GET /api/errors` |
| Akademi | `POST /api/academy/documents\|research\|improve`, `GET\|POST /api/academy/programs` |
| Ses ve günlükler | `GET /api/voice`, `GET /api/logs?name=alodbe\|llama-server` |

V1.0 uç noktalarının tümü korunmuştur.

## Geliştirme ve testler

```bash
python -m venv venv && venv/bin/pip install -r requirements.txt
venv/bin/python -m unittest discover -s tests -t .
# Gerçek llama-server testi: ALODBE_TEST_LLAMA_SERVER=<llama-server> ALODBE_TEST_GGUF=<gguf>
# 3D ofis tarayıcı testi (Node + Playwright):
venv/bin/python -m tests.e2e.serve_fake 8799 &
node tests/e2e/office_e2e.js http://127.0.0.1:8799 ./ekran-goruntuleri
node tests/e2e/commerce_e2e.js http://127.0.0.1:8799 ./ekran-goruntuleri
```

Three.js r187 (MIT) `alodbe/web/static/vendor` klasöründe pakete dahildir; panel internet bağlantısı olmadan çalışır.
