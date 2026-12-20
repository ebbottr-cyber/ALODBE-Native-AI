<#
.SYNOPSIS
    ALODBE ACADEMY V2 geri alma.

.DESCRIPTION
    Varsayılan (güvenli): Akademi V2 paketlerinden hafızaya yazılmış bilgiler PASİFLEŞTİRİLİR (silinmez),
    paketler "geri alındı" olur. Kullanıcının kendi bilgileri, sohbetleri ve ayarları değişmez.
        powershell -NoProfile -ExecutionPolicy Bypass -File .\rollback.ps1

    İsteğe bağlı: veritabanını install.ps1'in aldığı yedekten geri yükleme. Yedekten SONRA yapılan sohbetler,
    öğrenilen bilgiler ve görevler kaybolur; bu yüzden açık onay ("EVET") istenir.
        powershell -NoProfile -ExecutionPolicy Bypass -File .\rollback.ps1 -VeritabaniYedegi
    Uygulama sürümü bu betikle düşürülmez (V1.2.0 kalır). Önceki uygulama kopyası kurulum klasöründe
    app.prev-<zaman> olarak saklanır.
#>
[CmdletBinding()]
param([string]$InstallDir = '', [switch]$VeritabaniYedegi, [string]$Yedek = '')

$ErrorActionPreference = 'Stop'
Set-StrictMode -Version 2.0
$Package = if ($PSScriptRoot) { $PSScriptRoot } else { Split-Path -Parent $MyInvocation.MyCommand.Path }
. (Join-Path $Package 'app\ALODBE-Native-AI-V1.2.0\scripts\common.ps1')
$Port = 8765

Write-Host ''
Write-Host 'ALODBE ACADEMY V2 geri alma' -ForegroundColor White
Write-Step 'Yönetici yetkisi'
Assert-Admin
$Root = Resolve-InstallRoot $InstallDir ''
$info = Get-InstallInfo $Root
$py = Join-Path $Root 'venv\Scripts\python.exe'
$app = Join-Path $Root 'app'
$db = Join-Path $Root 'data\alodbe.sqlite3'
Write-Ok "Kurulum: $Root · sürüm $($info.Version)"

if (-not $VeritabaniYedegi) {
    Write-Step 'Akademi V2 bilgileri pasifleştiriliyor (silme yok)'
    $manifest = Get-Content -LiteralPath (Join-Path $Package 'manifest.json') -Raw -Encoding UTF8 | ConvertFrom-Json
    $args2 = @('-m', 'alodbe', '--root', $Root, 'academy', 'rollback')
    foreach ($agent in $manifest.agents.PSObject.Properties) { $args2 += @('--pack', "academy-v2.$($agent.Name)") }
    Push-Location $app
    try { $out = & $py @args2 2>&1 | ForEach-Object { "$_" } } finally { Pop-Location }
    if ($LASTEXITCODE -ne 0) { Fail "Geri alma başarısız: $($out -join ' ')" }
    $r = ($out | Select-Object -Last 1) | ConvertFrom-Json
    Write-Ok "$($r.packs) paket geri alındı · $($r.facts_deactivated) bilgi pasifleştirildi"
    Write-Host 'Yeniden etkinleştirmek için install.ps1 tekrar çalıştırılabilir; kayıtlar yeniden onay bekler.'
    exit 0
}

Write-Step 'Veritabanı yedeği seçimi'
$backups = Join-Path $Root 'data\backups'
$candidate = if ($Yedek) { Get-Item -LiteralPath $Yedek } else {
    Get-ChildItem -LiteralPath $backups -Directory -Filter 'academy-v2-*' | Sort-Object Name -Descending | Select-Object -First 1 }
if (-not $candidate) { Fail 'academy-v2-* yedeği bulunamadı.' }
$saved = Join-Path $candidate.FullName (Split-Path $db -Leaf)
if (-not (Test-Path -LiteralPath $saved)) { Fail "Yedekte veritabanı yok: $($candidate.FullName)" }
$savedInfo = Get-Content -LiteralPath (Join-Path $candidate.FullName 'install.json') -Raw -Encoding UTF8 | ConvertFrom-Json
if ([string]$savedInfo.Version -ne [string]$info.Version) {
    Fail "Yedek $($savedInfo.Version) sürümüne ait; kurulu sürüm $($info.Version). Eski şemalı veritabanı yeni sürümle açılmaz; geri yükleme yapılmadı."
}
Write-Host "Yedek: $($candidate.FullName)" -ForegroundColor Yellow
Write-Host 'UYARI: Bu yedekten sonra yapılan sohbetler, öğrenilen bilgiler ve görevler kaybolacak.' -ForegroundColor Yellow
Write-Host 'Mevcut veritabanı ayrıca data\backups\before-restore-<zaman> klasörüne kopyalanır.' -ForegroundColor Yellow
$answer = Read-Host 'Devam etmek için EVET yazın'
if ($answer -cne 'EVET') { Write-Host 'İptal edildi; hiçbir şey değişmedi.'; exit 0 }

Stop-OurTask $Root
$keep = Join-Path $backups ("before-restore-" + (Get-Date -Format 'yyyyMMdd-HHmmss'))
New-Item -ItemType Directory -Force -Path $keep | Out-Null
foreach ($suffix in @('', '-wal', '-shm')) {
    $f = "$db$suffix"
    if (Test-Path -LiteralPath $f) { Copy-Item -LiteralPath $f -Destination $keep; Remove-Item -LiteralPath $f -Force }
    $s = Join-Path $candidate.FullName ((Split-Path $db -Leaf) + $suffix)
    if (Test-Path -LiteralPath $s) { Copy-Item -LiteralPath $s -Destination $f }
}
$check = & $py -I (Join-Path $app 'tools\db_check.py') $db
if ($LASTEXITCODE -ne 0) { Write-Host "Geri yüklenen veritabanı denetimi başarısız: $check" -ForegroundColor Red }
Start-ScheduledTask -TaskName $script:TaskName
if (Wait-Health $Port 120) { Write-Ok "Veritabanı geri yüklendi ve servis çalışıyor. Önceki hâli: $keep" }
else { Write-Host "Servis yanıt vermedi; diagnose.ps1 çalıştırın. Önceki hâli: $keep" -ForegroundColor Red; exit 1 }
