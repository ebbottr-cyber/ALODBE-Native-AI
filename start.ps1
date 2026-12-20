<# ALODBE-Native-AI servisini başlatır ve sağlık denetimini bekler.
   Kullanım: powershell -NoProfile -ExecutionPolicy Bypass -File C:\ALODBE-Native-AI\start.ps1 #>
[CmdletBinding()]
param([string]$InstallDir = '')
$ErrorActionPreference = 'Stop'
# InstallDir düzeltmesi: betik klasörü bilinmiyorsa (kopyala-yapıştır, -Command) C:\ALODBE-Native-AI denenir.
$ScriptDir = if ($PSScriptRoot) { $PSScriptRoot } elseif ($MyInvocation.MyCommand.Path) { Split-Path -Parent $MyInvocation.MyCommand.Path } else { 'C:\ALODBE-Native-AI' }
$common = Join-Path $ScriptDir 'scripts\common.ps1'
if (-not (Test-Path -LiteralPath $common)) { $common = 'C:\ALODBE-Native-AI\scripts\common.ps1' }
. $common
Assert-Admin
$Root = Resolve-InstallRoot $InstallDir $ScriptDir
$info = Get-InstallInfo $Root
$task = Get-OurTask $Root
if (-not $task) { Fail "'$($script:TaskName)' görevi yok; install.ps1 ile yeniden kurun." }
if ($task.State -ne 'Running') { Start-ScheduledTask -TaskName $script:TaskName }
Write-Step 'Sağlık denetimi bekleniyor'
$health = Wait-Health ([int]$info.Port) 90
if (-not $health) { Fail "Servis yanıt vermedi. Günlük: $Root\data\logs\alodbe.log" }
Write-Ok "Çalışıyor: http://127.0.0.1:$($info.Port) · durum $($health.status) · model $($health.model.state)"
