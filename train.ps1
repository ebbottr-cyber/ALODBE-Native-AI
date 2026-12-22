<#
.SYNOPSIS
    ALODBE kendi kendine eğitim. Kişisel asistan: soru çözme, ders bulma, dersi sınama ve ayrı sınav.
    Commerce Hunter: bilgi bankası, araç senaryoları, kural önerileri ve deneysel model karşılaştırması.
.DESCRIPTION
    Dil modelinin ağırlıkları değişmez. Yeni kurallar yalnızca TASLAK olarak eklenir ve geçmiş veride sınanır;
    üretime almak için panelde (Commerce AI > Öğrenme) onayınız gerekir. Rapor: data\reports
.PARAMETER WithModel
    Yerel dil modeliyle asistanı -Count soru çalıştırır, 33 soruluk ayrı sınava ve 16 soruluk e-ticaret sınavına sokar. Aynı anda tek model çalışabildiği için servis bu
    sırada durdurulur ve bitince yeniden başlatılır. CPU'da uzun sürebilir.
#>
[CmdletBinding()]
param([string]$InstallDir = '', [switch]$WithModel, [ValidateRange(0, 100)][int]$Count = 20)
$ErrorActionPreference = 'Stop'
$ScriptDir = if ($PSScriptRoot) { $PSScriptRoot } elseif ($MyInvocation.MyCommand.Path) { Split-Path -Parent $MyInvocation.MyCommand.Path } else { 'C:\ALODBE-Native-AI' }
$common = Join-Path $ScriptDir 'scripts\common.ps1'
if (-not (Test-Path -LiteralPath $common)) { $common = 'C:\ALODBE-Native-AI\scripts\common.ps1' }
. $common
$Root = Resolve-InstallRoot $InstallDir $ScriptDir
$info = Get-InstallInfo $Root
$py = Join-Path $Root 'venv\Scripts\python.exe'
$arguments = @('-m', 'alodbe', '--root', $Root, 'commerce', 'train')
$assistantArgs = @('-m', 'alodbe', '--root', $Root, 'assistant', 'train', '--count', [string]$Count)
$restart = $false
if ($WithModel) {
    Assert-Admin
    $arguments += '--with-model'; $assistantArgs += '--with-model'
    $task = Get-OurTask $Root
    $restart = [bool]($task -and [string]$task.State -eq 'Running')
    if ($restart) { Write-Step 'Model sınavı için servis geçici olarak durduruluyor'; Stop-OurTask $Root }
}
try {
    Write-Step 'Öğrenme ve değerlendirme'
    Invoke-Native $py $assistantArgs -WorkingDirectory (Join-Path $Root 'app')
    Invoke-Native $py $arguments -WorkingDirectory (Join-Path $Root 'app')
    Write-Ok "Tamamlandı. Raporlar: $Root\data\reports"
} finally {
    if ($restart) {
        Start-ScheduledTask -TaskName $script:TaskName
        if (Wait-Health ([int]$info.Port) 90) { Write-Ok 'Servis yeniden başlatıldı' } else { Write-Warn2 'Servis yanıt vermedi; healthcheck.ps1 çalıştırın' }
    }
}
