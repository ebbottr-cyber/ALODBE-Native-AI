# Değişiklik günlüğü

## V2.2.0 — 2026-12-22 (Sesli komut)

- Yerel sesli komut: uyandırma adı, konuşma sonu algılama, iki aşamalı Türkçe tanıma, yanlış duyulan komutların onarımı. İsteğe bağlı kurulum: `-WithVoice`.
- Yerel Türkçe ses; cevap akarken cümle cümle okunur, geç kalırsa "Bakıyorum" denir. Sayı, saat, tutar ve yüzde okunacak hâle getirilir.
- "Dur" ile söz kesme, "tekrar et", adsız devam sorusu, **Konuş** düğmesi, canlı durum ve duyulan metin.
- Sesli sorularda dil modeline kısa cevap yönergesi; ardışık sorular aynı konuşmada kalır.
- `alodbe voice status | install | test | browser-on | browser-off` komutları.
- Veritabanı şeması değişmedi (5).

## V2.1.0 — 2026-12-22 (Kişisel asistan)

- Kendi kendine eğitim: soru çözme, yanlıştan ders bulma, dersi kontrol sorusuyla sınama, aralıklı tekrar, gece programı ve panel. Kullanıcının düzeltmeleri önceliklidir.
- Türkçe denetimi: kesin yazım yanlışlarının düzeltilmesi, yabancı dil sızmasında bir kez yeniden yazdırma, kişisel sözlük, sık hatalardan uyarı.
- Günlük araçlar: hatırlatıcı (yinelenen dahil), alışveriş ve yapılacaklar listesi, harcama takibi, tarih, ölçü ve yüzde hesabı, gün özeti.
- 27 günlük yaşam ve 6 Türkçe konusundan oluşan bilgi bankası; 33 çalışma ve 33 ayrı sınav sorusu.
- Türkçe ekleri bozmamak için düşük tekrar cezası ve daha dar örnekleme ayarları.
- Şema 5 (yalnızca yeni `assistant_*` tabloları). ROLLBACK 2.0.0 (şema 4) hedefini de destekler.

## V2.0.0 — 2026-12-22 (Commerce Hunter)

- Tek merkezî asistanın kullandığı 15 e-ticaret aracı, 23 alanlık bilgi bankası, 8 örnek vaka ve komut senaryoları.
- Tarihli, kaynaklı ve düzenlenebilir vergi/komisyon parametreleri; KDV nakit akışı ile muhasebesinin ayrılması; üç senaryo.
- 100 puanlık fırsat puanı, bağımsız güvenilirlik puanı ve kritik verisi eksik ürünlerde otomatik onay engeli.
- Kalıcı görev kuyruğu, isteğe bağlı otonom araştırma, günlük TOP 100, haftalık kategori analizi, Excel aktarımı.
- Commerce AI paneli (18 bölüm, mobil uyumlu) ve sohbette Türkçe komutlar.
- Sürümlü öğrenme kuralları: taslak, geçmiş veride sınama, kullanıcı onayı, geri çekme.
- Şema 4 (yalnızca yeni `commerce_*` tabloları). HEALTHCHECK, TRAIN ve ROLLBACK betikleri.
- Not: eski Akademi arşivinin dış `install.ps1` betiği V2.0.0'ı tanımaz. Onaylı eğitim kayıtları korunur; Akademi'yi ilk kez kuracaksanız önce onu, sonra V2.0.0'ı kurun.

## V1.2.2 — Hız ve Eğitim

- Kalıcı Hızlı, Dengeli ve Eğitim profilleri, sohbet akışı, son yanıt hızı ve profilli ölçüm geçmişi.
- Ajan bazlı hafıza arama önbelleği, onaylı dersler için yerel konu araması.
- Elle başlatılan çalışma sırası, varsayılan olarak açık gece tekrarı (01.00–05.00), sabah özeti (07.00), tamamlanan konuların kapatılması.
- Aynı model ve sorularla yapılan sınavlar için puan farkları ve günlük rapor.
- Şema 3 korunur. Uygulama ve Akademi güncelleme betikleri 1.2.0 ve 1.2.1 kurulumlarını destekler.

