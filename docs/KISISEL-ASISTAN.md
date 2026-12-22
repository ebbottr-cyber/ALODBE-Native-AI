# Kişisel asistan: günlük yaşam, Türkçe ve kendi kendine eğitim (V2.1.0)

## Sohbette doğrudan çalışan komutlar

Bunlarda tarih ve tutar modele tahmin ettirilmez; dil modeli kapalıyken de çalışır.

| İş | Örnek |
|---|---|
| Hatırlatıcı | `yarın 9'da doktoru aramamı hatırlat`, `her pazartesi 10'da toplantıyı hatırlat`, `#3 hatırlatıcıyı sil` |
| Listeler | `alışveriş listesine süt ve ekmek ekle`, `alışveriş listesinden sütü çıkar`, `yapılacaklarım` |
| Harcama | `markete 450 TL harcadım`, `bu ay ne kadar harcadım`, `son harcamayı sil` |
| Tarih ve hesap | `29 Ekim'e kaç gün var`, `2 su bardağı un kaç gram`, `850 TL %20 indirimli kaç` |
| Türkçe | `yazım denetle: …`, `"alodbe bey" değil "ALODBE Bey" yazılır` |
| Özet | `bugün neyim var`, `neler yapabilirsin?` |

Panelde **Günlük yaşam** ekranı aynı kayıtları gösterir. Hatırlatıcı bildirimi yalnızca panel açıkken çıkar; kapalıyken zamanı gelenler ilk açılışta
üst şeritte görünür. Saat, sunucunun saatidir.

## Bilgi bankası

27 günlük yaşam ve 6 Türkçe konusu vardır (`alodbe/assistant/knowledge`). Metinler yapay zekâ derlemesidir ve gösterilen kurumlardan **birebir doğrulanmamıştır**.
Sağlık, hukuk ve resmî işlemlerde son karar için yetkili kuruma başvurun. Canlı hava durumu, haber ve dinî bayram takvimi yoktur; asistan bunları uydurmaz.

## Türkçe denetimi

Modelin her cevabı gönderilmeden önce denetlenir. Kesin yanlışlar (herkez, yalnış, geliyormu, Türkiyede, 25 %) düzeltilir. Çince karakter, İngilizce cümle veya Türkçe
harflerin kullanılmaması gibi ağır sorunda cevap modele bir kez yeniden yazdırılır. Kod, bağlantı ve tırnak içi metne dokunulmaz. Anlama bağlı olanlar (bende / ben de) yalnızca
uyarı olarak sayılır. Akan önizlemede düzeltme öncesi metin kısa süre görünebilir. Son iki haftada üç kez ve üstü yinelenen hata türü, sonraki isteme uyarı olarak eklenir.

## Kendi kendine eğitim

1. **Sor:** günlük yaşam, Türkçe, e-ticaret sorularından ve *Hatalar* ekranındaki düzeltmelerinizden zamanı gelen seçilir. Düzeltmeleriniz önceliklidir.
2. **Ölç:** cevap anahtar kelimelerle puanlanır. Bu ölçüt yaklaşıktır; doğru ama farklı sözcüklü cevap yanlış sayılabilir.
3. **Ders bul:** yanlışsa bilgi bankasının ilgili bölümü öne konup soru yeniden sorulur.
4. **Sına:** ders işe yaradıysa ayrı bir kontrol sorusu sorulur. Ders o soruyu bozuyorsa reddedilir.
5. **Kullan:** geçen ders benzer sorularda o bölümü öne alır. Panelden kapatılabilir. Bilinen sorular 3, 7, 21 ve 45 gün aralıkla yinelenir.

Gece 01.00–06.00 arasında, en çok 12 soruyla çalışır (varsayılan açık). Kullanıcı işi, sınav, son 15 dakikada mesaj, %70 üstü CPU veya %85 üstü RAM varsa bekler; aynı anda tek model isteği çalışır.
**Kendi kendine eğitim** sekmesinden hemen başlatılır, durdurulur veya kapatılır. Tam ölçüm: `TRAIN.ps1 -WithModel -Count 20`.

**Ne değildir:** model ağırlıkları eğitilmez. Yalnızca CPU ve 10 GB bellek sınırında 8B modele ince ayar yapmak gerçekçi değildir. Doğrulanmış soru-cevaplar *Model Lab* veri setine
aktarılabilir ve ileride GPU'lu bir makinede kullanılabilir. Asistan kaynak kodunu, izinlerini ve güvenlik kurallarını değiştiremez; modelin ürettiği metin ders yapılmaz.
