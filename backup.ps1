<# ALODBE hafızasını (SQLite çevrimiçi yedek), yapılandırmayı ve model meta dosyalarını
   data\backups altına zip olarak yedekler. Servis çalışırken de güvenlidir. Model .gguf dosyaları yedeklenmez. #>
[CmdletBinding()]
param([string]$InstallDir = $PSScriptRoot)
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'scripts\common.ps1')
$Root = [IO.Path]::GetFullPath($InstallDir).TrimEnd('\')
if (-not (Get-InstallInfo $Root)) { Fail "$Root içinde ALODBE kurulumu bulunamadı." }
Write-Step 'Yedek alınıyor'
Invoke-Native (Join-Path $Root 'venv\Scripts\python.exe') @('-m', 'alodbe', '--root', $Root, 'backup', '--reason', 'manual') -WorkingDirectory (Join-Path $Root 'app')
Get-ChildItem -LiteralPath (Join-Path $Root 'data\backups') -Filter 'alodbe-backup-*.zip' | Sort-Object LastWriteTime -Descending |
    Select-Object -First 5 Name, @{n = 'KB'; e = { [int]($_.Length / 1KB) } }, LastWriteTime | Format-Table -AutoSize
