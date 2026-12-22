# Sesli asistan (V2.2.0)

"ALODBE" deyin, komutunuzu söyleyin; cevap Türkçe sesle okunur. Tanıma ve konuşma **bu sunucuda** yapılır. Ses buluta gitmez, diske veya günlüğe yazılmaz.

## Kurulum

Yönetici PowerShell'de, bir kez:

```powershell
cd C:\ALODBE-Native-AI
powershell -NoProfile -ExecutionPolicy Bypass -File .\UPDATE.ps1 -WithVoice
```

Yaklaşık 1 GB indirir ve bütün dosyaları SHA256 ile doğrular. Sonunda ALODBE kendi sesiyle dokuz cümle söyleyip aynı motorla dinler; sonuç günlüğe yazılır.
Yeniden denemek için:

```powershell
cd C:\ALODBE-Native-AI\app
..\venv\Scripts\python.exe -m alodbe --root C:\ALODBE-Native-AI voice test
```

## Kullanım

| Yapılan | Sonuç |
|---|---|
| Üst çubukta 🎙 düğmesi veya **Sürekli dinle** | Mikrofon açılır, "ALODBE" bekler |
| "ALODBE, markete 450 lira harcadım" | Komut çalışır, sonucu okunur |
| Yalnız "ALODBE" | Kısa bir ses duyulur; 8 saniye içinde komutunuzu söyleyin |
| **Konuş** düğmesi | Ad söylemeden tek komut |
| Cevaptan sonraki 8 saniye | Devam sorusu için ad gerekmez (kapatılabilir) |
| "ALODBE, dur" | Konuşmayı keser |
| "ALODBE, tekrar et" | Son cevabı yeniden okur |

Mikrofon, tarayıcının açık olduğu cihazdadır. Tarayıcılar mikrofona yalnızca `http://127.0.0.1` veya `https` adresinde izin verir. Telefonda Tailscale adresini
kullanın (`remote-access.ps1`). Uzak masaüstünde (RDP) mikrofonu sunucuya yönlendirmeniz gerekir.

## Nasıl hızlı cevap veriyor

1. Konuşmanın bittiği yarım saniyelik sessizlikten anlaşılır.
2. Hızlı model adı ve sabit komutları ("saat kaç", "bugün neyim var") çözer.
3. Tutar, tarih, liste ve serbest cümlelerde Whisper aynı sesi ikinci kez çözer. Yanlış kayıt riskini azaltmak için bu adım atlanmaz.
4. Saat, hatırlatıcı, harcama ve ürün listesi gibi komutlar dil modelini beklemez.
5. Dil modeline giden sorularda cevap bitmeden, tamamlanan her cümle okunur. İlk cümle 1,2 saniyede gelmezse "Bakıyorum" denir.

Geliştirme makinesinde (4 iş parçacığı) tanıma sabit komutlarda yaklaşık 0,3 saniye, diğerlerinde 1–2,7 saniye sürdü. VPS'inizdeki süre farklı olabilir.
Dil modelinin ilk cümlesi, 8B model ve işlemciyle birkaç saniyeyi bulabilir.

## Sınırlar

- "ALODBE" bilinen bir sözcük olmadığı için bazen duyulmaz; tekrar edin veya **Konuş** düğmesini kullanın. Gürültü ve uzak mikrofon başarıyı düşürür.
- Kayıt oluşturan komutlarda ALODBE anladığı tutarı ve tarihi sesli tekrarlar. Yanlışsa "son harcamayı sil" deyin veya panelden düzeltin.
- Kişi tanıma yoktur: mikrofonun yanındaki herkes komut verebilir. Satın alma, ödeme ve tedarikçiye mesaj sesle de kapalıdır.
- Modeller yaklaşık 1,4 GB RAM kullanır; 10 GB bütçeye dâhildir. 15 dakika kullanılmazsa bellekten çıkar. Sistem RAM'i %85'i geçerse sesli komut bekletilir.
- "Dur" konuşmayı hemen keser; o sırada çalışan dil modeli cevabını arka planda tamamlar.

## Yedek yol: tarayıcının kendi tanıması

Kurulum yapmak istemezseniz Chrome veya Edge tanıması açılabilir. **Bu yol sesi Google'a veya Microsoft'a gönderebilir.** Varsayılan kapalıdır; hem yönetici
komutu hem panelde onay gerekir. Komuttan sonra ALODBE'yi yeniden başlatın.

```powershell
cd C:\ALODBE-Native-AI\app
..\venv\Scripts\python.exe -m alodbe --root C:\ALODBE-Native-AI voice browser-on
```

Kapatmak için `voice browser-off`.
