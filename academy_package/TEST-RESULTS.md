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

# ALODBE ACADEMY V2 — Test sonuçları

Tarih: 2026-12-20. Bu dosyadaki sonuçlar gerçekten çalıştırılmış testlerin sonuçlarıdır. Çalıştırılamayanlar **NOT_RUN** olarak işaretlidir.

**Hazırlama ortamı:**
- İşletim sistemi: Linux x86_64. **Windows değil.**
- Python 3.12.3, Chromium (Playwright), pwsh 7.4.6.
- Kaynaktan derlenmiş `llama-server` ve **rastgele ağırlıklı test GGUF'u**. Bu gerçek bir dil modeli değildir.

## Özet

| Test | Sonuç |
|---|---|
| Birim ve entegrasyon (`python -m unittest discover -s tests -t .`, gerçek llama-server ile) | **143 test: 142 PASS, 0 FAIL, 1 NOT_RUN** (Windows Job Object) |
| Bunun içinde Akademi V2 (`tests/test_academy_v2.py`) | **18 PASS** (gerçek llama-server sınav testi dahil) |
| İçerik derleme ve doğrulama (`tools/build_academy.py`) | **PASS**: 11 dosya; tekrar, sınav-eğitim benzerliği ve eksik seviye kontrollerinde sorun yok |
| Akademi tarayıcı testi (`tests/e2e/academy_e2e.js`) | **15/15 PASS** |
| 3D ofis tarayıcı testi (regresyon) | **33/33 PASS** |
| Telefondan erişim tarayıcı testi (regresyon) | **11/11 PASS** |
| PowerShell sözdizimi (`install.ps1`, `verify.ps1`, `rollback.ps1`, uygulamanın `install.ps1` ve `update.ps1` betikleri) | **PASS** (pwsh ayrıştırıcı) |
| Port çakışma denetimi (Tailscale serve dinleyicisi yok sayılır; 127.0.0.1 ve 0.0.0.0'daki diğer süreçler yakalanır), sahte bağlantılarla pwsh testi | **PASS** (4/4) |
| Paket bütünlüğü (`checksums.sha256` ve uygulamanın `SHA256SUMS.txt` dosyası, pwsh `Get-FileHash`) | **PASS**, 0 uyuşmazlık |
| Açılmış paketten temiz venv ve `python -I` ile testler | **143 test: 142 PASS, 1 NOT_RUN** |
| Kurulumun Python adımları, V1.1.1 (şema 2) verisi üzerinde | **PASS** (aşağıda) |

## Akademi V2 testlerinin kapsamı

- **Göç:** V1.0.001 veritabanı şema 3'e, V1.1.x (şema 2) veritabanı şema 3'e veri kaybı olmadan taşınır. Göç ikinci açılışta tekrarlanmaz.
- **İçe aktarma:**
  - Kayıtlar `pending` durumunda gelir.
  - Hafıza aramasında ve ajanın sistem isteminde **görünmez**.
  - İkinci içe aktarma 0 kayıt ekler.
  - Geçersiz paket ve bilinmeyen ajan reddedilir.
- **Onay:**
  - Uzman paketi yalnızca o uzmanın hafızasına, ortak paket ortak hafızaya bir kez yazılır.
  - Kaynak alanı korunur. Hafıza türleri doğru eşlenir (hata → experience).
  - İkinci onay tekrar yazmaz.
- **Ret ve geri alma:**
  - Tek kayıt reddi ve paket reddi çalışır.
  - Geri alma bilgiyi pasifleştirir, silmez.
  - Kullanıcının önceden var olan aynı içerikli bilgisine dokunulmaz.
  - Geri alınmış paket yeniden kurulunca kayıtlar yeniden onaya düşer.
- **Çelişki ve sürüm:** Çelişki önizlemesi çalışır. Paketin yeni sürümü yalnızca yeni kaydı onaya düşürür.
- **Tam paket:** 540 kayıt ve 213 soru onay bekler. Etkin hafızaya 0 kayıt girer. 10 ajanın her seviyesinde en az 4 soru vardır. Sınav soruları hafızaya yazılmaz.
- **Sınav (betikli motorla):**
  - Doğru cevaplarla %100 alınır ve sınav geçilir.
  - 1/2 doğru cevapla %50 alınır ve sınav kalınır. Bu durumda tekrar eğitim planı ve "Tekrar: konu" programı oluşur, haftalık raporda görünür.
  - Model yoksa sınav başlamaz (puan yok).
  - RAM %85 meşgulse sınav başlamaz.
  - Kuyruktaki sınav iptal edilebilir.
  - Yeniden başlatmada yarıda kalan sınav puansız `failed` olur.
  - Ortak sınavı EMRE cevaplar.
- **Sınav (gerçek llama-server ile):** Hat uçtan uca çalışır. Puan, modelin gerçek cevabındaki anahtar kelime eşleşmesinden hesaplanır.
- **CLI ve API:** CLI içe aktarma, durum, onay ve geri alma çalışır; çıktılar ASCII'dir (Windows kod sayfası). API'de bütün `/api/academy/v2/*` uçları, `X-ALODBE` başlığı olmadan 403, bilinmeyen paket için 404 ve sorusu olmayan seviye için 400 döner.

## Kurulum benzetimi (Linux, Python adımları)

Açılmış paketin uygulaması, V1.1.1 durumundaki (şema 2) bir veritabanı ve yapılandırma üzerinde çalıştırıldı:

1. `db_check` (önce) → `upgrade-config` → `migrate`: şema 3, `migrated_from` 2, bütünlük ok.
2. `db_check --compare`: sorun yok (veri kaybı yok).
3. `academy import`: 540 kayıt ve 213 soru eklendi.
4. İkinci `academy import`: 0 eklendi (idempotent).
5. `academy status`: 11 paket `pending`. Paket kayıt sayıları manifestle eşleşiyor. Etkin hafızada onaysız kayıt: 0.
6. `academy approve --pack academy-v2.ethem`: 48 bilgi yazıldı. `rollback` (manifestteki 11 paket): 48 bilgi pasifleştirildi.
7. Geri almadan sonra yeniden içe aktarma: 540 kayıt yeniden onay bekliyor.

## NOT_RUN

| Öğe | Neden |
|---|---|
| `install.ps1`, `verify.ps1` ve `rollback.ps1` betiklerinin Windows Server'da gerçek çalıştırması (zamanlanmış görev, servis durdurma ve başlatma, geri dönüş) | Windows yok. Yalnızca sözdizimi ve Python adımları test edildi. |
| `update.ps1` ile 1.1.1'den 1.2.0'a gerçek Windows güncellemesi | Windows yok. Python adımları test edildi. İlk paketin (SHA cdfa33e7…) kullanıcı sunucusundaki denemesi, Tailscale serve dinleyicisi yüzünden "port kullanılıyor" hatasıyla durdu; değişiklik yapılmadan servis eski sürümle yeniden başladı. Bu pakette düzeltildi. |
| Sunucudaki gerçek modelle (Qwen3-4B) seviye sınavları ve gerçek başarı puanları | Hazırlama ortamında gerçek model yok. **Hiçbir ajan için gerçek sınav puanı yoktur.** |
| Eğitim içeriğinin kaynaklardan birebir doğrulanması | İnternet erişimi yoktu. Bütün kayıtlar `onay_bekliyor`. |
| Windows Job Object testi | Yalnızca Windows'ta çalışır. |
