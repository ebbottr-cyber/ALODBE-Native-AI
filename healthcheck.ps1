<#
.SYNOPSIS
    ALODBE sağlık denetimi. Yalnızca okur; hiçbir servisi, portu veya veriyi değiştirmez.
    Çıkış kodu: 0 = sorun yok, 1 = en az bir HATA.
#>
[CmdletBinding()]
param([string]$InstallDir = '')
$ErrorActionPreference = 'Stop'
$ScriptDir = if ($PSScriptRoot) { $PSScriptRoot } elseif ($MyInvocation.MyCommand.Path) { Split-Path -Parent $MyInvocation.MyCommand.Path } else { 'C:\ALODBE-Native-AI' }
$common = Join-Path $ScriptDir 'scripts\common.ps1'
if (-not (Test-Path -LiteralPath $common)) { $common = 'C:\ALODBE-Native-AI\scripts\common.ps1' }
. $common
$Root = Resolve-InstallRoot $InstallDir $ScriptDir
$info = Get-InstallInfo $Root
$Port = [int]$info.Port
$script:Failed = 0
function Check([string]$Name, [string]$State, [string]$Detail) {
    $color = @{ 'TAMAM' = 'Green'; 'UYARI' = 'Yellow'; 'HATA' = 'Red' }[$State]
    if ($State -eq 'HATA') { $script:Failed++ }
    Write-Host ("[{0}] {1}: {2}" -f $State, $Name, $Detail) -ForegroundColor $color
}
Write-Host "ALODBE sağlık denetimi - $Root" -ForegroundColor White
$task = Get-ScheduledTask -TaskName $script:TaskName -ErrorAction SilentlyContinue
if (-not $task) { Check 'Görev' 'HATA' 'kayıtlı değil' }
elseif ([string]$task.State -ne 'Running') { Check 'Görev' 'HATA' "$($task.State); start.ps1 ile başlatın" }
else { Check 'Görev' 'TAMAM' "çalışıyor ($($task.Principal.UserId))" }
$listen = @(Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue)
$open = @($listen | Where-Object { @('0.0.0.0', '::') -contains [string]$_.LocalAddress })
if ($open.Count) { Check 'Port' 'HATA' "$Port tüm ağa açık dinleniyor" } elseif (-not $listen.Count) { Check 'Port' 'HATA' "$Port dinlenmiyor" } else { Check 'Port' 'TAMAM' "$Port yalnızca yerel" }

Disable-ProxyForLocal
$health = Get-Health $Port
if (-not $health) {
    Check 'Servis' 'HATA' "yanıt yok; günlük: $Root\data\logs\alodbe.log"
} else {
    Check 'Servis' 'TAMAM' "sürüm $($health.version)"
    if ([string]$health.version -ne [string]$info.Version) { Check 'Sürüm' 'HATA' "çalışan $($health.version), kurulu $($info.Version)" }
    Check 'Hafıza' $(if ($health.memory_db -eq 'ok') { 'TAMAM' } else { 'HATA' }) ([string]$health.memory_db)
    Check 'RAM' $(if ($health.ram.system_ok) { 'TAMAM' } else { 'UYARI' }) ("sistem %{0:N0} (sınır %85) · ALODBE {1:N1} / {2:N0} GB" -f $health.ram.system_percent, ($health.ram.alodbe_bytes / 1GB), ($health.ram.budget_bytes / 1GB))
    Check 'Job Object' $(if ($health.job_object) { 'TAMAM' } else { 'HATA' }) $(if ($health.job_object) { 'etkin' } else { 'etkin değil' })
    Check 'Model' $(if ($health.model.runtime_available) { 'TAMAM' } else { 'UYARI' }) "$($health.model.state) · $($health.model.default_model)"
    try {
        $c = Invoke-RestMethod -UseBasicParsing -TimeoutSec 10 -Uri "http://127.0.0.1:$Port/api/commerce/status"
        Check 'Commerce kuyruğu' $(if ($c.queue.worker_alive) { 'TAMAM' } else { 'HATA' }) $(if ($c.queue.blocked_reason) { "bekliyor: $($c.queue.blocked_reason)" } else { 'hazır' })
        Check 'Commerce kaynakları' $(if ($c.network -and $c.consented) { 'TAMAM' } else { 'UYARI' }) "internet izni $(if ($c.network) { 'açık' } else { 'kapalı' }) · onaylı $($c.consented)/$($c.sources) · son denemede erişilen $($c.reachable)"
        Check 'Satın alma' 'TAMAM' ([string]$c.purchasing)
    } catch { Check 'Commerce AI' 'HATA' $_.Exception.Message }
}
$cpu = (Get-CimInstance Win32_Processor -ErrorAction SilentlyContinue | Measure-Object -Property LoadPercentage -Average).Average
if ($null -ne $cpu) { Check 'CPU' $(if ($cpu -lt 90) { 'TAMAM' } else { 'UYARI' }) "%$([int]$cpu)" }
$drive = Get-PSDrive -Name $Root.Substring(0, 1) -ErrorAction SilentlyContinue
if ($drive -and $drive.Free) { Check 'Disk' $(if ($drive.Free -gt 5GB) { 'TAMAM' } else { 'UYARI' }) ("{0:N0} GB boş" -f ($drive.Free / 1GB)) }
$backup = Get-ChildItem -LiteralPath (Join-Path $Root 'data\backups') -Filter '*.zip' -ErrorAction SilentlyContinue | Sort-Object LastWriteTime -Descending | Select-Object -First 1
Check 'Yedek' $(if ($backup -and $backup.LastWriteTime -gt (Get-Date).AddDays(-7)) { 'TAMAM' } else { 'UYARI' }) $(if ($backup) { "$($backup.Name)" } else { 'yok; backup.ps1 çalıştırın' })
Write-Host ''
if ($script:Failed) { Write-Host "SONUÇ: $($script:Failed) hata" -ForegroundColor Red; exit 1 }
Write-Host 'SONUÇ: hata yok' -ForegroundColor Green
exit 0
