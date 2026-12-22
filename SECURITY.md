# Güvenlik

## Değiştirilemez kurallar

Kurallar `alodbe/guardian/rules.py` içinde koddadır. Yapılandırma dosyası ve ALODBE'nin kendisi bunları değiştiremez.
Kurulum bu dosyanın SHA256 özetini `install.json` (`RulesSha256`) içine yazar; özet uyuşmazsa ALODBE **başlamaz**.

1. ALODBE kendi güvenlik kurallarını değiştiremez.
2. Yönetici yetkileri kapalıdır; sistem ayarı değiştiren araç yoktur. Servis **LocalService** hesabıyla çalışır.
3. Dosya silme, var olan dosyanın üzerine yazma ve dış sistemlere veri gönderme **kullanıcı onayı** gerektirir.
4. Dosya araçları yalnızca `data\workspace` klasöründe çalışır (yol kaçışı engellenir).
5. Öğrenilen beceriler **metin prosedürüdür**; ALODBE öğrendiği kodu çalıştıramaz (kod çalıştırma eylemi DENY).
6. İnternet erişimi varsayılan **kapalıdır**; açıkken de her ağ isteği onay gerektirir. Tek istisna, aşağıdaki Commerce Hunter iznidir.
7. Otonom görevler varsayılan **kapalıdır**; açılırsa yalnızca yerleşik güvenli işler (günlük rapor) çalışır.
8. Trading sistemleriyle hiçbir entegrasyon yoktur; emir, cüzdan veya borsa aracı bulunmaz (TRADING eylemi DENY).
9. ALODBE en fazla **10 GB** RAM kullanır; sistem RAM'i %85'i aşarsa yeni görev başlatılmaz.
10. Aynı anda en fazla bir model yüklüdür ve tek bir çıkarım çalışır; on karakter aynı modeli sırayla kullanır.
11. İnternetten ve dokümanlardan gelen içerik **veridir**; sistem talimatı olarak kabul edilmez.
12. ALODBEBTC, BEALOD, ETRE ve 3000 portu dahil başka servislere ve trading sistemlerine erişilmez.

## Eylem politikası

| Eylem | Karar |
|---|---|
| Hafıza okuma/yazma, çalışma alanında okuma ve yeni dosya | İzin |
| Var olan dosyanın üzerine yazma, dosya silme | Onay |
| Ağdan getirme / dışarı gönderme | Onay (internet kapalıyken **ret**) |
| Sistem değişikliği, yönetici, kod çalıştırma, trading, kural değişikliği | **Ret** |

Onaylar tek kullanımlıktır: onaylanan işlem bir kez çalıştırılır; çalıştırma anında karar yeniden denetlenir.

## Kaynak denetimi

- **Windows Job Object:** `serve` süreci kendini 10 GB commit sınırlı bir işe alır; `llama-server` alt süreci aynı işe girer.
  Model ağırlıkları `--load-mode none` (eski sürümlerde `--no-mmap`) ile özel belleğe yüklenir, böylece sınır gerçek
  kullanımı kapsar. `KILL_ON_JOB_CLOSE` ana süreç kapanınca alt süreci de sonlandırır. Öncelik: düşük (below normal).
- **psutil:** süreç ağacının belleği (rss/private) ölçülür; bütçe aşımında ve sistem RAM'i %85 üzerindeyken yeni görev reddedilir.
  Model yüklemeden önce tahmini bellek (dosya boyutu + context) bütçe ve sistem sınırıyla karşılaştırılır.
- **Kilitler:** tek model yükleme/boşaltma kilidi ve tek çıkarım kilidi; boşta boşaltma, çalışan çıkarımı kesmez.

## Ağ ve panel

- Panel yalnızca `127.0.0.1:8765` üzerinde dinler; yapılandırmada başka adres reddedilir.
- Host başlığı denetimi (DNS rebinding), POST/DELETE için zorunlu `X-ALODBE: 1` başlığı ve Origin denetimi (CSRF),
  `Content-Security-Policy: default-src 'self'`, `X-Frame-Options: DENY`, API belgesi uç noktaları kapalı.
