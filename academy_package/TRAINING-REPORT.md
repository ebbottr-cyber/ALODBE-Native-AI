# ALODBE ACADEMY V2 — Eğitim raporu (içerik V2.0.0)

Tarih: 2026-12-20. Uygulama sürümü 1.2.2. Eğitim içeriği V2.0.0.

## Bu eğitim nedir, ne değildir

- **Model fine-tuning değildir.** Model ağırlıkları değişmez.
- Onaylanan eğitim kayıtları ilgili ajanın hafızasına yazılır. Ajan cevap verirken bunları bağlam olarak kullanır: hafıza ve akademi tabanlı öğrenme.
- Bütün kayıtlar **onay bekler**. Kurulum hiçbir şeyi onaylamaz. Onaylanmayan kayıt etkin hafızaya girmez.
- Sınav soruları eğitim verisinden **ayrı** dosyalardadır (`academy/exams/`). Hafızaya yazılmaz. Derleme aracı, sınav sorusunun bir eğitim kaydına çok benzemesini (Jaccard ≥ 0,6) hata sayar.

## Kaynak ve doğrulama durumu

- İçerik, yapay zekâ (Claude) tarafından **genel bilgiyle** yazıldı. Her konunun başında başvurulan standart veya kaynak adı yazılıdır. Örnekler: NIST SP 800-61 ve 800-63B, OWASP Top 10, PEP 8, RFC 9110, KVKK, SPK yatırımcı yayınları, Wilder (RSI), Markowitz.
- Bu kaynaklar hazırlama sırasında açılıp **birebir doğrulanmadı**. İnternet erişimi yoktu.
- Bu nedenle her kaydın doğrulama alanı `onay_bekliyor`dur. Kaynak alanında da bu açıkça yazılıdır: "hazırlayan: Claude (yapay zekâ, genel bilgi); kaynaktan birebir doğrulanmadı".
- Onaylamadan önce özellikle tarih, sayı, mevzuat ve eşik değerlerini kontrol edin. Örnekler:
  - 14 günlük cayma hakkı
  - RSI 70/30 eşikleri
  - MACD 12/26/9 periyotları
  - NIST parola yönergesi

## Kapsam sınırları

- **ARIN:** Yalnızca eğitim amaçlı finans okuryazarlığıdır. Yatırım tavsiyesi, alım-satım veya emir yoktur. Trading sistemlerine (ALODBEBTC, BEALOD, ETRE, 3000 portu) erişim yoktur. Risk limitleri otomatik gevşetilmez. Backtestte zaman sıralı ayrım ve ayrı holdout kullanılır.
- **ETHEM:** Yalnızca savunma odaklıdır. Saldırı aracı, istismar veya izinsiz erişim yöntemi yoktur.
- **ORHAN, SİNEM, SEVİL, EFE:** Kod çalıştırma, hesaba gönderi, satın alma veya sistem değişikliği yetkileri eklenmedi. İçerik bu sınırları pekiştirir.

## Hedefe göre gerçek sayılar

Yönerge, her ajan için şu hedefleri koydu: 300 bilgi, 150 soru-cevap, 100 senaryo, 50 hata, 50 karar ve 100 sınav sorusu.

Bu sürümde hedeflerin **çok altında** kalındı. Neden: yönerge, sayıları doldurmak için tekrarlı veya uydurma içerik üretilmemesini istiyor ve tek seferde bu kalitede yaklaşık 7.500 kayıt üretilemedi. Bu bir **ilk dalga**dır.

| Ajan | Bilgi | Soru-cevap | Senaryo | Hata | Karar | Sınav sorusu (S1–S5) |
|---|---|---|---|---|---|---|
| Ortak eğitim | 40 | 11 | 5 | 4 | 3 | 13 (4/3/3/1/2) |
| ALODBE-EMRE | 30 | 9 | 4 | 3 | 4 | 20 (4×5) |
| BERFİN | 30 | 10 | 3 | 3 | 3 | 20 (4×5) |
| SEVİL | 30 | 10 | 3 | 2 | 2 | 20 (4×5) |
| BERNA | 30 | 10 | 3 | 2 | 2 | 20 (4×5) |
| ARIN | 31 | 10 | 3 | 3 | 1 | 20 (4×5) |
| SİNEM | 30 | 10 | 3 | 2 | 2 | 20 (4×5) |
| ORHAN | 30 | 10 | 3 | 2 | 2 | 20 (4×5) |
| ETHEM | 30 | 10 | 3 | 2 | 3 | 20 (4×5) |
| EFE | 30 | 10 | 3 | 2 | 2 | 20 (4×5) |
| ORHAN Y | 30 | 10 | 3 | 2 | 2 | 20 (4×5) |
| **Toplam** | **341** | **110** | **36** | **27** | **26** | **213** |
| Hedef (ajan başına) | 300 | 150 | 100 | 50 | 50 | 100 |