## V1.2.1 — Akademi düzeltmeleri

- Sınav puanlaması Türkçede yaygın olumsuzluk kalıplarını referans cevapla karşılaştırır. Bu kontrol tüm anlam çelişkilerini yakalayamaz.
- RAM beklemesi iptalle kesilir. Devam eden model çağrısının geç gelen cevabı puana katılmaz.
- Önceki sınav sonuçları ve veritabanı şeması korunur.

## V1.2.0 — 2026-12-20 (Akademi V2)

### Eklenenler
- **Akademi V2 eğitim onay merkezi:** Eğitim paketleri onay bekleyerek içe aktarılır. Panelde ajan, konu, yeni kayıt, tür, kaynak, çelişki ve sınav durumu görünür. Kayıt bazında ret ve toplu onay vardır. Onaylanmayan kayıt etkin hafızaya girmez.
- **Seviye sınavları (5 seviye, %85 eşik):** Gerçek model cevabı anahtar kelime ölçütüyle puanlanır. Tek iş parçacığında, RAM %85 korumasıyla çalışır. Kuyruktaki sınav iptal edilebilir. Yarıda kalan sınav puansız "başarısız" olur.
- **Tekrar eğitim planları** ve öğrenme programına "Tekrar: konu" maddesi.
- **Haftalık gelişim raporu** (`data\reports\haftalik-<tarih>.md`).
- **Eğitim içeriği V2.0.0** (`academy_src/`): ortak eğitim + 10 ajan. Toplam 341 bilgi, 110 soru-cevap, 36 senaryo, 27 hata, 26 karar ve ayrı tutulan 213 sınav sorusu. Hepsi "onay_bekliyor" durumundadır.
- `tools/build_academy.py`: içeriği doğrular (tekrar, sınav-eğitim benzerliği, eksik seviye) ve JSON veri setleri üretir. `tools/build_academy_package.py`: `ALODBE-ACADEMY-V2.zip` paketini üretir.
- CLI: `python -m alodbe academy import|status|approve|reject|rollback`.
- Veritabanı şeması **3** (yalnızca ekleme): `training_packs`, `training_items`, `exam_questions`, `exam_runs`, `exam_answers`, `retraining_plans`.

### Düzeltilenler
- **Tailscale açıkken güncelleme duruyordu:** `tailscale serve` kendi Tailscale adresinde de 8765 portunu dinliyor. `update.ps1` ve `install.ps1` bunu yabancı bir süreç sanıp güncellemeyi durduruyordu. Artık yalnızca yerel (127.0.0.1, ::1) ve tüm adresleri (0.0.0.0, ::) dinleyen, Tailscale'e ait olmayan süreçler çakışma sayılıyor. Hata mesajı süreç adını ve PID'yi gösteriyor.

### Değişenler
- `update.ps1`: V1.1.1 ve V1.2.0'dan güncelleme desteklenir. Göç sonrası şema 3 beklenir. Sağlık denetimine Akademi V2 uç noktası eklendi.
- Geri alma yalnızca eğitim paketinin yazdığı bilgiyi pasifleştirir. Kullanıcının önceden var olan aynı içerikli bilgisine dokunulmaz.

## V1.1.1 — 2026-12-20

### Eklenenler
- **Telefondan erişim (Tailscale):** `remote-access.ps1` ile açılır, kapatılır ve durumu görülür. Port internete açılmaz; yalnızca Tailscale hesabınızdaki cihazlardan erişilir.
  - Şifreli giriş sayfası. Şifre PBKDF2-SHA256 özeti olarak saklanır.
  - HttpOnly, Secure ve SameSite=Strict oturum çerezi, 12 saat süreli.
  - Hatalı girişlerde kilitlenme.
  - Funnel (herkese açık) istekleri reddedilir.
  - Uzaktan isteklerde Origin yalnızca `https://<Tailscale adı>` olabilir.
- Panel: Güvenlik ekranında "Telefondan erişim" kartı ve uzaktan bağlantıda Çıkış düğmesi.
- 3D ofis: dar ve dikey ekranlarda (telefon) kamera, ofisi sığdıracak şekilde otomatik uzaklaşır.