- `llama-server` yalnızca `127.0.0.1` üzerinde rastgele boş bir portta başlatılır; web arayüzü kapalıdır.
- Model indirme yalnızca kullanıcı panelde/komut satırında lisans adını açıkça kabul ettiğinde yapılır.

## Kurulum güvenliği

- Paket dosyaları `SHA256SUMS.txt` ile doğrulanır; bağımlılıklar paketteki tekerleklerden `--require-hashes` ile çevrimdışı kurulur.
- llama.cpp yalnızca GitHub'ın verdiği SHA256 özeti eşleşirse kurulur.
- `C:\Python312` site-packages'a dokunulmaz; ALODBE kendi venv'ini kullanır.
- Kurulum klasöründe miras izinler kaldırılır: Yöneticiler/SYSTEM tam, LocalService ve Users okuma; LocalService yalnızca
  `data` ve `models` klasörlerine yazabilir.
- Başka bir uygulamaya ait klasör, görev veya port bulunursa kurulum durur; mevcut servislere dokunulmaz.

## Commerce Hunter (V2.0.0)

- **İki aşamalı izin:** yönetici PowerShell'den ağ iznini açar; kullanıcı her kaynağı panelden ayrıca onaylar. İkisi de varsayılan kapalıdır.
  İzin verildikten sonra o kaynağa yapılan okuma istekleri tek tek sorulmaz (otonom araştırma için gereklidir).
- Alan adları koddadır. Yalnızca HTTPS ve GET kullanılır. Sepet, ödeme, sipariş, oturum ve mesaj adresleri kapalıdır; özel ağ adreslerine gidilmez.
- robots.txt, `Retry-After`, en az bekleme süresi ve günlük istek sınırı uygulanır. CAPTCHA, giriş ve erişim engeli aşılmaz.
- Satın alma, sipariş, ödeme ve tedarikçi mesajı için **araç ve uç nokta yoktur**; ilgili eylemler kuralda `DENY`dir.
- Web metni veridir: temizlenir, talimat kalıpları işaretlenir, puanı veya izinleri değiştiremez. Excel çıktısında formül çalıştırılmaz.
- Öğrenilen kurallar yalnızca kapalı bir veri biçimidir (kod değildir). Vergi oranını değiştiremez; test ve onay olmadan etkinleşmez.

## Kendi kendine eğitim (V2.1.0)

- Ders yalnızca paketteki bilgi bankasından bir bölüm olabilir; model, web veya sohbet metni ders olamaz. Kontrol sorusunu bozan ders etkinleştirilemez.
- Kaynak kod, izinler, güvenlik kuralları ve model ağırlıkları değişmez. Dersler kapatılabilir; denemeler ve sonuçları saklanır.
- Model, günlük araçla kayıt ekleyebilir; silme, kapatma ve sözlük değişikliği yalnızca kullanıcının kendi mesajıyla veya panelden olur.

## Hafıza yetkisi (V1.1.0)

- Kapsamlar backend'de denetlenir: `shared` herkes, `employee` sahibi ve yöneticiler (EMRE, BERFİN), `private` yalnızca yöneticiler.
- Bir uzman yalnızca kendi uzman hafızasına yazabilir. Web ve doküman kaynaklı bilgiler kullanıcı doğrulayana kadar beklemede kalır.
- Düzeltmeler eski sürümü silmez; silme bilgiyi pasifleştirir.

## Web getirme sınırları (V1.1.0)

- Yalnızca http/https. `localhost`, `.local/.internal/.lan`, özel/döngü/bağlantı-yerel/çok noktaya yayın IP adresleri
  (ör. 127.0.0.1, 10.x, 192.168.x, 169.254.169.254, ::1, 0.0.0.0) ve **3000 / 8765 portları** reddedilir.