Hedefe ulaşma oranları (ajan başına, yaklaşık):

| Tür | Oran |
|---|---|
| Bilgi | %10 |
| Soru-cevap | %7 |
| Senaryo | %3 |
| Hata | %4–6 |
| Karar | %2–8 |
| Sınav | %20 |

Her seviyede yalnızca 4 sınav sorusu var. Bu, sonucun **istatistik olarak zayıf** olduğu anlamına gelir: 4/4 almak uzmanlık kanıtı değildir.

## Ajan programları (konular, seviye 1→5)

| Ajan | Seviye 1 | Seviye 2 | Seviye 3 | Seviye 4 | Seviye 5 |
|---|---|---|---|---|---|
| **Ortak** | Türkçe, uydurmama, talimat anlama, güvenlik sınırları | Mantık, kaynak doğrulama, görev devri | Gizlilik (KVKK), raporlama, hatadan öğrenme | Profesyonel çalışma | Uygulamalı değerlendirme |
| **EMRE** | Önceliklendirme (Eisenhower, SMART) | Delegasyon (RACI) | Karar verme | Risk ve kriz yönetimi | Uygulamalı liderlik |
| **BERFİN** | Görev takibi (Kanban) | Günlük ve haftalık rapor | Toplantı ve tutanak | Performans ve sınav takibi | Uygulamalı koordinasyon |
| **SEVİL** | Planlama ve zaman yönetimi | E-posta taslakları | Hatırlatma ve takvim | Alışveriş ve günlük işler | Uygulamalı asistanlık |
| **BERNA** | Kaynak türleri (CRAAP) | Araştırma süreci | Kanıt değerlendirme | Doğruluk kontrolü | Sentez ve rapor |
| **ARIN** | Kişisel finans | Piyasalar ve kripto riskleri | Teknik analiz kavramları | Portföy ve risk | Algo işlem, backtest, paper trading |
| **SİNEM** | İçerik temelleri | Caption ve metin | İçerik takvimi ve kampanya | Ölçümleme | Etik, telif, kriz |
| **ORHAN** | Python | API ve HTTP | SQLite ve SQL | Test, hata ayıklama, Git | Güvenli kodlama |
| **ETHEM** | Kimlik doğrulama | Oltalama | Sertleştirme ve yedek | Olay müdahalesi (NIST 800-61) | Uygulama güvenliği ve etik |
| **EFE** | Süreç ve kontrol listesi | Sunucu bakımı | İzleme ve kapasite | Değişiklik yönetimi | Süreklilik (RTO, RPO) |
| **ORHAN Y** | Betimsel istatistik | Çıkarım (p-değeri) | Temizlik ve görselleştirme | ML değerlendirme (sızıntı, holdout) | Raporlama ve belirsizlik |

## Sınav ve yeniden eğitim

- **Sınav nasıl çalışır:** Ajan, soruyu normal cevap yolundan (rol istemi ve hafıza) kurulu modelle yanıtlar. Cevapta anahtar kelimeler (eş anlamlılarla) aranır. Soru, en az %60 eşleşmeyle (en az 2 kelime) doğru sayılır.
- **Geçme:** Puan %85 veya üstü olmalı ve bütün sorular cevaplanmış olmalıdır.
- **Başarısız konu:** Bir tekrar eğitim planı açılır (kalınan sorular ve ilgili eğitim kayıtları) ve öğrenme programına "Tekrar: konu" maddesi eklenir.
- **Raporlama:** Ulaşılan seviye, art arda geçilen seviye sayısıdır. Haftalık rapor `data\reports\haftalik-<tarih>.md` dosyasına yazılır.
- **Sınırlılık:** Anahtar kelime puanlaması kaba bir ölçümdür. Doğru ama farklı kelimelerle yazılmış cevap yanlış sayılabilir. Anahtar kelimeleri sıralayan yanlış bir cevap da doğru sayılabilir.

## Gerçek sınav sonucu

**Henüz yok (NOT_RUN).** Sunucudaki gerçek modelle (Qwen3-4B) hiçbir sınav çalıştırılmadı. Hazırlama ortamında çalıştırılan sınavlar test modeli (rastgele ağırlıklar) veya betikli cevaplarla yapıldı. Bunlar yalnızca hattın çalıştığını gösterir; ajan başarısını ölçmez.

## Sonraki dalga önerisi

- **Kaynak doğrulama:** BERNA ve kullanıcı tarafından yapılmalı. Doğrulanan kayıtlar `dogrulandi` durumuna geçirilerek yeni sürüm (V2.1) olarak içe aktarılabilir.
- **Az kalan türler:** Senaryo, hata ve karar kayıtları sınıfta gerçek kullanıcı düzeltmelerinden toplanmalı. "Düzelt" akışı zaten bunları üretir.
- **Sınav soruları:** Seviye başına en az 10–20 soruya çıkarılmalı.
