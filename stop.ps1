<# ALODBE-Native-AI servisini ve yalnızca bu kurulumun llama-server sürecini durdurur. #>
[CmdletBinding()]
param([string]$InstallDir = $PSScriptRoot)
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'scripts\common.ps1')
Assert-Admin
$Root = [IO.Path]::GetFullPath($InstallDir).TrimEnd('\')
if (-not (Get-InstallInfo $Root)) { Fail "$Root içinde ALODBE kurulumu bulunamadı." }
Write-Step 'ALODBE durduruluyor'
Stop-OurTask $Root
Write-Ok 'Durduruldu (görev kayıtlı kalır; açılışta yeniden başlar)'