### Düzeltilenler
- **Windows güncelleme hatası (V1.1.0):** `update.ps1` testlerinden biri Windows'ta başarısız oluyordu. Bu yüzden güncelleme otomatik olarak geri alınıyordu.
  - Neden: Yönlendirilmiş Python çıktısı Windows kod sayfasını kullanıyor ve Türkçe karakterler ("kayıt azaldı") yazılamıyordu.
  - Çözüm: Makinenin okuduğu JSON çıktıları artık ASCII-güvenli. Çökme yerine kaçış karakteri yazılıyor.
  - Bunu denetleyen bir regresyon testi eklendi.

## V1.1.0 — 2026-12-20

### Eklenenler
- **3D AI Ofis (Three.js r187, pakete dahil):** cam bölmeli genel müdür, yardımcı, 8 uzman masası, toplantı, akademi,
  sunucu ve dinlenme alanları; canlı görev/sunucu ekranları; gündüz/gece; döndürme/yakınlaştırma; dokunmatik;
  düşük/orta/yüksek kalite; WebGL yoksa 2D yedek görünüm.
- **10 özgün küre robot karakter** (EMRE, BERFİN, SEVİL, BERNA, ARIN, SİNEM, ORHAN, ETHEM, EFE, ORHAN Y): rol istemi,
  yüz ifadeleri, ses profili, uzman hafızası. Animasyonlar backend `agent_state` durumlarına bağlıdır; karaktere tıklayınca özel sohbet açılır.
- **Hiyerarşik görevler:** EMRE planlar ve atar, uzmanlar yürütür, BERFİN raporlar; öncelik, zamanlama, tekrar,
  duraklat/devam/iptal/yeniden dene, onay sonrası devam, %85 RAM koruması.
- **Toplantılar:** yalnızca EMRE/BERFİN düzenler; katılımcı görüşleri ve BERFİN kararı kaydedilir.
- **Hafıza şema v2:** türler (bilgi/yöntem/deneyim/görev/kısa süreli), kapsamlar (ortak/uzman/özel) ve backend yetki
  denetimi, güven puanı, çelişki tespiti ve çözümü, sürümlü düzeltme geçmişi.
- **Hatadan öğrenme:** Düzelt düğmesi ile hata kaydı, tekrar önleme, önlendi/tekrar sayaçları, uzman performansı.
- **Akademi:** Vikipedi araştırması (onaylı, güvenilirlik puanlı, doğrulanana kadar beklemede), doküman öğrenme,
  uzman öğrenme programları, öz-gelişim önerisi (taslak beceri → test → kullanıcı onayı → geri alınabilir).
- **Sesli asistan (kısmi):** karakter ses profilleri ile sesli cevap; "ALODBE" uyandırma kelimesi; sesli komut varsayılan kapalı ve onaylı.
- **15 panel ekranı**, tamamı gerçek API verisiyle.
- **update.ps1:** yedek, SQLite bütünlük ve veri kaybı denetimi, şema göçü, testler, sağlık denetimi, otomatik geri dönüş.
- `tools/db_check.py` (salt okunur DB denetimi), `migrate` ve `upgrade-config` komutları.

### Değişenler
- RAM bütçesi 12 GB → **10 GB** (yükseltmede yapılandırma yalnızca sıkılaştırılır).
- Güvenlik kuralları 10 → 12 (içerik veri olarak; trading ve 3000 portu dahil başka servislere erişim yok).
- `fetch_url`: yerel/özel ağ adresleri, 3000 ve 8765 portları ve yönlendirmeyle bunlara gidiş engellenir.
- Dinamik iş parçacığı sayısı ve `cache_prompt`.

### Düzeltilenler
- `start.ps1`, `stop.ps1`, `backup.ps1`, `uninstall.ps1`: `$PSScriptRoot` boşken veya paket klasöründen
  çalıştırıldığında yanlış `InstallDir` hatası; kurulum klasörü artık `install.json` ile doğrulanarak bulunur.

### Henüz yok (planned)
- Çevrimdışı konuşma tanıma (whisper.cpp), gerçek model eğitimi (fine-tuning), "Öğreniyor" durumunu tetikleyen arka plan işi.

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
