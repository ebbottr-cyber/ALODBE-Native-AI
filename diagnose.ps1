<# ALODBE tanılama: yalnızca okur, hiçbir şeyi değiştirmez. Çıktı ekrana ve %TEMP% altına yazılır. #>
[CmdletBinding()]
param([string]$InstallDir = 'C:\ALODBE-Native-AI')
$ErrorActionPreference = 'Continue'
$ScriptDir = if ($PSScriptRoot) { $PSScriptRoot } else { 'C:\ALODBE-Native-AI' }
$common = Join-Path $ScriptDir 'scripts\common.ps1'
if (-not (Test-Path -LiteralPath $common)) { $common = 'C:\ALODBE-Native-AI\scripts\common.ps1' }
. $common
$Root = [IO.Path]::GetFullPath($InstallDir).TrimEnd('\')
$report = New-Object System.Collections.Generic.List[string]
function Add([string]$Name, $Value) { $report.Add(('{0,-24}: {1}' -f $Name, $Value)) }

$os = Get-CimInstance Win32_OperatingSystem
$cpu = Get-CimInstance Win32_Processor | Select-Object -First 1
Add 'Zaman' (Get-Date).ToString('s')
Add 'İşletim sistemi' "$($os.Caption) $($os.Version)"
Add 'İşlemci' "$($cpu.Name) · mantıksal $([Environment]::ProcessorCount)"
$totalGb = [math]::Round($os.TotalVisibleMemorySize / 1MB, 1)
$usedPct = [math]::Round(100 * (1 - $os.FreePhysicalMemory / $os.TotalVisibleMemorySize), 1)
Add 'Sistem RAM' "$totalGb GB · kullanım %$usedPct (ALODBE sınırı %85)"
$drive = Get-PSDrive -Name ($Root.Substring(0, 1)) -ErrorAction SilentlyContinue
if ($drive) { Add 'Boş disk' ("{0:N1} GB" -f ($drive.Free / 1GB)) }

$info = Get-InstallInfo $Root
if ($info) {
    Add 'Kurulum' "$($info.Product) $($info.Version) · $($info.InstalledAt)"
    Add 'Python' "$($info.Python) ($($info.PythonVersion))"
    Add 'llama.cpp' $(if ($info.LlamaCpp) { "$($info.LlamaCpp.Tag) $($info.LlamaCpp.Asset)" } else { 'kurulu değil' })
    Add 'Kurallar özeti' $info.RulesSha256
} else {
    Add 'Kurulum' "bulunamadı ($Root)"
}
$task = Get-ScheduledTask -TaskName $script:TaskName -ErrorAction SilentlyContinue
if ($task) {
    $ti = Get-ScheduledTaskInfo -TaskName $script:TaskName
    Add 'Görev' "$($task.State) · kullanıcı $($task.Principal.UserId) · son sonuç $($ti.LastTaskResult) · son çalışma $($ti.LastRunTime)"
} else { Add 'Görev' 'yok' }
$port = 8765
if ($info) { $port = [int]$info.Port }
$listen = Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue | Select-Object -First 1
Add "Port $port" $(if ($listen) { "dinleniyor ($($listen.LocalAddress), PID $($listen.OwningProcess))" } else { 'dinlenmiyor' })

Disable-ProxyForLocal
$health = Get-Health $port
if ($health) {
    Add 'Sağlık' "$($health.status) · DB $($health.memory_db) · Job Object $($health.job_object)"
    Add 'Model' "$($health.model.state) · $($health.model.model) · varsayılan $($health.model.default_model) · çalışma zamanı $($health.model.runtime_available)"
    Add 'ALODBE RAM' ("{0:N2} / {1:N0} GB" -f ($health.ram.alodbe_bytes / 1GB), ($health.ram.budget_bytes / 1GB))
    Add 'İnternet / Otonom' "$($health.internet_enabled) / $($health.autonomous_enabled)"
} else { Add 'Sağlık' 'yanıt yok' }

$procs = Get-CimInstance Win32_Process -ErrorAction SilentlyContinue | Where-Object {
    $_.ExecutablePath -and $_.ExecutablePath.ToLowerInvariant().StartsWith($Root.ToLowerInvariant()) }
foreach ($p in $procs) { Add "Süreç $($p.ProcessId)" ("{0} · {1:N0} MB" -f $p.Name, ($p.WorkingSetSize / 1MB)) }
$models = Get-ChildItem -LiteralPath (Join-Path $Root 'models') -Filter '*.gguf' -ErrorAction SilentlyContinue
Add 'Modeller' $(if ($models) { ($models | ForEach-Object { "{0} ({1:N2} GB)" -f $_.Name, ($_.Length / 1GB) }) -join ', ' } else { 'yok' })
$backups = Get-ChildItem -LiteralPath (Join-Path $Root 'data\backups') -Filter '*.zip' -ErrorAction SilentlyContinue | Sort-Object LastWriteTime -Descending
Add 'Yedekler' $(if ($backups) { "$($backups.Count) adet · son $($backups[0].Name)" } else { 'yok' })

$report.Add('')
$report.Add('--- alodbe.log (son 25 satır) ---')
$log = Join-Path $Root 'data\logs\alodbe.log'
if (Test-Path -LiteralPath $log) { Get-Content -LiteralPath $log -Tail 25 -Encoding UTF8 | ForEach-Object { $report.Add($_) } } else { $report.Add('(yok)') }
$report.Add('--- llama-server.log (son 15 satır) ---')
$llog = Join-Path $Root 'data\logs\llama-server.log'
if (Test-Path -LiteralPath $llog) { Get-Content -LiteralPath $llog -Tail 15 | ForEach-Object { $report.Add($_) } } else { $report.Add('(yok)') }

$out = Join-Path $env:TEMP ("alodbe-diagnose-{0}.txt" -f (Get-Date -Format 'yyyyMMdd-HHmmss'))
$report | Out-Host
Write-Utf8NoBom $out ($report -join "`r`n")
Write-Host "`nRapor: $out"
