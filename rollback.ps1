<#
.SYNOPSIS
    Son güncellemeyi geri alır: önceki uygulama ve sanal ortam yeniden devreye girer. Hafıza SİLİNMEZ.
.DESCRIPTION
    1. Zip yedeği ve servis durduktan sonra mevcut veritabanının dosya kopyası alınır (data\backups\prerollback-...)
    2. app/venv, yapılandırma, install.json ve betikler güncelleme öncesi hâline döner
    3. Veritabanı KORUNUR (güncellemeden sonraki sohbet ve ürünler dahil). Önceki sürüm şema 3 ise yalnızca şema
       numarası uyarlanır. Daha eski sürümlerde veya -RestoreDatabase ile güncelleme öncesi kopya yüklenir.
    Başarısız olursa yeni sürüm yeniden devreye alınır.
.PARAMETER RestoreDatabase
    Veritabanını da güncelleme öncesi kopyaya döndürür (mevcut hâli prerollback klasöründe saklanır).
.PARAMETER Yes
    Onay sormaz.
#>
[CmdletBinding()]
param([string]$InstallDir = '', [switch]$RestoreDatabase, [switch]$Yes)
$ErrorActionPreference = 'Stop'
$ScriptDir = if ($PSScriptRoot) { $PSScriptRoot } elseif ($MyInvocation.MyCommand.Path) { Split-Path -Parent $MyInvocation.MyCommand.Path } else { 'C:\ALODBE-Native-AI' }
$common = Join-Path $ScriptDir 'scripts\common.ps1'
if (-not (Test-Path -LiteralPath $common)) { $common = 'C:\ALODBE-Native-AI\scripts\common.ps1' }
. $common
Assert-Admin
$Root = Resolve-InstallRoot $InstallDir $ScriptDir
$info = Get-InstallInfo $Root
$Port = [int]$info.Port
[void](Get-OurTask $Root)
$prev = Get-ChildItem -LiteralPath $Root -Directory -Filter 'app.prev-*' | Sort-Object Name -Descending | Select-Object -First 1
if (-not $prev) { Fail 'Geri dönülecek önceki sürüm yok (app.prev-* bulunamadı).' }
$stamp = $prev.Name.Substring('app.prev-'.Length)
$prevVenv = Join-Path $Root "venv.prev-$stamp"
$snap = Join-Path $Root "data\backups\preupdate-$stamp"
foreach ($need in @($prevVenv, (Join-Path $snap 'install.json'), (Join-Path $snap 'alodbe.toml'))) {
    if (-not (Test-Path -LiteralPath $need)) { Fail "Geri dönüş için gereken kopya eksik: $need. Hiçbir şey değiştirilmedi." }
}
$target = (Get-Content -LiteralPath (Join-Path $snap 'install.json') -Raw -Encoding UTF8 | ConvertFrom-Json).Version
$schema = 0
$beforeFile = Join-Path $snap 'db-before.json'
if (Test-Path -LiteralPath $beforeFile) { $schema = [int](Get-Content -LiteralPath $beforeFile -Raw -Encoding UTF8 | ConvertFrom-Json).schema }
$dbName = 'alodbe.sqlite3'
$db = Join-Path $Root "data\$dbName"
$restoreDb = [bool]$RestoreDatabase -or ($schema -gt 0 -and $schema -lt 3)
if ($restoreDb -and -not (Test-Path -LiteralPath (Join-Path $snap $dbName))) { Fail "Veritabanı kopyası yok: $snap. Hiçbir şey değiştirilmedi." }
Write-Host "Sürüm $($info.Version) -> $target" -ForegroundColor White
Write-Host $(if ($restoreDb) { 'Veritabanı güncelleme öncesi kopyaya dönecek; mevcut hâli ayrıca saklanacak.' } else { 'Veritabanı ve hafıza korunacak.' })
if (-not $Yes -and -not (Read-YesNo 'Geri dönülsün mü?')) { Write-Host 'Vazgeçildi.'; exit 0 }

$now = Get-Date -Format 'yyyyMMdd-HHmmss'
$app = Join-Path $Root 'app'; $venv = Join-Path $Root 'venv'
$oldApp = "$app.rolledback-$now"; $oldVenv = "$venv.rolledback-$now"
$safe = Join-Path $Root "data\backups\prerollback-$now"
Write-Step 'Yedek alınıyor'
Invoke-Native (Join-Path $venv 'Scripts\python.exe') @('-m', 'alodbe', '--root', $Root, 'backup', '--reason', 'prerollback') -WorkingDirectory $app
New-Item -ItemType Directory -Force -Path (Join-Path $safe 'scripts') | Out-Null
$files = @($script:RootScripts) + 'scripts\common.ps1'