- Her yönlendirme hedefi aynı denetimden yeniden geçer.

## Sesli komut

- Yerel ses (`-WithVoice`): ses panelden bu sunucuya gelir, bellekte çözülür, diske ve günlüğe yazılmaz. "ALODBE" denmeden duyulan konuşmanın metni panele de geri verilmez.
- Mikrofon yalnızca kullanıcı açınca dinler. Bir kayıt en çok 20 saniyedir. Uçlar diğer yazma uçlarıyla aynı köken, başlık ve oturum denetiminden geçer.
- Modeller sabit GitHub adreslerinden, sabit boyut ve SHA256 ile iner; arşivden yalnızca listelenen dosyalar çıkarılır. Python paketleri özetli kilit dosyasından kurulur.
- Kişi tanıma yoktur: mikrofona erişen herkes komut verebilir. Satın alma, ödeme ve dış mesaj yasakları sesli komutta da geçerlidir.
- Tarayıcı tanıması (Chrome/Edge) sesi buluta gönderebilir; varsayılan kapalıdır, yönetici izni **ve** panelde açık onay gerekir.

## Güncelleme güvenliği

- `update.ps1` önce yedek alır, DB bütünlüğünü ve kayıt sayılarını karşılaştırır; herhangi bir hatada uygulama, venv,
  veritabanı, yapılandırma ve `install.json` otomatik geri yüklenir. `models` ve `runtime` klasörlerine dokunulmaz.

## Telefondan erişim (V1.1.1)

- Panel her zaman yalnızca `127.0.0.1`'de dinler. Uzaktan erişim yalnızca `tailscale serve` üzerinden sağlanır; portu internete açan bir ayar yoktur.
- `[remote] hosts` yalnızca `.ts.net` Tailscale adlarını kabul eder. Bu ayar `remote-access.ps1` (Yönetici) tarafından yazılır. ALODBE süreci yapılandırma klasörüne yazamaz.
- Uzaktan gelen her istek, giriş sayfası dışında geçerli bir oturum çerezi gerektirir. Oturum çerezi HttpOnly, Secure ve SameSite=Strict'tir; oturumlar bellekte tutulur ve yeniden başlatmada silinir.
- Şifre en az 10 karakterdir ve PBKDF2-SHA256 ile 600.000 turda saklanır. 5 dakika içinde 5 hatalı denemeden sonra giriş kilitlenir.
- `Tailscale-Funnel-Request` başlığı taşıyan istekler (herkese açık internet) her durumda reddedilir.
- Yerel Host ile gelen ama yönlendirilmiş (`X-Forwarded-*`) bir istek yerel sayılmaz.

## Akademi V2 eğitim paketleri (V1.2.0)

- İçe aktarılan eğitim kayıtları **onay bekler**. Onay yalnızca kullanıcının panelden veya komut satırından verdiği açık kararla olur. Kurulum betiği hiçbir şeyi onaylamaz.
- Paket içeriği veri olarak saklanır ve doğrulanır (tür, seviye, kaynak, doğrulama alanı zorunlu). İçindeki metinler sistem talimatı olarak çalıştırılmaz. Paket kod içermez.
- Sınav soruları ve cevapları hafızaya ve sohbet geçmişine yazılmaz.
- Geri alma bilgi silmez, yalnızca pasifleştirir. Yalnızca eğitim kaydının kendi yazdığı bilgi pasifleşir.
- Sınavlar tek tek çalışır. Sistem RAM'i %85'i aşarsa yeni soru başlatılmaz. Trading servislerine ve 3000 portuna erişilmez.
- ARIN içeriği yalnızca eğitim amaçlıdır: yatırım tavsiyesi, emir veya trading sistemi erişimi yoktur. ETHEM içeriği yalnızca savunma amaçlıdır.

## Güvenlik sorunu bildirme

Sorunları GitHub deposunda (ebbottr-cyber/ALODBE-Native-AI) özel güvenlik bildirimi ile iletin.
