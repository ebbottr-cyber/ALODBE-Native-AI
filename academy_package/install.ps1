<#
.SYNOPSIS
    ALODBE ACADEMY V2 kurulumu: uygulamayı gerekirse V1.2.2'ye yükseltir ve eğitim paketlerini
    "onay bekliyor" olarak içe aktarır. Hiçbir eğitim kaydı otomatik onaylanmaz.

.DESCRIPTION
    Kullanım (yönetici PowerShell, ALODBE-ACADEMY-V2 klasöründe):
        powershell -NoProfile -ExecutionPolicy Bypass -File .\install.ps1

    Sıra:
      1. Yönetici yetkisi ve paket bütünlüğü (checksums.sha256)
      2. Mevcut ALODBE kurulumunu bulma ve uyumluluk (1.0.001 / 1.1.0 / 1.1.1 / 1.2.0 / 1.2.1 / 1.2.2)
      3. Yedek: veritabanı + yapılandırma + install.json -> data\backups\academy-v2-<zaman>
      4. Sürüm 1.2.2 değilse paket içindeki update.ps1 (kendi yedeği, testleri ve otomatik geri dönüşü vardır)
      5. Servis kısa süre durdurulur, eğitim paketleri ve sınav soruları içe aktarılır (yalnızca ekleme),
         SQLite bütünlük denetimi; hata olursa veritabanı yedekten geri yüklenir
      6. Servis başlatılır ve verify.ps1 ile doğrulanır

    Yeniden çalıştırmak güvenlidir: sürüm zaten 1.2.2 ise güncelleme atlanır, aynı paketler ikinci kez eklenmez.
    Dokunulmayanlar: models, runtime, kullanıcı hafızası/sohbetleri, 3000 portu, ALODBEBTC/BEALOD/ETRE ve
    diğer tüm servisler. Bu bir model fine-tuning işlemi değildir; model ağırlıkları değişmez.
.PARAMETER InstallDir
    Kurulum klasörü (varsayılan: install.json bulunan C:\ALODBE-Native-AI).
#>
[CmdletBinding()]
param([string]$InstallDir = '')

$ErrorActionPreference = 'Stop'
Set-StrictMode -Version 2.0
$Package = if ($PSScriptRoot) { $PSScriptRoot } else { Split-Path -Parent $MyInvocation.MyCommand.Path }
$AppVersion = '1.2.2'
$AppPackage = Join-Path $Package "app\ALODBE-Native-AI-V$AppVersion"
. (Join-Path $AppPackage 'scripts\common.ps1')
$Port = 8765
$Stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
$Supported = @('1.0.001', '1.1.0', '1.1.1', '1.2.0', '1.2.1', '1.2.2')

Write-Host ''
Write-Host 'ALODBE ACADEMY V2 kurulumu' -ForegroundColor White

Write-Step 'Yönetici yetkisi'
Assert-Admin
Write-Ok 'Yönetici'

Write-Step 'Paket bütünlüğü (checksums.sha256)'
$sums = Join-Path $Package 'checksums.sha256'
if (-not (Test-Path -LiteralPath $sums)) { Fail 'checksums.sha256 bulunamadı; paket eksik.' }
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
$manifest = Get-Content -LiteralPath (Join-Path $Package 'manifest.json') -Raw -Encoding UTF8 | ConvertFrom-Json
if ($manifest.fine_tuning) { Fail 'Beklenmeyen manifest: fine_tuning true olamaz.' }
Write-Ok "$checked dosya doğrulandı · $($manifest.totals.fact + $manifest.totals.qa + $manifest.totals.scenario + $manifest.totals.error + $manifest.totals.decision) eğitim kaydı · $($manifest.totals.exam) sınav sorusu"

Write-Step 'Mevcut kurulum ve uyumluluk'
$Root = Resolve-InstallRoot $InstallDir ''
$info = Get-InstallInfo $Root
if ($Supported -notcontains [string]$info.Version) { Fail "Desteklenen sürümler: $($Supported -join ', '); bulunan: $($info.Version)" }
[void](Get-OurTask $Root)  # görev başka programa aitse durur
$dataDir = Join-Path $Root 'data'
$db = Join-Path $dataDir 'alodbe.sqlite3'
$logDir = Join-Path $dataDir 'logs'
New-Item -ItemType Directory -Force -Path $logDir | Out-Null
$log = Join-Path $logDir "academy-v2-install-$Stamp.log"
Write-Ok "Kurulum: $Root · sürüm $($info.Version)"

Write-Step 'Yedek (veritabanı, yapılandırma, install.json)'
$snap = Join-Path $dataDir "backups\academy-v2-$Stamp"
New-Item -ItemType Directory -Force -Path $snap | Out-Null
Stop-OurTask $Root
foreach ($f in @($db, "$db-wal", "$db-shm")) { if (Test-Path -LiteralPath $f) { Copy-Item -LiteralPath $f -Destination $snap } }
Copy-Item -LiteralPath (Join-Path $Root 'config\alodbe.toml') -Destination $snap
Copy-Item -LiteralPath (Join-Path $Root 'install.json') -Destination $snap
Write-Ok "Yedek: $snap"