function Copy-Db([string]$From, [string]$To) {
    foreach ($suffix in @('', '-wal', '-shm')) {
        $dst = Join-Path $To "$dbName$suffix"
        if (Test-Path -LiteralPath $dst) { Remove-Item -LiteralPath $dst -Force }
        $src = Join-Path $From "$dbName$suffix"
        if (Test-Path -LiteralPath $src) { Copy-Item -LiteralPath $src -Destination $dst }
    }
}
function Restore-Scripts([string]$From) {
    foreach ($script in $files) {
        $saved = Join-Path $From $script; $current = Join-Path $Root $script
        if (Test-Path -LiteralPath $saved) { Copy-Item -LiteralPath $saved -Destination $current -Force }
        elseif (Test-Path -LiteralPath $current) { Remove-Item -LiteralPath $current -Force }
    }
}

Write-Step 'Servis durduruluyor'
Stop-OurTask $Root
Copy-Db (Join-Path $Root 'data') $safe
Copy-Item -LiteralPath (Join-Path $Root 'install.json'), (Join-Path $Root 'config\alodbe.toml') -Destination $safe
foreach ($script in $files) { $f = Join-Path $Root $script; if (Test-Path -LiteralPath $f) { Copy-Item -LiteralPath $f -Destination (Join-Path $safe $script) } }
Write-Ok "Mevcut durum saklandı: $safe"
try {
    Write-Step 'Önceki sürüm devreye alınıyor'
    if ($restoreDb) { Copy-Db $snap (Join-Path $Root 'data') }
    elseif ($schema -ge 3) {
        Invoke-Native (Join-Path $venv 'Scripts\python.exe') @('-I', (Join-Path $app 'tools\set_schema.py'), $db, [string]$schema)
    }
    Rename-Item -LiteralPath $app -NewName (Split-Path $oldApp -Leaf)
    Rename-Item -LiteralPath $venv -NewName (Split-Path $oldVenv -Leaf)
    Rename-Item -LiteralPath $prev.FullName -NewName 'app'
    Rename-Item -LiteralPath $prevVenv -NewName 'venv'
    Copy-Item -LiteralPath (Join-Path $snap 'alodbe.toml') -Destination (Join-Path $Root 'config\alodbe.toml') -Force
    Copy-Item -LiteralPath (Join-Path $snap 'install.json') -Destination (Join-Path $Root 'install.json') -Force
    Restore-Scripts (Join-Path $snap 'scripts-root')
    Start-ScheduledTask -TaskName $script:TaskName
    $health = Wait-Health $Port 90
    if (-not $health -or $health.version -ne $target -or $health.memory_db -ne 'ok') { Fail "Önceki sürüm sağlıklı yanıt vermedi. Günlük: $Root\data\logs\alodbe.log" }
    Write-Ok "Sürüm $($health.version) çalışıyor"
} catch {
    Write-Host "GERİ DÖNÜŞ BAŞARISIZ: $($_.Exception.Message). Yeni sürüm yeniden devreye alınıyor..." -ForegroundColor Red
    Stop-OurTask $Root
    if (Test-Path -LiteralPath $oldApp) {
        if (Test-Path -LiteralPath $app) { Rename-Item -LiteralPath $app -NewName $prev.Name }
        Rename-Item -LiteralPath $oldApp -NewName 'app'
    }
    if (Test-Path -LiteralPath $oldVenv) {
        if (Test-Path -LiteralPath $venv) { Rename-Item -LiteralPath $venv -NewName (Split-Path $prevVenv -Leaf) }
        Rename-Item -LiteralPath $oldVenv -NewName 'venv'
    }
    Copy-Db $safe (Join-Path $Root 'data')
    Copy-Item -LiteralPath (Join-Path $safe 'alodbe.toml') -Destination (Join-Path $Root 'config\alodbe.toml') -Force
    Copy-Item -LiteralPath (Join-Path $safe 'install.json') -Destination (Join-Path $Root 'install.json') -Force
    Restore-Scripts $safe
    Start-ScheduledTask -TaskName $script:TaskName
    if (Wait-Health $Port 90) { Write-Host 'Yeni sürüm yeniden çalışıyor; veri kaybı yok.' -ForegroundColor Yellow } else { Write-Host "Servis yanıt vermedi. Kopyalar: $safe" -ForegroundColor Red }
    exit 1
}
Write-Host ''
Write-Host "GERİ DÖNÜŞ TAMAMLANDI: sürüm $target" -ForegroundColor Green
Write-Host "  Geri alınan sürümün dosyaları: $oldApp"
Write-Host "  Yeniden yükseltmek için paketteki UPDATE.ps1 çalıştırılabilir; Commerce verileri korunur."
exit 0
