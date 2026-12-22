<#
.SYNOPSIS
    ALODBE Personal AI V2 - Commerce Hunter: V1.0.001 - V2.1.0 kurulumunu V2.2.0'a yükseltir; veriler korunur.

.DESCRIPTION
    Kullanım (yönetici PowerShell, paketin açıldığı klasörde):
        powershell -NoProfile -ExecutionPolicy Bypass -File .\update.ps1

    Sıra:
      1. Paket bütünlüğü (SHA256SUMS.txt), mevcut kurulum ve sürüm denetimi
      2. Otomatik yedek (zip) + servis durdurulduktan sonra veritabanı, yapılandırma ve install.json kopyası
      3. Veritabanı sayımı ve bütünlük denetimi (önce)
      4. Yeni uygulama + yeni sanal ortam (eski app/venv .prev olarak saklanır)
      5. Yapılandırma yükseltme (RAM bütçesi en fazla 10 GB; yalnızca sıkılaştırır)
      6. Veritabanı göçü (şema 1 -> 2 -> 3 -> 4, yalnızca ekleme) + SQLite bütünlük denetimi + veri kaybı denetimi
      7. Regresyon ve yeni sürüm testleri (kalıcı hafıza, hatadan öğrenme, görev paylaşımı, göç, RAM sınırı, Akademi V2)
      8. Servis başlatma, sürüm/sağlık/Job Object (10 GB) /3D ofis / Akademi V2 uç noktası denetimi
      Herhangi bir adım başarısız olursa: eski app, venv, veritabanı, yapılandırma ve install.json geri
      yüklenir ve eski sürüm yeniden başlatılır.

    Dokunulmayanlar: models (kurulu GGUF modeller), runtime (llama.cpp), diğer zamanlanmış görevler, 3000 portu,
    ALODBEBTC/BEALOD/ETRE ve diğer tüm servisler. Hafıza, sohbet, ayar ve veritabanı silinmez.
.PARAMETER InstallDir
    Kurulum klasörü (varsayılan: install.json bulunan C:\ALODBE-Native-AI).
.PARAMETER CommerceNetwork
    Commerce AI araştırması için internet iznini sormadan açar (kaynak izinleri yine panelden verilir).
.PARAMETER NoCommerceNetwork
    İnternet iznini kapatır / sormaz.
.PARAMETER WithBrowser
    İsteğe bağlı Playwright + Chromium kurar (internet gerekir, yaklaşık 400 MB).
.PARAMETER WithML
    İsteğe bağlı deneysel LightGBM + River kurar (internet gerekir).
.PARAMETER WithVoice
    İsteğe bağlı yerel sesli komut ve Türkçe ses kurar (internet gerekir, yaklaşık 1 GB). Ses buluta gitmez.
.NOTES
    Kurulum klasörünün içinden yalnızca ayar değiştirmek için de çalıştırılabilir, ör.:
        C:\ALODBE-Native-AI\update.ps1 -CommerceNetwork
#>
[CmdletBinding()]
param([string]$InstallDir = '', [switch]$CommerceNetwork, [switch]$NoCommerceNetwork, [switch]$WithBrowser, [switch]$WithML, [switch]$WithVoice)

$ErrorActionPreference = 'Stop'
Set-StrictMode -Version 2.0
$Package = if ($PSScriptRoot) { $PSScriptRoot } else { Split-Path -Parent $MyInvocation.MyCommand.Path }
. (Join-Path $Package 'scripts\common.ps1')

$Version = '2.2.0'
$Port = 8765
$Stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
$Supported = @('1.0.001', '1.1.0', '1.1.1', '1.2.0', '1.2.1', '1.2.2', '2.0.0', '2.1.0', '2.2.0')

Write-Host ''
Write-Host "ALODBE-Native-AI $Version güncellemesi" -ForegroundColor White

# -- 1. Denetimler ------------------------------------------------------------------------------
Write-Step 'Yönetici yetkisi'
Assert-Admin
Write-Ok 'Yönetici'

