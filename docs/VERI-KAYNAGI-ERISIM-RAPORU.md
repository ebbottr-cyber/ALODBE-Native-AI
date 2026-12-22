# Veri kaynağı erişim raporu

Tarih: 2026-12-22. **Hiçbir canlı kaynağa erişim doğrulanmadı.** Paketin hazırlandığı ortamın ağ kuralları pazaryerlerine izin
vermiyor: trendyol.com, alibaba.com, tcmb.gov.tr, trends.google.com ve api-sg.aliexpress.com denendi, ortamın vekil sunucusu reddetti;
siteler hiç yanıt vermedi. Diğerleri denenmedi. İstemci davranışı yerel bir HTTP sunucusuyla sınandı.

Gerçek durum VPS'te oluşur: kaynakları panelden onaylayıp bir araştırma başlatın, sonra **Commerce AI > Kaynaklar** bölümüne bakın veya:

```powershell
cd C:\ALODBE-Native-AI\app
..\venv\Scripts\python.exe -m alodbe --root C:\ALODBE-Native-AI commerce sources
```

| Kaynak | Yöntem | Canlı durum |
|---|---|---|
| TCMB döviz kurları | Açık XML | NOT_RUN (ortam ağı engelli) |
| Google Trends (günlük yükselenler) | Açık RSS | NOT_RUN (ortam ağı engelli) |
| AliExpress Affiliate API | Resmî API, anahtar gerekir | NOT_RUN (anahtar yok, ortam ağı engelli) |
| Alibaba, Trendyol | Herkese açık arama sayfası | NOT_RUN (ortam ağı engelli) |
| 1688, AliExpress, Made-in-China, Global Sources, DHgate | Herkese açık arama sayfası | NOT_RUN (denenmedi) |
| Hepsiburada, N11, Amazon Türkiye, Pazarama, ÇiçekSepeti, Akakçe, Cimri | Herkese açık arama sayfası | NOT_RUN (denenmedi) |
| TikTok Creative Center, Pinterest Trends | Otomatik erişim yok; dosya/elle giriş | Dosya girişi çalışıyor |
| Üretici, toptancı ve teklif listeleri | CSV/XLSX veya elle giriş | Çalışıyor |

Beklenti: sayfa yöntemindeki kaynakların bir kısmı robots.txt, robot doğrulaması veya giriş zorunluluğu nedeniyle kapalı olabilir.
Bu durumda ALODBE engeli aşmaz; kaynağı "engellendi", "robots engeli" veya "giriş gerekli" olarak gösterir ve dinlendirir.
