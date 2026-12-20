<#
.SYNOPSIS
    ALODBE ACADEMY V2 doğrulaması (salt okunur; hiçbir şeyi değiştirmez).

.DESCRIPTION
    Kullanım (PowerShell, ALODBE-ACADEMY-V2 klasöründe):
        powershell -NoProfile -ExecutionPolicy Bypass -File .\verify.ps1

    Denetimler: paket bütünlüğü, kurulu sürüm (1.2.0), veritabanı şeması (3) ve SQLite bütünlüğü,
    içe aktarılan paket/kayıt/soru sayılarının manifest ile eşleşmesi, onaylanmamış kayıtların etkin
    hafızada olmaması, servis sağlığı ve Akademi V2 uç noktası. Başarısız denetim varsa çıkış kodu 1'dir.
#>
[CmdletBinding()]
param([string]$InstallDir = '')

$ErrorActionPreference = 'Stop'
Set-StrictMode -Version 2.0
$Package = if ($PSScriptRoot) { $PSScriptRoot } else { Split-Path -Parent $MyInvocation.MyCommand.Path }
$AppVersion = '1.2.0'
. (Join-Path $Package "app\ALODBE-Native-AI-V$AppVersion\scripts\common.ps1")
$Port = 8765
$failures = New-Object System.Collections.Generic.List[string]
function Check([string]$Name, [bool]$Ok, [string]$Detail = '') {
    if ($Ok) { Write-Ok "$Name $Detail" } else { Write-Host "    [HATA] $Name $Detail" -ForegroundColor Red; $failures.Add($Name) }
}

Write-Host ''
Write-Host 'ALODBE ACADEMY V2 doğrulaması' -ForegroundColor White

Write-Step 'Paket bütünlüğü'
$bad = 0; $n = 0
foreach ($line in Get-Content -LiteralPath (Join-Path $Package 'checksums.sha256') -Encoding UTF8) {
    if (-not $line.Trim()) { continue }
    $hash, $rel = $line -split '  ', 2
    $file = Join-Path $Package ($rel -replace '/', '\')
    $n++
    if (-not (Test-Path -LiteralPath $file) -or (Get-FileHash -LiteralPath $file -Algorithm SHA256).Hash.ToLowerInvariant() -ne $hash) { $bad++ }
}
Check 'checksums.sha256' ($bad -eq 0) "($n dosya, $bad hatalı)"
$manifest = Get-Content -LiteralPath (Join-Path $Package 'manifest.json') -Raw -Encoding UTF8 | ConvertFrom-Json
Check 'Manifest: fine-tuning yok' (-not $manifest.fine_tuning)

Write-Step 'Kurulum'
$Root = Resolve-InstallRoot $InstallDir ''
$info = Get-InstallInfo $Root
Check 'Sürüm' ([string]$info.Version -eq $AppVersion) "($($info.Version))"
$py = Join-Path $Root 'venv\Scripts\python.exe'
$app = Join-Path $Root 'app'
$db = Join-Path $Root 'data\alodbe.sqlite3'

Write-Step 'Veritabanı'
$out = & $py -I (Join-Path $app 'tools\db_check.py') $db
$okRun = ($LASTEXITCODE -eq 0)
$dbInfo = if ($okRun) { $out | ConvertFrom-Json } else { $null }
Check 'SQLite bütünlüğü' ($okRun -and $dbInfo.integrity -eq 'ok') $(if ($dbInfo) { "($($dbInfo.integrity))" } else { "$out" })
Check 'Şema 3' ($okRun -and [int]$dbInfo.schema -eq 3) $(if ($dbInfo) { "($($dbInfo.schema))" } else { '' })

Write-Step 'İçe aktarılan eğitim verisi'
Push-Location $app
try { $stOut = & $py -m alodbe --root $Root academy status 2>&1 | ForEach-Object { "$_" } } finally { Pop-Location }
if ($LASTEXITCODE -ne 0) { Check 'academy status' $false ($stOut -join ' ') }
else {
    $st = ($stOut | Select-Object -Last 1) | ConvertFrom-Json
    $expectedQuestions = [int]$manifest.totals.exam
    Check 'Sınav soruları' ([int]$st.questions -ge $expectedQuestions) "($($st.questions) / manifest $expectedQuestions)"
    foreach ($agent in $manifest.agents.PSObject.Properties) {
        $c = $agent.Value.counts
        $expected = [int]$c.fact + [int]$c.qa + [int]$c.scenario + [int]$c.error + [int]$c.decision
        $pack = @($st.packs_detail | Where-Object { $_.id -eq "academy-v2.$($agent.Name)" })
        if (-not $pack) { Check "Paket $($agent.Name)" $false '(bulunamadı)'; continue }
        Check "Paket $($agent.Name)" ([int]$pack[0].items -eq $expected) "($($pack[0].items) kayıt · durum $($pack[0].status) · bekleyen $($pack[0].pending))"
    }
    Check 'Onaysız kayıt etkin hafızada değil' ([int]$st.unapproved_active -eq 0) "($($st.unapproved_active))"
}
Write-Step 'Servis'
$health = Wait-Health $Port 60
Check 'Sağlık' ($null -ne $health -and $health.version -eq $AppVersion -and $health.memory_db -eq 'ok') $(if ($health) { "(sürüm $($health.version), hafıza $($health.memory_db))" } else { '(yanıt yok)' })
try {
    $acad = Invoke-RestMethod -UseBasicParsing -TimeoutSec 10 -Uri "http://127.0.0.1:$Port/api/academy/v2/status"
    Check 'Akademi V2 uç noktası' ([double]$acad.threshold -eq 0.85) "(eşik $($acad.threshold), paketler $(($acad.packs | ConvertTo-Json -Compress)))"
} catch { Check 'Akademi V2 uç noktası' $false $_.Exception.Message }

Write-Host ''
if ($failures.Count) {
    Write-Host "DOĞRULAMA BAŞARISIZ: $($failures -join ', ')" -ForegroundColor Red
    exit 1
}
Write-Host 'DOĞRULAMA BAŞARILI' -ForegroundColor Green
exit 0
