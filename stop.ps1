<# ALODBE-Native-AI servisini ve yalnızca bu kurulumun llama-server sürecini durdurur. #>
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
Write-Step 'ALODBE durduruluyor'
Stop-OurTask $Root
Write-Ok 'Durduruldu (görev kayıtlı kalır; açılışta yeniden başlar)'
