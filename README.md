# ALODBE Native AI — V1.0.001

ALODBE, Windows Server üzerinde **tamamen yerel** çalışan, Türkçe konuşan kişisel yapay zekâ asistanıdır.
Dil modeli doğrudan **llama.cpp** (`llama-server`) ile GGUF dosyalarından çalıştırılır.
**Ollama, Hermes ve Codex çalışma zamanı bağımlılığı yoktur.** Trading sistemleriyle hiçbir bağlantısı yoktur.

> Bu sürümde **olanlar** ve **henüz olmayanlar** aşağıda ayrı ayrı yazılmıştır. Panel, uygulanmamış
> özellikleri "planned" olarak gösterir; çalışıyormuş gibi göstermez.

## Hedef sistem

| Öğe | Değer |
|---|---|
| İşletim sistemi | Windows Server 2022 Datacenter (x64) |
| İşlemci / GPU | Yalnızca CPU (ör. Xeon E5-2699 v4, AVX2); GPU gerekmez |
| Python | 3.12 x64 — `C:\Python312\python.exe` (yalnızca venv oluşturmak için; site-packages'a dokunulmaz) |
| Kurulum klasörü | `C:\ALODBE-Native-AI` |
| Panel | `http://127.0.0.1:8765` (yalnızca sunucunun kendisinden) |
| RAM bütçesi | ALODBE en fazla **12 GB** (Windows Job Object ile zorlanır) |
| Sistem RAM sınırı | Sistem RAM'i **%85**'i aşarsa yeni görev başlatılmaz |
| Eşzamanlılık | Aynı anda **1 model** ve **1 çıkarım** |

## Kurulum (tek komut)

1. `ALODBE-Native-AI-V1.0.001.zip` dosyasını sunucuya kopyalayın ve bir klasöre çıkarın
   (ör. `C:\Kurulum\ALODBE-Native-AI-V1.0.001`). **`C:\ALODBE-Native-AI` içine çıkarmayın**; orası kurulum hedefidir.
2. **Yönetici** PowerShell açın ve çalıştırın:

```powershell
cd C:\Kurulum\ALODBE-Native-AI-V1.0.001
powershell -NoProfile -ExecutionPolicy Bypass -File .\install.ps1
```

Kurulum sırasıyla: paket bütünlüğü (SHA256SUMS) → Python 3.12 → hedef klasör ve 8765 portu denetimi →
uygulama kopyalama → ayrı venv + paketteki tekerleklerden **çevrimdışı ve hash doğrulamalı** bağımlılık kurulumu →
**llama.cpp resmi Windows CPU sürümünü GitHub'dan indirme ve SHA256 doğrulama** → otomatik testler →
`install.json` + klasör izinleri → `ALODBE-Native-AI` zamanlanmış görevi (LocalService, açılışta başlar) → sağlık denetimi.
Testlerden biri başarısız olursa servis kaydedilmez. Güncellemede hata olursa önceki sürüme geri dönülür.

İnternetsiz kurulum: llama.cpp zip dosyasını başka bir bilgisayarda
[ggml-org/llama.cpp sürümler sayfasından](https://github.com/ggml-org/llama.cpp/releases) (`llama-bXXXX-bin-win-cpu-x64.zip`)
indirip `-LlamaCppZip <yol> -LlamaCppSha256 <özet>` ile verin. `-SkipLlamaCpp` ile model çalışma zamanı olmadan da kurulabilir.

### Model indirme (kullanıcı onayı ve lisans)

Kaynak paketinde **model dosyası yoktur**. Kurulumdan sonra panelde **Modeller** sekmesinden bir model seçin;
indirme penceresi kaynak adresi, boyutu ve **lisansı** gösterir, onay vermeden indirme başlamaz.
Komut satırından: `C:\ALODBE-Native-AI\venv\Scripts\python.exe -m alodbe --root C:\ALODBE-Native-AI download qwen3-4b`
(lisans adı aynen yazılarak onaylanır). Katalog:

| Kimlik | Model | Lisans | Yaklaşık boyut |
|---|---|---|---|
| `qwen3-4b` | Qwen3 4B Q4_K_M (önerilen) | Apache-2.0 | 2.5 GB |
| `qwen2.5-1.5b` | Qwen2.5 1.5B Instruct Q4_K_M | Apache-2.0 | 1.1 GB |
| `phi-4-mini` | Phi-4 mini Instruct Q4_K_M | MIT | 2.5 GB |
| `llama-3.2-3b` | Llama 3.2 3B Instruct Q4_K_M | Llama 3.2 Community License | 2.0 GB |

Katalogdaki depo/dosya adları paket hazırlanırken internetten **doğrulanamadı** (bkz. TEST_REPORT.md).
İndirme hata verirse herhangi bir GGUF dosyasını (1.5B–4B önerilir) elle `C:\ALODBE-Native-AI\models` içine koyabilirsiniz;
ALODBE tek bir model ailesine bağlı değildir. Model yüklendikten sonra **Türkçe kalite ölçümü** düğmesiyle
modelin Türkçe cevap kalitesini ölçün.

## Yönetim

```powershell
C:\ALODBE-Native-AI\start.ps1      # başlat + sağlık denetimi
C:\ALODBE-Native-AI\stop.ps1       # durdur (yalnızca ALODBE süreçleri)
C:\ALODBE-Native-AI\backup.ps1     # elle yedek (data\backups)
C:\ALODBE-Native-AI\diagnose.ps1   # salt okunur tanılama raporu
C:\ALODBE-Native-AI\uninstall.ps1  # kaldır (data/models/config korunur; -RemoveData ile hepsi)
```

Betikleri yönetici PowerShell'de `powershell -NoProfile -ExecutionPolicy Bypass -File <betik>` ile çalıştırın.
Panel yalnızca `127.0.0.1` üzerinde dinler; uzaktan kullanmak için sunucuya RDP ile bağlanıp tarayıcıyı orada açın.

## Klasör yapısı

```
C:\ALODBE-Native-AI\
  app\            uygulama kodu ve testler (salt okunur)
  venv\           ALODBE'ye özel Python ortamı
  runtime\llama\  llama.cpp (llama-server.exe)
  models\         GGUF modeller + .gguf.json (kaynak, lisans, SHA256)
  data\           alodbe.sqlite3 (hafıza), backups, reports, datasets, workspace, logs
  config\alodbe.toml
  install.json    kurulum kaydı (güvenlik kuralları özeti dahil)
```

## Modüller ve durumları

| Modül | V1.0.001 durumu |
|---|---|
| Core | Çalışıyor: yapılandırma doğrulama, başlatma/kapatma, günlükler |
| Intelligence | Çalışıyor: llama.cpp `llama-server`, GGUF, 4096 context (8192 seçilebilir; 64K kullanılmaz), yükleme/boşaltma/zaman aşımı, boşta otomatik boşaltma, düşünme metni gizleme, Türkçe kalite ölçümü |
| Memory | Çalışıyor: SQLite (WAL), FTS5 arama, kaynaklı bilgi, tercihler, dersler, yeniden başlatmada kalıcı |
| Agent | Çalışıyor (temel): hafıza destekli sohbet, 9 güvenli araç, onay akışı, en fazla 5 adımlı plan |
| Academy | Çalışıyor (altyapı): öğrenme hattı (araştırma → … → kullanıma alma), tercih öğrenme, geri bildirimden ders, kaynaklı bilgi, beceri taslağı → izole test → onay → etkinleştirme → geri alma, günlük rapor |
| Model Lab | Kısmen: doğrulanmış veri seti dışa aktarma (zaman sıralı, ayrı holdout). **Model eğitimi yok (planned)** |
| Guardian | Çalışıyor: değiştirilemez kurallar + özet doğrulama, onaylar, Job Object 12 GB, psutil ölçümü, %85 sınırı, tek model/tek çıkarım kilidi |
| Autonomous | Varsayılan **kapalı**. Bakım yedeği her gün çalışır; açılırsa yalnızca günlük rapor üretir |
| Voice | **planned** (uygulanmadı) |
| Office | 8 çalışan rolü ortak tek modeli sırayla kullanır. **3D ofis ve PWA planned** |
| Web | Çalışıyor: FastAPI Türkçe panel ve Health API |

## Sohbet komutları

`/yardım`, `/hatırla <bilgi> | <kaynak>`, `/unut <no>`, `/ara <sorgu>`, `/tercih <anahtar> = <değer>`, `/tercihler`,
`/öğren <konu> | <bilgi> | <kaynak>`, `/rapor`, `/görev <hedef>`, `/durum`. Komutlar model olmadan da çalışır.

## API

Tümü `127.0.0.1:8765` üzerinde. POST/DELETE isteklerinde `X-ALODBE: 1` başlığı zorunludur.
Başlıcaları: `GET /api/health`, `GET /api/status`, `POST /api/chat`, `POST /api/feedback`, `GET|POST /api/memory/facts`,
`GET /api/academy`, `POST /api/academy/knowledge`, `POST /api/academy/skills`, `GET /api/models`, `POST /api/models/load`,
`POST /api/models/download`, `POST /api/models/benchmark`, `GET /api/guardian`, `GET /api/approvals`, `POST /api/backup`.

## Geliştirme

```bash
python -m venv venv && venv/bin/pip install -r requirements.txt
venv/bin/python -m unittest discover -s tests -t .
venv/bin/python -m alodbe --root . serve
```

Gerçek llama-server testi için: `ALODBE_TEST_LLAMA_SERVER=<llama-server yolu> ALODBE_TEST_GGUF=<gguf>`.
