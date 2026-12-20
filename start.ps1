<# ALODBE-Native-AI servisini başlatır ve sağlık denetimini bekler.
   Kullanım: powershell -NoProfile -ExecutionPolicy Bypass -File C:\ALODBE-Native-AI\start.ps1 #>
[CmdletBinding()]
param([string]$InstallDir = $PSScriptRoot)
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'scripts\common.ps1')
Assert-Admin
$Root = [IO.Path]::GetFullPath($InstallDir).TrimEnd('\')
$info = Get-InstallInfo $Root
if (-not $info) { Fail "$Root içinde ALODBE kurulumu bulunamadı." }
$task = Get-OurTask $Root
if (-not $task) { Fail "'$($script:TaskName)' görevi yok; install.ps1 ile yeniden kurun." }
if ($task.State -ne 'Running') { Start-ScheduledTask -TaskName $script:TaskName }
Write-Step 'Sağlık denetimi bekleniyor'
$health = Wait-Health ([int]$info.Port) 90
if (-not $health) { Fail "Servis yanıt vermedi. Günlük: $Root\data\logs\alodbe.log" }
Write-Ok "Çalışıyor: http://127.0.0.1:$($info.Port) · durum $($health.status) · model $($health.model.state)"