# Yalnızca ayar değişikliği: kurulum klasöründen çalıştırıldıysa dosya güncellemesi yapılmaz.
$self = Get-InstallInfo $Package
if ($self) {
    if (-not ($CommerceNetwork -or $NoCommerceNetwork -or $WithBrowser -or $WithML -or $WithVoice)) {
        Fail 'Güncelleme için update.ps1 yeni paketin açıldığı klasörden çalıştırılmalıdır. Kurulum klasöründe yalnızca -CommerceNetwork, -NoCommerceNetwork, -WithBrowser, -WithML, -WithVoice kullanılabilir.'
    }
    $Root = $Package.TrimEnd('\')
    [void](Get-OurTask $Root)
    $log = Join-Path $Root "data\logs\settings-$Stamp.log"
    Write-Step 'Ayar değişikliği: servis durduruluyor'
    Stop-OurTask $Root
    try {
        Install-CommerceOptional $Root ([bool]$WithBrowser) ([bool]$WithML) $log ([bool]$WithVoice)
        if ($CommerceNetwork) { Set-CommerceSwitch $Root 'network-on' $log } elseif ($NoCommerceNetwork) { Set-CommerceSwitch $Root 'network-off' $log }
    } finally {
        Start-ScheduledTask -TaskName $script:TaskName
    }
    if (-not (Wait-Health $Port 90)) { Fail "Servis 90 saniyede yanıt vermedi. Günlük: $Root\data\logs\alodbe.log" }
    Write-Ok "Tamam. Commerce internet izni: $(if ((Get-CommerceNetwork $Root) -eq 'on') { 'AÇIK' } else { 'KAPALI' })"
    exit 0
}

Write-Step 'Paket bütünlüğü (SHA256SUMS.txt)'
$sums = Join-Path $Package 'SHA256SUMS.txt'
if (-not (Test-Path -LiteralPath $sums)) { Fail 'SHA256SUMS.txt bulunamadı; paket eksik.' }
$checked = 0
foreach ($line in Get-Content -LiteralPath $sums -Encoding UTF8) {
    if (-not $line.Trim()) { continue }
    $hash, $rel = $line -split '  ', 2
    $file = Join-Path $Package ($rel -replace '/', '\')
    if (-not (Test-Path -LiteralPath $file)) { Fail "Pakette eksik dosya: $rel" }
    if ((Get-FileHash -LiteralPath $file -Algorithm SHA256).Hash.ToLowerInvariant() -ne $hash) { Fail "Dosya bozuk veya değiştirilmiş: $rel" }
    $checked++
}
Get-ChildItem -LiteralPath $Package -Recurse -File | Unblock-File -ErrorAction SilentlyContinue
Write-Ok "$checked dosya doğrulandı"

Write-Step 'Mevcut kurulum'
$Root = Resolve-InstallRoot $InstallDir ''
if ($Root.TrimEnd('\') -eq $Package.TrimEnd('\')) { Fail 'update.ps1 kurulum klasörünün içinden değil, açılan paket klasöründen çalıştırılmalıdır.' }
$info = Get-InstallInfo $Root
if ($Supported -notcontains [string]$info.Version) { Fail "Bu güncelleme yalnızca $($Supported -join ', ') sürümlerinden yapılır; bulunan: $($info.Version)" }
$Python = [string]$info.Python
if (-not (Test-Path -LiteralPath $Python)) { Fail "Kurulumda kayıtlı Python bulunamadı: $Python" }
$pyCheck = & $Python -c "import sys,struct;print('%d.%d.%d' % sys.version_info[:3], struct.calcsize('P')*8)"
if ($LASTEXITCODE -ne 0 -or -not ($pyCheck -match '^3\.12\.\d+ 64$')) { Fail "Python 3.12 64 bit gerekli; bulunan: $pyCheck" }
[void](Get-OurTask $Root)  # görev başka programa aitse durur
$app = Join-Path $Root 'app'
$venv = Join-Path $Root 'venv'
$oldPy = Join-Path $venv 'Scripts\python.exe'
$dataDir = Join-Path $Root 'data'
$db = Join-Path $dataDir 'alodbe.sqlite3'
$configFile = Join-Path $Root 'config\alodbe.toml'
$logDir = Join-Path $dataDir 'logs'
New-Item -ItemType Directory -Force -Path $logDir | Out-Null
$log = Join-Path $logDir "update-$Stamp.log"
Write-Ok "Kurulum: $Root · sürüm $($info.Version) · Python $pyCheck"

# İzin sorusu baştan sorulur; sonraki adımlar gözetimsiz ilerler.
$net = if ($CommerceNetwork) { 'on' } elseif ($NoCommerceNetwork) { 'off' } else { Confirm-CommerceNetwork (Get-CommerceNetwork $Root) }

# -- 2. Yedek -------------------------------------------------------------------------------------
Write-Step 'Otomatik yedek (zip)'
if (Test-Path -LiteralPath $oldPy) {
    Invoke-Native $oldPy @('-m', 'alodbe', '--root', $Root, 'backup', '--reason', 'preupdate') -WorkingDirectory $app -LogFile $log
    Write-Ok 'Zip yedeği data\backups altında'
} else {
    Write-Warn2 'Eski sanal ortam bulunamadı; zip yedeği atlandı, dosya kopyası alınacak'
}

Write-Step 'Servis durduruluyor'
Stop-OurTask $Root
$listener = Get-ConflictingListener $Port
if ($listener) {
    if (Get-ScheduledTask -TaskName $script:TaskName -ErrorAction SilentlyContinue) { Start-ScheduledTask -TaskName $script:TaskName }
    Fail "Port $Port hâlâ başka bir süreç tarafından kullanılıyor ($(Format-Listener $listener)); güncelleme yapılmadı."
}
Write-Ok 'Servis durdu'

$snap = Join-Path $dataDir "backups\preupdate-$Stamp"
New-Item -ItemType Directory -Force -Path $snap | Out-Null
foreach ($f in @($db, "$db-wal", "$db-shm")) { if (Test-Path -LiteralPath $f) { Copy-Item -LiteralPath $f -Destination $snap } }
Copy-Item -LiteralPath $configFile -Destination $snap
Copy-Item -LiteralPath (Join-Path $Root 'install.json') -Destination $snap
$scriptSnap = Join-Path $snap 'scripts-root'
New-Item -ItemType Directory -Force -Path (Join-Path $scriptSnap 'scripts') | Out-Null
foreach ($script in @($script:RootScripts) + 'scripts\common.ps1') {
    $f = Join-Path $Root $script
    if (Test-Path -LiteralPath $f) { Copy-Item -LiteralPath $f -Destination (Join-Path $scriptSnap $script) }
}
Write-Ok "Veritabanı, yapılandırma ve install.json kopyalandı: $snap"

# -- 3. Önce: bütünlük ve sayım ---------------------------------------------------------------------
Write-Step 'Veritabanı denetimi (önce)'
$dbCheck = Join-Path $Package 'tools\db_check.py'
$before = Join-Path $snap 'db-before.json'
$hasDb = Test-Path -LiteralPath $db
if ($hasDb) {
    $out = & $Python -I $dbCheck $db
    if ($LASTEXITCODE -ne 0) { Fail "Güncelleme öncesi veritabanı bütünlük denetimi başarısız: $out. Hiçbir şey değiştirilmedi." }
    Write-Utf8NoBom $before ($out -join "`n")
    $b = $out | ConvertFrom-Json
    Write-Ok ("Bütünlük ok · şema $($b.schema) · konuşma $($b.counts.conversations) · mesaj $($b.counts.messages) · etkin bilgi $($b.active_facts)")
} else {
    Write-Warn2 'Veritabanı yok (ilk çalıştırmada oluşur); sayım denetimi atlandı'
}

$prevApp = "$app.prev-$Stamp"
$prevVenv = "$venv.prev-$Stamp"
$swapped = $false
$dbTouched = $false
try {
    # -- 4. Yeni uygulama ve sanal ortam ------------------------------------------------------------
    Write-Step 'Yeni uygulama dosyaları'
    Rename-Item -LiteralPath $app -NewName (Split-Path $prevApp -Leaf)
    if (Test-Path -LiteralPath $venv) { Rename-Item -LiteralPath $venv -NewName (Split-Path $prevVenv -Leaf) }
    $swapped = $true
    New-Item -ItemType Directory -Path $app | Out-Null
    foreach ($item in $script:AppItems) {
        $src = Join-Path $Package $item
        if (Test-Path -LiteralPath $src) { Copy-Item -LiteralPath $src -Destination $app -Recurse -Force }
    }
    Get-ChildItem -LiteralPath $app -Recurse -Directory -Filter '__pycache__' | Remove-Item -Recurse -Force
    foreach ($script in $script:RootScripts) {
        Copy-Item -LiteralPath (Join-Path $Package $script) -Destination $Root -Force
    }
    Copy-Item -LiteralPath (Join-Path $Package 'scripts\common.ps1') -Destination (Join-Path $Root 'scripts') -Force
    Write-Ok 'Kopyalandı (models, runtime, data ve config korunuyor)'

    Write-Step 'Sanal ortam ve bağımlılıklar (çevrimdışı, hash doğrulamalı)'
    Invoke-Native $Python @('-m', 'venv', $venv) -LogFile $log
    $py = Join-Path $venv 'Scripts\python.exe'
    Invoke-Native $py @('-m', 'pip', 'install', '--no-index', '--find-links', (Join-Path $Package 'wheelhouse'),
                        '--require-hashes', '--only-binary', ':all:', '--disable-pip-version-check',
                        '-r', (Join-Path $Package 'requirements.lock')) -LogFile $log
    Invoke-Native $py @('-m', 'compileall', '-q', (Join-Path $app 'alodbe')) -LogFile $log
    Write-Ok 'Bağımlılıklar kuruldu'

    # -- 5. Yapılandırma ---------------------------------------------------------------------------
    Write-Step 'Yapılandırma yükseltme'
    Push-Location $app
    try { $cfgOut = & $py -m alodbe --root $Root upgrade-config 2>&1 | ForEach-Object { "$_" } } finally { Pop-Location }
    if ($LASTEXITCODE -ne 0) { Fail "Yapılandırma yükseltilemedi: $cfgOut" }
    $cfg = ($cfgOut | Select-Object -Last 1) | ConvertFrom-Json
    if ($cfg.changes.Count) { Write-Ok ('Değişiklik: ' + ($cfg.changes -join '; ')) } else { Write-Ok 'Değişiklik gerekmedi' }

    # -- 6. Veritabanı göçü ve veri kaybı denetimi --------------------------------------------------
    Write-Step 'Veritabanı göçü'
    $dbTouched = $true
    Push-Location $app
    try { $migOut = & $py -m alodbe --root $Root migrate 2>&1 | ForEach-Object { "$_" } } finally { Pop-Location }
    $migCode = $LASTEXITCODE
    $mig = ($migOut | Select-Object -Last 1) | ConvertFrom-Json
    if ($migCode -ne 0 -or $mig.integrity -ne 'ok' -or $mig.schema -ne 5) { Fail "Göç başarısız: $($migOut -join ' ')" }
    Write-Ok "Şema $($mig.schema) (önceki: $(if ($mig.migrated_from) { $mig.migrated_from } else { 'zaten güncel' })) · SQLite bütünlük: ok"
    if ($hasDb) {
        $afterOut = & $Python -I $dbCheck $db --compare $before
        $after = $afterOut | ConvertFrom-Json
        if ($LASTEXITCODE -ne 0) { Fail ('Veri kaybı denetimi başarısız: ' + ($after.problems -join '; ')) }
        Write-Ok ("Veri kaybı yok · konuşma $($after.counts.conversations) · mesaj $($after.counts.messages) · etkin bilgi $($after.active_facts) · görev $($after.counts.jobs)")
    }

    # -- 7. Testler ----------------------------------------------------------------------------------
    Write-Step 'Regresyon, V1.1, Akademi V2 ve Commerce Hunter testleri (kalıcı hafıza, hatadan öğrenme, görev paylaşımı, göç, RAM sınırı, onay merkezi, sınav)'
    $testLog = Join-Path $logDir "update-tests-$Stamp.log"
    Invoke-Native $py @('-m', 'unittest', 'discover', '-s', 'tests', '-t', '.', '-v') -LogFile $testLog -WorkingDirectory $app
    $summary = Get-Content -LiteralPath $testLog -Tail 6 | Where-Object { $_ -match '^(Ran|OK|FAILED)' }
    Write-Ok ("Testler geçti: " + ($summary -join ' · ') + " (ayrıntı: $testLog)")

    # -- 8. Kayıt ve başlatma -------------------------------------------------------------------------
    Write-Step 'Kurulum kaydı'
    Push-Location $app
    try { $rulesDigest = (& $py -m alodbe rules-digest).Trim() } finally { Pop-Location }
    if (-not ($rulesDigest -match '^[0-9a-f]{64}$')) { Fail 'Güvenlik kuralları özeti hesaplanamadı.' }
    $new = [ordered]@{}
    foreach ($p in $info.PSObject.Properties) { $new[$p.Name] = $p.Value }
    $new.Version = $Version
    $new.PreviousVersion = [string]$info.Version
    $new.UpdatedAt = (Get-Date).ToString('s')
    $new.RulesSha256 = $rulesDigest
    Write-Utf8NoBom (Join-Path $Root 'install.json') ($new | ConvertTo-Json -Depth 4)

    # -- 7b. Commerce Hunter ---------------------------------------------------------------------------
    Write-Step 'Commerce Hunter denetimi'  # install.json yazıldıktan sonra: güvenlik kuralları özeti doğrulanır
    Invoke-Native $py @('-m', 'alodbe', '--root', $Root, 'commerce', 'check') -LogFile $log -WorkingDirectory $app
    Invoke-Native $py @('-m', 'alodbe', '--root', $Root, 'assistant', 'check') -LogFile $log -WorkingDirectory $app
    $hadBrowser = Test-Path -LiteralPath (Join-Path $prevVenv 'Lib\site-packages\playwright')
    $hadML = Test-Path -LiteralPath (Join-Path $prevVenv 'Lib\site-packages\lightgbm')
    $hadVoice = Test-Path -LiteralPath (Join-Path $Root 'models\voice\piper-tr-fahrettin\.ok')
    Install-CommerceOptional $Root ([bool]$WithBrowser -or $hadBrowser) ([bool]$WithML -or $hadML) $log ([bool]$WithVoice -or $hadVoice)
    if ($net -ne 'keep') { Set-CommerceSwitch $Root "network-$net" $log }
    Write-Ok "Commerce internet izni: $(if ((Get-CommerceNetwork $Root) -eq 'on') { 'AÇIK' } else { 'KAPALI' })"

    # Yeni dosyalar kök klasörün izinlerini devralır (LocalService yalnızca okur).
    Invoke-Native 'icacls.exe' @($app, '/reset', '/T', '/C', '/Q') -LogFile $log
    Invoke-Native 'icacls.exe' @($venv, '/reset', '/T', '/C', '/Q') -LogFile $log
    Write-Ok "install.json güncellendi (sürüm $Version)"

    Write-Step 'Servis başlatılıyor'
    Start-ScheduledTask -TaskName $script:TaskName
    $health = Wait-Health $Port 120
    if (-not $health) { Fail "Yeni sürüm 120 saniyede yanıt vermedi. Günlük: $logDir\alodbe.log" }
    if ($health.version -ne $Version) { Fail "Çalışan sürüm $($health.version); beklenen $Version" }
    if ($health.memory_db -ne 'ok') { Fail "Hafıza veritabanı durumu: $($health.memory_db)" }
    $guardian = Invoke-RestMethod -UseBasicParsing -TimeoutSec 10 -Uri "http://127.0.0.1:$Port/api/guardian"
    $limit = [double]$guardian.resources.job_object.limit_bytes
    if (-not $guardian.resources.job_object.active) { Fail 'Job Object bellek sınırı etkin değil.' }
    if ($limit -gt 10GB) { Fail ("Job Object sınırı 10 GB'ı aşıyor: {0:N1} GB" -f ($limit / 1GB)) }
    $state = Invoke-RestMethod -UseBasicParsing -TimeoutSec 10 -Uri "http://127.0.0.1:$Port/api/office/state"
    if (@($state.characters).Count -ne 10) { Fail '3D ofis durum uç noktası 10 karakter döndürmedi.' }
    $page = Invoke-WebRequest -UseBasicParsing -TimeoutSec 10 -Uri "http://127.0.0.1:$Port/static/office3d.js"
    if ($page.StatusCode -ne 200) { Fail '3D ofis betiği sunulamadı.' }
    $academy = Invoke-RestMethod -UseBasicParsing -TimeoutSec 10 -Uri "http://127.0.0.1:$Port/api/academy/v2/status"
    if ([double]$academy.threshold -ne 0.85) { Fail 'Akademi V2 durum uç noktası beklenen yanıtı vermedi.' }
    $commerce = Invoke-RestMethod -UseBasicParsing -TimeoutSec 10 -Uri "http://127.0.0.1:$Port/api/commerce/status"
    if ([int]$commerce.sources -lt 1 -or -not $commerce.queue.worker_alive) { Fail 'Commerce AI durum uç noktası beklenen yanıtı vermedi.' }
    Write-Ok ("Çalışıyor: sürüm $($health.version) · hafıza ok · Job Object {0:N0} GB · 10 karakter · model $($health.model.state)" -f ($limit / 1GB))
} catch {
    $err = $_.Exception.Message
    Write-Host ''
    Write-Host "GÜNCELLEME BAŞARISIZ: $err" -ForegroundColor Red
    Write-Host 'Önceki sürüme otomatik geri dönülüyor...' -ForegroundColor Yellow
    try {
        Stop-OurTask $Root
        if ($swapped) {
            if (Test-Path -LiteralPath $app) { Remove-Item -LiteralPath $app -Recurse -Force }
            Rename-Item -LiteralPath $prevApp -NewName 'app'
            if (Test-Path -LiteralPath $prevVenv) {
                if (Test-Path -LiteralPath $venv) { Remove-Item -LiteralPath $venv -Recurse -Force }
                Rename-Item -LiteralPath $prevVenv -NewName 'venv'
            }
        }
        if ($dbTouched -and $hasDb) {
            foreach ($suffix in @('', '-wal', '-shm')) {
                $f = "$db$suffix"
                if (Test-Path -LiteralPath $f) { Remove-Item -LiteralPath $f -Force }
                $saved = Join-Path $snap ((Split-Path $db -Leaf) + $suffix)
                if (Test-Path -LiteralPath $saved) { Copy-Item -LiteralPath $saved -Destination $f }
            }
        }
        Copy-Item -LiteralPath (Join-Path $snap 'alodbe.toml') -Destination $configFile -Force
        Copy-Item -LiteralPath (Join-Path $snap 'install.json') -Destination (Join-Path $Root 'install.json') -Force
        foreach ($script in @('start.ps1', 'stop.ps1', 'uninstall.ps1', 'backup.ps1', 'diagnose.ps1', 'scripts\common.ps1')) {
            $saved = Join-Path $scriptSnap $script
            if (Test-Path -LiteralPath $saved) { Copy-Item -LiteralPath $saved -Destination (Join-Path $Root $script) -Force }
        }
        # Önceki sürümde olmayan yeni betikler kaldırılır; olanlar eski hâline döner.
        foreach ($script in @('update.ps1', 'remote-access.ps1', 'healthcheck.ps1', 'train.ps1', 'rollback.ps1')) {
            $saved = Join-Path $scriptSnap $script
            $current = Join-Path $Root $script
            if (Test-Path -LiteralPath $saved) {
                if ($script -ne 'update.ps1') { Copy-Item -LiteralPath $saved -Destination $current -Force }
            } elseif (Test-Path -LiteralPath $current) { Remove-Item -LiteralPath $current -Force }
        }
        Start-ScheduledTask -TaskName $script:TaskName
        $health = Wait-Health $Port 90
        if ($health) {
            Write-Host "Geri alındı: sürüm $($health.version) çalışıyor; veritabanı ve ayarlar güncelleme öncesi hâlinde." -ForegroundColor Yellow
        } else {
            Write-Host "Geri alındı ancak servis yanıt vermedi. Kopyalar: $snap · Günlük: $logDir" -ForegroundColor Red
        }
    } catch {
        Write-Host "Geri alma tamamlanamadı: $($_.Exception.Message). Kopyalar: $snap" -ForegroundColor Red
    }
    Write-Host "Güncelleme günlüğü: $log"
    exit 1
}

# Başarılı güncellemede yalnızca bu kurulumun eski kopyaları temizlenir (son app.prev ve venv.prev rollback.ps1 için saklanır).
Get-ChildItem -LiteralPath $Root -Directory -Filter 'app.prev-*' | Sort-Object Name -Descending | Select-Object -Skip 1 | Remove-Item -Recurse -Force
Get-ChildItem -LiteralPath $Root -Directory -Filter 'venv.prev-*' | Sort-Object Name -Descending | Select-Object -Skip 1 | Remove-Item -Recurse -Force
Get-ChildItem -LiteralPath $Root -Directory | Where-Object { $_.Name -match '^(app|venv)\.rolledback-\d{8}-\d{6}$' } | Remove-Item -Recurse -Force

Write-Host ''
Write-Host 'GÜNCELLEME TAMAMLANDI' -ForegroundColor Green
Write-Host "  Panel (3D ofis): http://127.0.0.1:$Port  (yalnızca bu sunucudan; uzaktan erişim için RDP)"
Write-Host '  Commerce AI: önce panelde Commerce AI > Kaynaklar bölümünden kullanmak istediklerinizi onaylayın.'
Write-Host "  Geri dönüş: $Root\rollback.ps1 (hafıza silinmez)"
Write-Host "  Güncelleme öncesi kopya: $snap"
Write-Host "  Günlük: $log"
Write-Host ''
exit 0
