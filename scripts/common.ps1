# ALODBE-Native-AI ortak PowerShell yardımcıları (Windows PowerShell 5.1 uyumlu).
# Bu dosya yalnızca ALODBE kök klasörü, 'ALODBE-Native-AI' zamanlanmış görevi ve 8765 portu ile ilgilenir.

$script:TaskName = 'ALODBE-Native-AI'
$script:Product = 'ALODBE-Native-AI'

function Write-Step([string]$Text) { Write-Host "==> $Text" -ForegroundColor Cyan }
function Write-Ok([string]$Text) { Write-Host "    [OK] $Text" -ForegroundColor Green }
function Write-Warn2([string]$Text) { Write-Host "    [UYARI] $Text" -ForegroundColor Yellow }
function Fail([string]$Text) { throw "ALODBE: $Text" }

function Assert-Admin {
    $id = [Security.Principal.WindowsIdentity]::GetCurrent()
    $principal = New-Object Security.Principal.WindowsPrincipal($id)
    if (-not $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
        Fail 'Bu betik yönetici PowerShell penceresinde çalıştırılmalıdır.'
    }
}

# Yerel programı çalıştırır; çıkış kodu 0 değilse durur. Çıktı ekrana ve isteğe bağlı günlüğe yazılır.
function Invoke-Native {
    param([string]$FilePath, [string[]]$Arguments, [string]$LogFile, [string]$WorkingDirectory)
    $old = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    $here = Get-Location
    try {
        if ($WorkingDirectory) { Set-Location -LiteralPath $WorkingDirectory }
        if ($LogFile) {
            & $FilePath @Arguments 2>&1 | ForEach-Object { "$_" } | Tee-Object -FilePath $LogFile -Append | Out-Host
        } else {
            & $FilePath @Arguments 2>&1 | ForEach-Object { "$_" } | Out-Host
        }
        $code = $LASTEXITCODE
    } finally {
        Set-Location $here
        $ErrorActionPreference = $old
    }
    if ($code -ne 0) { Fail "$FilePath çıkış kodu $code ile başarısız oldu." }
}

function Get-InstallInfo([string]$Root) {
    $path = Join-Path $Root 'install.json'
    if (-not (Test-Path -LiteralPath $path)) { return $null }
    $info = Get-Content -LiteralPath $path -Raw -Encoding UTF8 | ConvertFrom-Json
    if ($info.Product -ne $script:Product) { return $null }
    return $info
}

