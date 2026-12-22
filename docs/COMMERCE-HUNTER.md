# Commerce AI kullanım kılavuzu

## İlk 10 dakika

1. Kurulumda sorulan **internet izni** sorusuna E yanıtı verin. Sonradan açmak için: `C:\ALODBE-Native-AI\update.ps1 -CommerceNetwork`
2. Paneli açın (`http://127.0.0.1:8765`), **Commerce AI > Kaynaklar** bölümünde kullanmak istediğiniz kaynakları tek tek onaylayın.
   İlk olarak **TCMB döviz kurları** önerilir. Kur olmadan kârlılık hesaplanmaz.
3. **Commerce AI > Ayarlar** bölümünde vergi, komisyon ve gider değerlerini gözden geçirin. Hepsi **varsayımdır**; kendi satıcı
   panelinizdeki komisyonu ve gümrük müşavirinizin verdiği oranları, kaynağını yazarak kaydedin.
4. Ürün araştırmasını başlatın veya tedarikçi/ürün listenizi CSV ya da XLSX olarak içe aktarın.
5. İsterseniz **otonom çalışmayı** açın. Varsayılan kapalıdır.

## Sohbetten komutlar

Komutlar modelden bağımsız çalışır, aracı gerçekten çalıştırır, sonucu kaydeder ve kaynaklı rapor üretir.

- Çin'den ucuza alınabilecek kârlı bir ürün bul
- Trendyol'da rekabeti düşük ürünleri araştır
- Bu ürünün Türkiye'de talebi var mı?
- 50 bin TL sermayeyle ne satabilirim?
- Alibaba'da daha ucuz tedarikçi bul
- Bu ürünün gümrük maliyetini hesapla
- Bu tedarikçinin güvenilirliğini incele
- Bu ürünün en büyük rakiplerini listele
- Bugünün fırsat ürünleri raporunu hazırla
- Marjı %40 üzerindeki ürünleri göster
- Geçen haftaki önerilerle bugünküleri karşılaştır
- Başarısız ürünlerden ders çıkar

"Bu ürün" son konuşulan üründür; `#12` yazarak ürün de seçebilirsiniz. Bir cümle komut olarak algılanmazsa başına
`/ticaret` ekleyin. Uzun araştırma tek seferde bitmez: küçük görevlere bölünür, bitince Raporlar bölümünde görünür.

## Veri türleri

| Etiket | Anlamı |
|---|---|
| gerçek | Kaynaktan okunan veya sizin girdiğiniz ölçüm |
| tahmin | Formülle hesaplanan değer (ör. yorum artışından satış tahmini) |
| varsayım | Doğrulanmamış başlangıç parametresi |
| eksik | Bulunamadı; uydurulmaz ve güvenilirlik puanını düşürür |

Tahmini satış **hiçbir zaman** gerçek satış alanına yazılmaz. Gerçek satış yalnızca Öğrenme bölümünden sizin girdiğiniz kayıttır.

## Puan ve onay

Satış potansiyeli 25, kârlılık 20, rekabet 15, büyüme 10, tedarikçi 10, lojistik 10, içerik 10 puandır. Güvenilirlik ayrı puandır.
Sahte marka, yasaklı veya güvenlik riski taşıyan ürünler ile GTİP/vergi, ağırlık, fiyat gibi kritik verisi doğrulanmamış
ürünler **puanı ne olursa olsun** otomatik onaya geçmez.

## İçe aktarma dosyası

Zorunlu sütunlar: `taraf` (cin / tr), `başlık`, `fiyat`. İsteğe bağlı: `para birimi`, `satıcı`, `moq`, `ağırlık_g`, `boyut`,
`yorum`, `puan`, `anahtar kelime`, `link`. En fazla 5 MB. Aynı anahtar kelimeli Çin ve Türkiye satırları eşleştirilir.

## Otonom çalışma

Saatte bir kur ve izlenen ürünler, günde bir keşif ve TOP 100 (varsayılan 07.00), haftada bir kategori analizi. RAM %85'i veya CPU
sınırını aşarsa yeni görev başlamaz. Yeniden başlatmada yarım kalan görev kuyruğa döner. Engellenen kaynak tekrar tekrar zorlanmaz.

## Bilinen sınırlar

- Büyük pazaryerleri otomatik istekleri sık sık engeller. Engel **aşılmaz**, Kaynaklar bölümünde gösterilir. En güvenilir yol
  resmî API, satıcı panelinden indirilen dosya veya tedarikçi teklif dosyasıdır.
- AliExpress için resmî Affiliate API desteği vardır; anahtarı sizin almanız gerekir ve gerçek anahtarla denenmemiştir.
- TikTok Creative Center ve Pinterest Trends yalnızca dosya/elle giriş ile kullanılır; genel sosyal medya taraması yoktur.
- Çince sorgu için hazır sözlük kullanılır. Sözlükte olmayan kelimede İngilizce karşılığı siz yazarsınız; çeviri uydurulmaz.
- Görsel benzerliği algısal özettir (aynı fotoğrafı bulur); farklı açıdan çekilmiş aynı ürünü tanımaz.
- GTİP önerisi yalnızca ön tarama adayıdır, bağlayıcı değildir. Hukuki ve gümrük kararı için müşavir onayı gerekir.
- Rakip satış adedi ve arama hacmi pazaryerlerince yayımlanmaz; yalnızca tahmin veya eksik olarak gösterilir.
