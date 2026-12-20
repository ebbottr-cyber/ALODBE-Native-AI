<# ALODBE-Native-AI kaldırma.
   Varsayılan: servis, uygulama, venv ve llama.cpp kaldırılır; data (hafıza, yedekler), models ve config KORUNUR.
   -RemoveData: her şey kaldırılır; önce son yedek C:\ALODBE-Native-AI-final-backup-<zaman>.zip olarak kök dışına kopyalanır.
   Yalnızca install.json ile ALODBE'ye ait olduğu doğrulanan klasör ve 'ALODBE-Native-AI' görevi silinir. #>
[CmdletBinding()]
param([string]$InstallDir = '', [switch]$RemoveData)
$ErrorActionPreference = 'Stop'
# InstallDir düzeltmesi: betik klasörü bilinmiyorsa (kopyala-yapıştır, -Command) C:\ALODBE-Native-AI denenir.
$ScriptDir = if ($PSScriptRoot) { $PSScriptRoot } elseif ($MyInvocation.MyCommand.Path) { Split-Path -Parent $MyInvocation.MyCommand.Path } else { 'C:\ALODBE-Native-AI' }
$common = Join-Path $ScriptDir 'scripts\common.ps1'
if (-not (Test-Path -LiteralPath $common)) { $common = 'C:\ALODBE-Native-AI\scripts\common.ps1' }
. $common
Assert-Admin
$Root = Resolve-InstallRoot $InstallDir $ScriptDir
# Betik kurulum klasöründen çalışıyorsa önce geçici klasöre kopyalanıp oradan yeniden başlatılır.
if ($ScriptDir.TrimEnd('\') -eq $Root -and -not $env:ALODBE_UNINSTALL_COPY) {
    $tmp = Join-Path $env:TEMP ("alodbe-uninstall-" + [guid]::NewGuid().ToString('N'))
    New-Item -ItemType Directory -Path (Join-Path $tmp 'scripts') | Out-Null
    Copy-Item -LiteralPath $PSCommandPath -Destination $tmp
    Copy-Item -LiteralPath $common -Destination (Join-Path $tmp 'scripts')
    $env:ALODBE_UNINSTALL_COPY = '1'
    $argList = @('-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', (Join-Path $tmp 'uninstall.ps1'), '-InstallDir', $Root)
    if ($RemoveData) { $argList += '-RemoveData' }
    & powershell.exe @argList
    exit $LASTEXITCODE
}

Write-Step 'Servis durduruluyor'
Stop-OurTask $Root
if (Get-OurTask $Root) { Unregister-ScheduledTask -TaskName $script:TaskName -Confirm:$false; Write-Ok 'Görev kaldırıldı' }

if ($RemoveData) {
    Write-Step 'Son yedek alınıyor'
    $py = Join-Path $Root 'venv\Scripts\python.exe'
    if (Test-Path -LiteralPath $py) {
        Invoke-Native $py @('-m', 'alodbe', '--root', $Root, 'backup', '--reason', 'uninstall') -WorkingDirectory (Join-Path $Root 'app')
        $last = Get-ChildItem -LiteralPath (Join-Path $Root 'data\backups') -Filter 'alodbe-backup-*.zip' | Sort-Object LastWriteTime -Descending | Select-Object -First 1
        $dest = Join-Path (Split-Path $Root -Parent) ("ALODBE-Native-AI-final-backup-{0}.zip" -f (Get-Date -Format 'yyyyMMdd-HHmmss'))
        Copy-Item -LiteralPath $last.FullName -Destination $dest
        Write-Ok "Son yedek: $dest"
    }
    Write-Step "Tüm kurulum kaldırılıyor: $Root"
    Remove-Item -LiteralPath $Root -Recurse -Force
    Write-Ok 'Kaldırıldı'
} else {
    Write-Step 'Uygulama dosyaları kaldırılıyor (data, models, config korunuyor)'
    foreach ($name in @('app', 'venv', 'runtime', 'scripts', 'start.ps1', 'stop.ps1', 'backup.ps1', 'diagnose.ps1', 'uninstall.ps1')) {
        $path = Join-Path $Root $name
        if (Test-Path -LiteralPath $path) { Remove-Item -LiteralPath $path -Recurse -Force }
    }
    Get-ChildItem -LiteralPath $Root -Directory | Where-Object { $_.Name -like 'app.prev-*' -or $_.Name -like 'venv.prev-*' } | Remove-Item -Recurse -Force
    $info = Get-Content -LiteralPath (Join-Path $Root 'install.json') -Raw -Encoding UTF8 | ConvertFrom-Json
    $info | Add-Member -NotePropertyName UninstalledAt -NotePropertyValue (Get-Date).ToString('s') -Force
    Write-Utf8NoBom (Join-Path $Root 'install.json') ($info | ConvertTo-Json -Depth 4)
    Write-Ok "Kaldırıldı. Korunan: $Root\data, $Root\models, $Root\config (yeniden kurulumda kullanılır)"
}