# Kurulum klasörünü bulur (V1.1.0 InstallDir düzeltmesi). Sıra: -InstallDir, betiğin klasörü,
# ALODBE_ROOT ortam değişkeni, C:\ALODBE-Native-AI. Yalnızca install.json'u ALODBE'ye ait klasör kabul edilir.
# Betik paket klasöründen, kopyalanmış bir yerden veya $PSScriptRoot boşken çalıştırılsa da doğru kurulum bulunur.
function Resolve-InstallRoot([string]$Explicit, [string]$ScriptDir) {
    if ($Explicit) {
        $root = [IO.Path]::GetFullPath($Explicit).TrimEnd('\')
        if (-not (Get-InstallInfo $root)) { Fail "$root içinde ALODBE kurulumu bulunamadı (install.json yok)." }
        return $root
    }
    $candidates = @($ScriptDir, $env:ALODBE_ROOT, 'C:\ALODBE-Native-AI') | Where-Object { $_ }
    foreach ($candidate in $candidates) {
        $root = [IO.Path]::GetFullPath($candidate).TrimEnd('\')
        if (Get-InstallInfo $root) { return $root }
    }
    Fail ("ALODBE kurulumu bulunamadı. Denenen: " + ($candidates -join ', ') + '. -InstallDir ile klasörü verin.')
}

function Get-OurTask([string]$Root) {
    $task = Get-ScheduledTask -TaskName $script:TaskName -ErrorAction SilentlyContinue
    if (-not $task) { return $null }
    $exe = [string]$task.Actions[0].Execute
    $expected = Join-Path $Root 'venv\Scripts\python.exe'
    if ($exe -ne $expected) {
        Fail "'$($script:TaskName)' adlı görev başka bir programa ait ($exe). Dokunulmadı."
    }
    return $task
}

function Disable-ProxyForLocal {
    # Yerel sağlık denetimleri vekil sunucuya gitmesin.
    [System.Net.WebRequest]::DefaultWebProxy = New-Object System.Net.WebProxy
}

function Get-Health([int]$Port) {
    try {
        $resp = Invoke-WebRequest -UseBasicParsing -TimeoutSec 5 -Uri "http://127.0.0.1:$Port/api/health"
        return ($resp.Content | ConvertFrom-Json)
    } catch {
        return $null
    }
}

function Wait-Health([int]$Port, [int]$Seconds = 90) {
    Disable-ProxyForLocal
    $deadline = (Get-Date).AddSeconds($Seconds)
    while ((Get-Date) -lt $deadline) {
        $health = Get-Health $Port
        if ($health) { return $health }
        Start-Sleep -Seconds 2
    }
    return $null
}

function Stop-OurLlamaServers([string]$Root) {
    $runtime = (Join-Path $Root 'runtime\llama').ToLowerInvariant()
    Get-CimInstance Win32_Process -Filter "Name='llama-server.exe'" -ErrorAction SilentlyContinue | ForEach-Object {
        if ($_.ExecutablePath -and $_.ExecutablePath.ToLowerInvariant().StartsWith($runtime)) {
            Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue
            Write-Ok "ALODBE llama-server süreci durduruldu (PID $($_.ProcessId))"
        }
    }
}

function Stop-OurTask([string]$Root) {
    $task = Get-OurTask $Root
    if (-not $task) { return }
    if ($task.State -eq 'Running') {
        Stop-ScheduledTask -TaskName $script:TaskName
        for ($i = 0; $i -lt 30; $i++) {
            Start-Sleep -Seconds 1
            if ((Get-ScheduledTask -TaskName $script:TaskName).State -ne 'Running') { break }
        }
    }
    Stop-OurPython $Root
    Stop-OurLlamaServers $Root
}

function Stop-OurPython([string]$Root) {
    # Yalnızca bu kurulumun 'python -m alodbe --root <Root> serve' süreçleri.
    $needle = "--root `"$Root`" serve".ToLowerInvariant()
    Get-CimInstance Win32_Process -Filter "Name='python.exe'" -ErrorAction SilentlyContinue | ForEach-Object {
        if ($_.CommandLine -and $_.CommandLine.ToLowerInvariant().Contains($needle)) {
            Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue
            Write-Ok "ALODBE süreci durduruldu (PID $($_.ProcessId))"
        }
    }
}

function Write-Utf8NoBom([string]$Path, [string]$Text) {
    [IO.File]::WriteAllText($Path, $Text, (New-Object Text.UTF8Encoding $false))
}

# 8765 portunu ALODBE ile çakışacak biçimde dinleyen süreçler. Yalnızca yerel (127.0.0.1, ::1) ve tüm
# adresler (0.0.0.0, ::) sayılır. Tailscale'in 'tailscale serve' ile kendi Tailscale adresinde açtığı
# dinleyici (100.x / fd7a:...) ALODBE'nin yerel portuyla çakışmaz ve sayılmaz (V1.1.1 telefondan erişim).
function Get-ConflictingListener([int]$Port) {
    $local = @('127.0.0.1', '::1', '0.0.0.0', '::')
    @(Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue | Where-Object {
        $name = (Get-Process -Id $_.OwningProcess -ErrorAction SilentlyContinue).ProcessName
        ($local -contains [string]$_.LocalAddress) -and ($name -notmatch '^tailscale')
    })
}

function Format-Listener($Listener) {
    ($Listener | ForEach-Object {
        $name = (Get-Process -Id $_.OwningProcess -ErrorAction SilentlyContinue).ProcessName
        "$($_.LocalAddress):$($_.LocalPort) PID $($_.OwningProcess) $name"
    }) -join '; '
}

# -- Commerce Hunter (V2.0.0) ---------------------------------------------------------------------------------
$script:AppItems = @('alodbe', 'tests', 'config', 'tools', 'academy_src', 'docs', 'README.md', 'CHANGELOG.md', 'SECURITY.md', 'TEST_REPORT.md',
                     'requirements.txt', 'requirements.lock', 'requirements-browser.lock', 'requirements-ml.lock', 'requirements-voice.lock', 'LICENSE-NOTICES.md')
$script:RootScripts = @('start.ps1', 'stop.ps1', 'uninstall.ps1', 'backup.ps1', 'diagnose.ps1', 'update.ps1', 'remote-access.ps1',
                        'healthcheck.ps1', 'train.ps1', 'rollback.ps1')

# E/H sorusu. Etkileşimsiz oturumda veya boş yanıtta HAYIR kabul edilir.
function Read-YesNo([string]$Question) {
    try { $answer = Read-Host "$Question (E/H, varsayılan H)" } catch { return $false }
    return ([string]$answer).Trim() -match '^(e|evet|y|yes)$'
}

# Pazaryeri araştırması için internet izni. İzin verilse bile her kaynak panelde ayrıca onaylanır.
function Confirm-CommerceNetwork([string]$Current) {
    if ($Current -eq 'on') { return 'keep' }
    Write-Host ''
    Write-Host 'Commerce AI ürün araştırması için internete çıkış izni:' -ForegroundColor White
    Write-Host '  - Yalnızca listelenen pazaryeri/veri kaynaklarına, salt okunur (GET) istek yapılır.'
    Write-Host '  - robots.txt ve hız sınırlarına uyulur; CAPTCHA ve giriş ekranları aşılmaz.'
    Write-Host '  - Satın alma, ödeme ve tedarikçiye mesaj her durumda kapalıdır.'
    Write-Host '  - Her kaynağı ayrıca panelden (Commerce AI > Kaynaklar) onaylamanız gerekir.'
    if (Read-YesNo '  İzin veriyor musunuz?') { return 'on' }
    Write-Host '  İzin verilmedi. Sonradan: .\UPDATE.ps1 -CommerceNetwork' -ForegroundColor Yellow
    return 'keep'
}

function Get-CommerceNetwork([string]$Root) {
    $file = Join-Path $Root 'config\alodbe.toml'
    if (-not (Test-Path -LiteralPath $file)) { return 'off' }
    $section = ''
    foreach ($line in Get-Content -LiteralPath $file -Encoding UTF8) {
        if ($line -match '^\s*\[([^\]]+)\]') { $section = $Matches[1] }
        elseif ($section -eq 'commerce' -and $line -match '^\s*network\s*=\s*true') { return 'on' }
    }
    return 'off'
}

function Set-CommerceSwitch([string]$Root, [string]$Name, [string]$LogFile) {
    Invoke-Native (Join-Path $Root 'venv\Scripts\python.exe') @('-m', 'alodbe', '--root', $Root, 'commerce', $Name) -LogFile $LogFile -WorkingDirectory (Join-Path $Root 'app')
}

# İsteğe bağlı bileşenler PyPI'dan, kilit dosyasındaki SHA256 özetleriyle kurulur. Hata kurulumu bozmaz; uyarı verilir.
function Install-CommerceOptional([string]$Root, [bool]$Browser, [bool]$ML, [string]$LogFile, [bool]$Voice = $false) {
    $py = Join-Path $Root 'venv\Scripts\python.exe'
    $app = Join-Path $Root 'app'
    $pip = @('-m', 'pip', 'install', '--require-hashes', '--only-binary', ':all:', '--disable-pip-version-check', '-r')
    if ($Browser) {
        Write-Step 'İsteğe bağlı: Playwright ve Chromium'
        $old = $env:PLAYWRIGHT_BROWSERS_PATH
        try {
            $env:PLAYWRIGHT_BROWSERS_PATH = Join-Path $Root 'runtime\browsers'
            Invoke-Native $py ($pip + (Join-Path $app 'requirements-browser.lock')) -LogFile $LogFile
            Invoke-Native $py @('-m', 'playwright', 'install', 'chromium') -LogFile $LogFile
            Set-CommerceSwitch $Root 'browser-on' $LogFile
            Write-Ok 'Tarayıcı kuruldu ve açıldı'
        } catch { Write-Warn2 "Tarayıcı kurulamadı ($($_.Exception.Message)); araştırma HTTP istemcisiyle çalışır" }
        finally { $env:PLAYWRIGHT_BROWSERS_PATH = $old }
    }
    if ($ML) {
        Write-Step 'İsteğe bağlı: LightGBM ve River (deneysel)'
        try {
            Invoke-Native $py ($pip + (Join-Path $app 'requirements-ml.lock')) -LogFile $LogFile
            Write-Ok 'Deneysel öğrenme bileşenleri kuruldu'
        } catch { Write-Warn2 "LightGBM/River kurulamadı ($($_.Exception.Message)); kural tabanlı öğrenme çalışır" }
    }
    if ($Voice) {
        Write-Step 'İsteğe bağlı: yerel sesli komut ve Türkçe ses (ilk kurulumda yaklaşık 1 GB indirilir)'
        try {
            Invoke-Native $py ($pip + (Join-Path $app 'requirements-voice.lock')) -LogFile $LogFile
            Invoke-Native $py @('-m', 'alodbe', '--root', $Root, 'voice', 'install') -LogFile $LogFile -WorkingDirectory $app
            Invoke-Native $py @('-m', 'alodbe', '--root', $Root, 'voice', 'test') -LogFile $LogFile -WorkingDirectory $app
            Write-Ok 'Yerel ses kuruldu; konuşma ve tanıma bu sunucuda denendi'
        } catch { Write-Warn2 "Yerel ses hazır değil ($($_.Exception.Message)); yazılı komut çalışır. Günlük: $LogFile" }
    }
}
