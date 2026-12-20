<# ALODBE hafızasını (SQLite çevrimiçi yedek), yapılandırmayı ve model meta dosyalarını
   data\backups altına zip olarak yedekler. Servis çalışırken de güvenlidir. Model .gguf dosyaları yedeklenmez. #>
[CmdletBinding()]
param([string]$InstallDir = '')
$ErrorActionPreference = 'Stop'
# InstallDir düzeltmesi: betik klasörü bilinmiyorsa (kopyala-yapıştır, -Command) C:\ALODBE-Native-AI denenir.
$ScriptDir = if ($PSScriptRoot) { $PSScriptRoot } elseif ($MyInvocation.MyCommand.Path) { Split-Path -Parent $MyInvocation.MyCommand.Path } else { 'C:\ALODBE-Native-AI' }
$common = Join-Path $ScriptDir 'scripts\common.ps1'
if (-not (Test-Path -LiteralPath $common)) { $common = 'C:\ALODBE-Native-AI\scripts\common.ps1' }
. $common
$Root = Resolve-InstallRoot $InstallDir $ScriptDir
Write-Step 'Yedek alınıyor'
Invoke-Native (Join-Path $Root 'venv\Scripts\python.exe') @('-m', 'alodbe', '--root', $Root, 'backup', '--reason', 'manual') -WorkingDirectory (Join-Path $Root 'app')
Get-ChildItem -LiteralPath (Join-Path $Root 'data\backups') -Filter 'alodbe-backup-*.zip' | Sort-Object LastWriteTime -Descending |
    Select-Object -First 5 Name, @{n = 'KB'; e = { [int]($_.Length / 1KB) } }, LastWriteTime | Format-Table -AutoSize