$started = $false
try {
    if ([string]$info.Version -ne $AppVersion) {
        Write-Step "Uygulama $($info.Version) -> $AppVersion (update.ps1; kendi yedeği, testleri ve geri dönüşü vardır)"
        Invoke-Native 'powershell.exe' @('-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', (Join-Path $AppPackage 'update.ps1'),
                                          '-InstallDir', $Root) -LogFile $log
        $info = Get-InstallInfo $Root
        if ([string]$info.Version -ne $AppVersion) { Fail "Güncelleme sonrası sürüm $($info.Version); beklenen $AppVersion" }
        Write-Ok "Uygulama $AppVersion"
        Stop-OurTask $Root
    } else {
        Write-Ok "Uygulama zaten $AppVersion; güncelleme atlandı"
    }

    Write-Step 'Eğitim paketleri içe aktarılıyor (onay bekler, otomatik onay yok)'
    $py = Join-Path $Root 'venv\Scripts\python.exe'
    $app = Join-Path $Root 'app'
    $dbCheck = Join-Path $app 'tools\db_check.py'
    if (Test-Path -LiteralPath $db) {
        $pre = & $py -I $dbCheck $db
        if ($LASTEXITCODE -ne 0) { Fail "İçe aktarma öncesi bütünlük denetimi başarısız: $pre" }
    }
    Push-Location $app
    try { $impOut = & $py -m alodbe --root $Root academy import (Join-Path $Package 'academy') 2>&1 | ForEach-Object { "$_" } } finally { Pop-Location }
    $impOut | Add-Content -LiteralPath $log -Encoding UTF8
    if ($LASTEXITCODE -ne 0) { Fail "İçe aktarma başarısız: $($impOut -join ' ')" }
    $imp = ($impOut | Select-Object -Last 1) | ConvertFrom-Json
    $post = & $py -I $dbCheck $db
    if ($LASTEXITCODE -ne 0) { Fail "İçe aktarma sonrası bütünlük denetimi başarısız: $post" }
    $p = $post | ConvertFrom-Json
    if ($p.integrity -ne 'ok' -or [int]$p.schema -ne 3) { Fail "Beklenmeyen veritabanı durumu: şema $($p.schema), bütünlük $($p.integrity)" }
    Write-Ok "Yeni eğitim kaydı: $($imp.added_items) · yeni sınav sorusu: $($imp.added_questions) (yeniden kurulumda 0 olması normaldir)"

    Write-Step 'Servis başlatılıyor'
    Start-ScheduledTask -TaskName $script:TaskName
    $started = $true
    $health = Wait-Health $Port 120
    if (-not $health) { Fail "Servis 120 saniyede yanıt vermedi. Günlük: $logDir\alodbe.log" }
    if ($health.version -ne $AppVersion -or $health.memory_db -ne 'ok') { Fail "Sağlık: sürüm $($health.version), hafıza $($health.memory_db)" }
    Write-Ok "Çalışıyor: sürüm $($health.version) · hafıza ok"
} catch {
    $err = $_.Exception.Message
    Write-Host ''
    Write-Host "AKADEMİ KURULUMU BAŞARISIZ: $err" -ForegroundColor Red
    $now = Get-InstallInfo $Root
    if ([string]$now.Version -eq $AppVersion -and (Test-Path -LiteralPath (Join-Path $snap (Split-Path $db -Leaf)))) {
        # Uygulama güncel; yalnızca bu betiğin içe aktarma adımı geri alınır (veritabanı yedekten).
        # Güncelleme adımı başarısız olduysa update.ps1 kendi geri dönüşünü zaten yaptı; veritabanına dokunulmaz.
        Write-Host 'Veritabanı akademi yedeğinden geri yükleniyor...' -ForegroundColor Yellow
        Stop-OurTask $Root
        $saved = Join-Path $snap (Split-Path $db -Leaf)
        $savedVersion = (Get-Content -LiteralPath (Join-Path $snap 'install.json') -Raw -Encoding UTF8 | ConvertFrom-Json).Version
        if ([string]$savedVersion -eq $AppVersion) {
            foreach ($suffix in @('', '-wal', '-shm')) {
                $f = "$db$suffix"
                if (Test-Path -LiteralPath $f) { Remove-Item -LiteralPath $f -Force }
                $s = Join-Path $snap ((Split-Path $db -Leaf) + $suffix)
                if (Test-Path -LiteralPath $s) { Copy-Item -LiteralPath $s -Destination $f }
            }
            Write-Host 'Veritabanı geri yüklendi.' -ForegroundColor Yellow
        } else {
            Write-Host "Veritabanı yedeği $savedVersion sürümüne ait; şema 3 veritabanı korunuyor (yalnızca onay bekleyen kayıtlar eklenmiş olabilir; rollback.ps1 ile pasifleştirilebilir)." -ForegroundColor Yellow
        }
    }
    if (-not $started -or -not (Get-Health $Port)) {
        if (Get-ScheduledTask -TaskName $script:TaskName -ErrorAction SilentlyContinue) { Start-ScheduledTask -TaskName $script:TaskName }
        if (Wait-Health $Port 120) { Write-Host 'Servis yeniden çalışıyor.' -ForegroundColor Yellow }
        else { Write-Host 'Servis yanıt vermiyor; diagnose.ps1 çalıştırın.' -ForegroundColor Red }
    }
    Write-Host "Yedek: $snap · Günlük: $log" -ForegroundColor Yellow
    exit 1
}

Write-Step 'Doğrulama (verify.ps1)'
& powershell.exe -NoProfile -ExecutionPolicy Bypass -File (Join-Path $Package 'verify.ps1') -InstallDir $Root
if ($LASTEXITCODE -ne 0) { Write-Host 'Doğrulama başarısız; ayrıntı yukarıda. Kayıtlar onay beklediği için etkin hafıza değişmedi.' -ForegroundColor Red; exit 1 }

Write-Host ''
Write-Host 'ALODBE ACADEMY V2 kuruldu.' -ForegroundColor Green
Write-Host 'Eğitim kayıtları ONAY BEKLİYOR: Panel -> Akademi -> Eğitim onay merkezi.'
Write-Host 'Onaylamadığınız hiçbir kayıt ajanların etkin hafızasına girmez. Sınavları aynı ekrandan başlatabilirsiniz (kurulu model gerekir).'
Write-Host "Yedek: $snap"
