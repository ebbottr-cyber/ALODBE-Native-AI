<#
.SYNOPSIS
    ALODBE Personal AI V2 - Commerce Hunter (ALODBE-Native-AI V2.2.0) kurulumu (Windows Server 2022, Python 3.12, yalnızca CPU).

.DESCRIPTION
    Tek komutla kurulum:
        powershell -NoProfile -ExecutionPolicy Bypass -File .\install.ps1

    Yapılanlar:
      1. Yönetici, paket bütünlüğü (SHA256SUMS.txt) ve Python 3.12 (64 bit) denetimi
      2. Hedef klasör ve 8765 portu denetimi (başka bir uygulamaya aitse durur)
      3. Uygulama dosyalarının C:\ALODBE-Native-AI\app altına kopyalanması
      4. Ayrı sanal ortam (venv) ve paket içindeki tekerleklerden (hash doğrulamalı, çevrimdışı) bağımlılık kurulumu
      5. llama.cpp resmi Windows CPU sürümünün GitHub'dan indirilmesi ve SHA256 doğrulaması
      6. Otomatik testler (başarısız olursa servis kaydedilmez)
      7. install.json (güvenlik kuralları özeti dahil), klasör izinleri ve 'ALODBE-Native-AI' zamanlanmış görevi
      8. Servisin başlatılması ve sağlık denetimi

    Dokunulmayanlar: C:\Python312 site-packages, diğer zamanlanmış görevler, diğer portlar ve
    servisler, trading botları ve veritabanları. Model dosyası indirilmez; model panelden lisans
    onayıyla indirilir.

.PARAMETER InstallDir
    Kurulum klasörü (varsayılan C:\ALODBE-Native-AI).
.PARAMETER Python
    Python 3.12 yorumlayıcısı (varsayılan C:\Python312\python.exe).
.PARAMETER LlamaCppZip
    İnternetsiz kurulum için önceden indirilmiş llama.cpp Windows CPU zip dosyası.
.PARAMETER LlamaCppSha256
    -LlamaCppZip ile verilen dosyanın beklenen SHA256 özeti (GitHub sürüm sayfasındaki değer).
.PARAMETER SkipLlamaCpp
    llama.cpp kurulmaz (panel ve hafıza çalışır, sohbet modeli çalışmaz).
.PARAMETER ForceLlamaCpp
    Güncellemede mevcut llama.cpp yerine yeniden indirir.
.PARAMETER CommerceNetwork
    Commerce AI araştırması için internet iznini sormadan açar (kaynak izinleri yine panelden verilir).
.PARAMETER NoCommerceNetwork
    İnternet iznini kapatır / sormaz.
.PARAMETER WithBrowser
    İsteğe bağlı Playwright + Chromium kurar (internet gerekir, yaklaşık 400 MB).
.PARAMETER WithML
    İsteğe bağlı deneysel LightGBM + River kurar (internet gerekir).
.PARAMETER WithVoice
    İsteğe bağlı yerel sesli komut ve Türkçe ses kurar (internet gerekir, yaklaşık 1 GB). Ses buluta gitmez.
#>
[CmdletBinding()]
param(
    [string]$InstallDir = 'C:\ALODBE-Native-AI',
    [string]$Python = 'C:\Python312\python.exe',
    [string]$LlamaCppZip = '',
    [string]$LlamaCppSha256 = '',
    [switch]$SkipLlamaCpp,
    [switch]$ForceLlamaCpp,
    [switch]$CommerceNetwork,
    [switch]$NoCommerceNetwork,
    [switch]$WithBrowser,
    [switch]$WithML,
    [switch]$WithVoice
)

$ErrorActionPreference = 'Stop'
Set-StrictMode -Version 2.0
. (Join-Path $PSScriptRoot 'scripts\common.ps1')

$Version = '2.2.0'
$Port = 8765
$LlamaTag = 'b13527'
$Package = $PSScriptRoot
$Root = [IO.Path]::GetFullPath($InstallDir).TrimEnd('\')
$Stamp = Get-Date -Format 'yyyyMMdd-HHmmss'

Write-Host ''
Write-Host "ALODBE-Native-AI $Version kurulumu" -ForegroundColor White
Write-Host "Paket : $Package"
Write-Host "Hedef : $Root"
Write-Host ''

# -- 1. Ön denetimler ---------------------------------------------------------------------
Write-Step 'Yönetici yetkisi denetleniyor'
Assert-Admin
Write-Ok 'Yönetici'

# Eski sürüm kuruluysa güncelleme betiği kullanılır: veritabanı kopyası, veri kaybı denetimi ve otomatik geri dönüş oradadır.
$installed = Get-InstallInfo $Root
if ($installed -and ([string]$installed.Version -ne $Version -or -not ($ForceLlamaCpp -or $LlamaCppZip))) {
    Write-Ok "Mevcut kurulum bulundu (sürüm $($installed.Version)); update.ps1 ile güncelleniyor, veriler korunacak"
    & (Join-Path $Package 'update.ps1') -InstallDir $Root -CommerceNetwork:$CommerceNetwork -NoCommerceNetwork:$NoCommerceNetwork -WithBrowser:$WithBrowser -WithML:$WithML -WithVoice:$WithVoice
    exit $LASTEXITCODE
}

Write-Step 'Paket bütünlüğü (SHA256SUMS.txt) denetleniyor'
$sums = Join-Path $Package 'SHA256SUMS.txt'
if (-not (Test-Path -LiteralPath $sums)) { Fail 'SHA256SUMS.txt bulunamadı; paket eksik.' }
$checked = 0
foreach ($line in Get-Content -LiteralPath $sums -Encoding UTF8) {
    if (-not $line.Trim()) { continue }
    $hash, $rel = $line -split '  ', 2
    $file = Join-Path $Package ($rel -replace '/', '\')
    if (-not (Test-Path -LiteralPath $file)) { Fail "Pakette eksik dosya: $rel" }
    if ((Get-FileHash -LiteralPath $file -Algorithm SHA256).Hash.ToLowerInvariant() -ne $hash) {
        Fail "Dosya bozuk veya değiştirilmiş: $rel"
    }
    $checked++
}
Get-ChildItem -LiteralPath $Package -Recurse -File | Unblock-File -ErrorAction SilentlyContinue
Write-Ok "$checked dosya doğrulandı"

Write-Step 'Python 3.12 denetleniyor'
if (-not (Test-Path -LiteralPath $Python)) { Fail "Python bulunamadı: $Python (-Python ile yol verin)" }
$pyCheck = & $Python -c "import sys,struct;print('%d.%d.%d' % sys.version_info[:3], struct.calcsize('P')*8)"
if ($LASTEXITCODE -ne 0 -or -not ($pyCheck -match '^3\.12\.\d+ 64$')) { Fail "Python 3.12 64 bit gerekli; bulunan: $pyCheck" }
Write-Ok "Python $pyCheck bit ($Python) - site-packages'a dokunulmayacak"

$existing = $null
$upgrade = $false
$createdRoot = $false
if (Test-Path -LiteralPath $Root) {
    $existing = Get-InstallInfo $Root
    if ($existing) {
        $upgrade = $true
        Write-Ok "Mevcut kurulum bulundu (sürüm $($existing.Version)); güncelleme yapılacak, veriler korunacak"
    } elseif (Get-ChildItem -LiteralPath $Root -Force | Select-Object -First 1) {
        Fail "$Root boş değil ve ALODBE kurulumu değil. Başka dosyalara dokunmamak için kurulum durduruldu."
    }
} else {
    New-Item -ItemType Directory -Path $Root | Out-Null
    $createdRoot = $true
}

$foreignTask = Get-ScheduledTask -TaskName $script:TaskName -ErrorAction SilentlyContinue
if ($foreignTask) { [void](Get-OurTask $Root) }  # başka programa aitse durur

if ($upgrade) {
    Write-Step 'Güncelleme öncesi yedek alınıyor ve servis durduruluyor'
    $oldPy = Join-Path $Root 'venv\Scripts\python.exe'
    if (Test-Path -LiteralPath $oldPy) {
        Invoke-Native $oldPy @('-m', 'alodbe', '--root', $Root, 'backup', '--reason', 'preupgrade') -WorkingDirectory (Join-Path $Root 'app')
    }
    Stop-OurTask $Root
    Write-Ok 'Yedek alındı, servis durduruldu'
}

Write-Step "Port $Port denetleniyor"
$listener = Get-ConflictingListener $Port
if ($listener) {
    Fail "Port $Port başka bir süreç tarafından kullanılıyor ($(Format-Listener $listener)). Mevcut servislere dokunulmadı."
}
Write-Ok "Port $Port boş"

# İzin sorusu baştan sorulur; sonraki adımlar gözetimsiz ilerler.
$net = if ($CommerceNetwork) { 'on' } elseif ($NoCommerceNetwork) { 'off' } else { Confirm-CommerceNetwork (Get-CommerceNetwork $Root) }

$logDir = Join-Path $Root 'data\logs'
New-Item -ItemType Directory -Force -Path $logDir, (Join-Path $Root 'models'), (Join-Path $Root 'config'), (Join-Path $Root 'runtime') | Out-Null
$installLog = Join-Path $logDir "install-$Stamp.log"

$prevApp = $null
$prevVenv = $null
try {
    # -- 2. Uygulama dosyaları ----------------------------------------------------------------
    Write-Step 'Uygulama dosyaları kopyalanıyor'
    $app = Join-Path $Root 'app'
    $venv = Join-Path $Root 'venv'
    if (Test-Path -LiteralPath $app) {
        $prevApp = "$app.prev-$Stamp"
        Rename-Item -LiteralPath $app -NewName (Split-Path $prevApp -Leaf)
    }
    if (Test-Path -LiteralPath $venv) {
        $prevVenv = "$venv.prev-$Stamp"
        Rename-Item -LiteralPath $venv -NewName (Split-Path $prevVenv -Leaf)
    }
    New-Item -ItemType Directory -Path $app | Out-Null
    foreach ($item in $script:AppItems) {
        $src = Join-Path $Package $item
        if (Test-Path -LiteralPath $src) { Copy-Item -LiteralPath $src -Destination $app -Recurse -Force }
    }
    Get-ChildItem -LiteralPath $app -Recurse -Directory -Filter '__pycache__' | Remove-Item -Recurse -Force
    foreach ($script in $script:RootScripts) {
        Copy-Item -LiteralPath (Join-Path $Package $script) -Destination $Root -Force
    }
    New-Item -ItemType Directory -Force -Path (Join-Path $Root 'scripts') | Out-Null
    Copy-Item -LiteralPath (Join-Path $Package 'scripts\common.ps1') -Destination (Join-Path $Root 'scripts') -Force
    $configFile = Join-Path $Root 'config\alodbe.toml'
    if (-not (Test-Path -LiteralPath $configFile)) {
        Copy-Item -LiteralPath (Join-Path $Package 'config\alodbe.toml') -Destination $configFile
        Write-Ok 'Varsayılan yapılandırma yazıldı (config\alodbe.toml)'
    } else {
        Write-Ok 'Mevcut yapılandırma korundu (config\alodbe.toml)'
    }

    # -- 3. Sanal ortam ve bağımlılıklar -------------------------------------------------------
    Write-Step 'Sanal ortam oluşturuluyor ve bağımlılıklar kuruluyor (çevrimdışı, hash doğrulamalı)'
    Invoke-Native $Python @('-m', 'venv', $venv) -LogFile $installLog
    $py = Join-Path $venv 'Scripts\python.exe'
    Invoke-Native $py @('-m', 'pip', 'install', '--no-index', '--find-links', (Join-Path $Package 'wheelhouse'),
                        '--require-hashes', '--only-binary', ':all:', '--disable-pip-version-check',
                        '-r', (Join-Path $Package 'requirements.lock')) -LogFile $installLog
    Invoke-Native $py @('-m', 'compileall', '-q', (Join-Path $app 'alodbe')) -LogFile $installLog
    Write-Ok 'Bağımlılıklar kuruldu'
    if ($upgrade) {
        # Eski yapılandırma yeni sınırlara getirilir (ör. RAM bütçesi en fazla 10 GB); yalnızca sıkılaştırır.
        Invoke-Native $py @('-m', 'alodbe', '--root', $Root, 'upgrade-config') -LogFile $installLog -WorkingDirectory $app
        Write-Ok 'Yapılandırma yeni sürüme uyarlandı'
    }

    # -- 4. llama.cpp --------------------------------------------------------------------------
    $llamaDir = Join-Path $Root 'runtime\llama'
    $llamaExe = Join-Path $llamaDir 'llama-server.exe'
    $llamaInfo = $null
    if ($SkipLlamaCpp) {
        Write-Warn2 'llama.cpp kurulumu atlandı (-SkipLlamaCpp). Sohbet modeli çalışmaz.'
    } elseif ((Test-Path -LiteralPath $llamaExe) -and -not $ForceLlamaCpp -and -not $LlamaCppZip) {
        Write-Ok 'Mevcut llama.cpp korundu'
        if ($existing -and ($existing.PSObject.Properties.Name -contains 'LlamaCpp')) { $llamaInfo = $existing.LlamaCpp }
    } else {
        Write-Step 'llama.cpp (resmi Windows CPU sürümü) hazırlanıyor'
        $tmp = Join-Path $env:TEMP "alodbe-llama-$Stamp"
        New-Item -ItemType Directory -Path $tmp | Out-Null
        try {
            if ($LlamaCppZip) {
                if (-not $LlamaCppSha256) { Fail '-LlamaCppZip ile birlikte -LlamaCppSha256 verilmelidir.' }
                $zip = (Resolve-Path -LiteralPath $LlamaCppZip).Path
                $expected = $LlamaCppSha256.ToLowerInvariant()
                $assetName = Split-Path $zip -Leaf
                $tag = 'manual'
            } else {
                [Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12
                $headers = @{ 'User-Agent' = 'ALODBE-Native-AI-installer'; 'Accept' = 'application/vnd.github+json' }
                try {
                    $release = Invoke-RestMethod -UseBasicParsing -Headers $headers -Uri "https://api.github.com/repos/ggml-org/llama.cpp/releases/tags/$LlamaTag"
                } catch {
                    Write-Warn2 "$LlamaTag sürümü alınamadı ($($_.Exception.Message)); en son sürüm deneniyor"
                    $release = Invoke-RestMethod -UseBasicParsing -Headers $headers -Uri 'https://api.github.com/repos/ggml-org/llama.cpp/releases/latest'
                }
                $asset = $release.assets | Where-Object { $_.name -like '*-bin-win-cpu-x64.zip' } | Select-Object -First 1
                if (-not $asset) { $asset = $release.assets | Where-Object { $_.name -like '*-bin-win-avx2-x64.zip' } | Select-Object -First 1 }
                if (-not $asset) { Fail "llama.cpp $($release.tag_name) sürümünde Windows CPU paketi bulunamadı." }
                $digest = ''
                if ($asset.PSObject.Properties.Name -contains 'digest') { $digest = [string]$asset.digest }
                if (-not ($digest -match '^sha256:([0-9a-fA-F]{64})$')) {
                    Fail "GitHub '$($asset.name)' için SHA256 özeti vermedi; doğrulanamayan dosya kurulmaz. -LlamaCppZip/-LlamaCppSha256 kullanın."
                }
                $expected = $Matches[1].ToLowerInvariant()
                $tag = $release.tag_name
                $assetName = $asset.name
                $zip = Join-Path $tmp $asset.name
                Write-Host "    İndiriliyor: $($asset.browser_download_url)"
                $old = $ProgressPreference
                $ProgressPreference = 'SilentlyContinue'
                try { Invoke-WebRequest -UseBasicParsing -Uri $asset.browser_download_url -OutFile $zip } finally { $ProgressPreference = $old }
            }
            $actual = (Get-FileHash -LiteralPath $zip -Algorithm SHA256).Hash.ToLowerInvariant()
            if ($actual -ne $expected) { Fail "llama.cpp SHA256 uyuşmuyor (beklenen $expected, bulunan $actual)." }
            Write-Ok "SHA256 doğrulandı: $assetName"
            $extract = Join-Path $tmp 'x'
            Expand-Archive -LiteralPath $zip -DestinationPath $extract
            $server = Get-ChildItem -LiteralPath $extract -Recurse -Filter 'llama-server.exe' | Select-Object -First 1
            if (-not $server) { Fail 'Zip içinde llama-server.exe bulunamadı.' }
            if (Test-Path -LiteralPath $llamaDir) { Remove-Item -LiteralPath $llamaDir -Recurse -Force }
            New-Item -ItemType Directory -Path $llamaDir | Out-Null
            Copy-Item -Path (Join-Path $server.DirectoryName '*') -Destination $llamaDir -Recurse -Force
            $llamaInfo = [ordered]@{ Tag = $tag; Asset = $assetName; Sha256 = $actual }
        } finally {
            Remove-Item -LiteralPath $tmp -Recurse -Force -ErrorAction SilentlyContinue
        }
    }
    if (Test-Path -LiteralPath $llamaExe) {
        $old = $ErrorActionPreference
        $ErrorActionPreference = 'Continue'
        $ver = & $llamaExe --version 2>&1 | ForEach-Object { "$_" }
        $code = $LASTEXITCODE
        $ErrorActionPreference = $old
        if ($code -eq -1073741515) {
            Fail 'llama-server.exe gerekli DLL bulamadı. Microsoft Visual C++ 2015-2022 (x64) yeniden dağıtılabilir paketini kurup tekrar deneyin.'
        }
        if ($code -ne 0) { Fail "llama-server.exe çalıştırılamadı (kod $code): $($ver -join ' ')" }
        Write-Ok ("llama-server: " + (($ver | Select-String 'version') -join ' '))
    }

    # -- 5. Testler ----------------------------------------------------------------------------
    Write-Step 'Otomatik testler çalıştırılıyor'
    $testLog = Join-Path $logDir "install-tests-$Stamp.log"
    Invoke-Native $py @('-m', 'unittest', 'discover', '-s', 'tests', '-t', '.', '-v') -LogFile $testLog -WorkingDirectory $app
    Write-Ok "Testler geçti (ayrıntı: $testLog)"

    # -- 6. Kayıt, izinler, görev --------------------------------------------------------------
    Write-Step 'Kurulum kaydı ve izinler'
    Push-Location $app
    try { $rulesDigest = (& $py -m alodbe rules-digest).Trim() } finally { Pop-Location }
    if (-not ($rulesDigest -match '^[0-9a-f]{64}$')) { Fail 'Güvenlik kuralları özeti hesaplanamadı.' }
    $info = [ordered]@{
        Product = $script:Product; Version = $Version; InstalledAt = (Get-Date).ToString('s')
        InstallDir = $Root; Python = $Python; PythonVersion = $pyCheck; Port = $Port
        TaskName = $script:TaskName; RulesSha256 = $rulesDigest; LlamaCpp = $llamaInfo
        PreviousVersion = $(if ($existing) { $existing.Version } else { $null })
    }
    Write-Utf8NoBom (Join-Path $Root 'install.json') ($info | ConvertTo-Json -Depth 4)


    # -- 5b. Commerce Hunter -------------------------------------------------------------------
    Write-Step 'Commerce Hunter denetimi'  # install.json yazıldıktan sonra: güvenlik kuralları özeti doğrulanır
    Invoke-Native $py @('-m', 'alodbe', '--root', $Root, 'commerce', 'check') -LogFile $installLog -WorkingDirectory $app
    Invoke-Native $py @('-m', 'alodbe', '--root', $Root, 'assistant', 'check') -LogFile $installLog -WorkingDirectory $app
    Install-CommerceOptional $Root ([bool]$WithBrowser) ([bool]$WithML) $installLog ([bool]$WithVoice)
    if ($net -ne 'keep') { Set-CommerceSwitch $Root "network-$net" $installLog }
    Write-Ok "Commerce internet izni: $(if ((Get-CommerceNetwork $Root) -eq 'on') { 'AÇIK' } else { 'KAPALI' })"

    # Miras alınan izinler (ör. Authenticated Users: Modify) kaldırılır; LocalService yalnızca okur,
    # yalnızca data ve models klasörlerine yazabilir.
    Invoke-Native 'icacls.exe' @($Root, '/inheritance:r', '/grant:r', '*S-1-5-32-544:(OI)(CI)F', '*S-1-5-18:(OI)(CI)F',
                                 '*S-1-5-19:(OI)(CI)RX', '*S-1-5-32-545:(OI)(CI)RX', '/C', '/Q') -LogFile $installLog
    Invoke-Native 'icacls.exe' @((Join-Path $Root '*'), '/reset', '/T', '/C', '/Q') -LogFile $installLog
    foreach ($dir in @('data', 'models')) {
        Invoke-Native 'icacls.exe' @((Join-Path $Root $dir), '/grant', '*S-1-5-19:(OI)(CI)M', '/C', '/Q') -LogFile $installLog
    }
    Write-Ok 'İzinler: LocalService okuma; data ve models yazma'

    Write-Step "Zamanlanmış görev '$($script:TaskName)' kaydediliyor (LocalService)"
    $account = (New-Object Security.Principal.SecurityIdentifier 'S-1-5-19').Translate([Security.Principal.NTAccount]).Value
    $action = New-ScheduledTaskAction -Execute $py -Argument "-m alodbe --root `"$Root`" serve" -WorkingDirectory $app
    $trigger = New-ScheduledTaskTrigger -AtStartup
    $principal = New-ScheduledTaskPrincipal -UserId $account -LogonType ServiceAccount -RunLevel Limited
    $settings = New-ScheduledTaskSettingsSet -ExecutionTimeLimit ([TimeSpan]::Zero) -RestartCount 3 `
        -RestartInterval (New-TimeSpan -Minutes 1) -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries `
        -MultipleInstances IgnoreNew -StartWhenAvailable
    $settings.Priority = 7
    if (Get-ScheduledTask -TaskName $script:TaskName -ErrorAction SilentlyContinue) {
        Unregister-ScheduledTask -TaskName $script:TaskName -Confirm:$false
    }
    Register-ScheduledTask -TaskName $script:TaskName -Action $action -Trigger $trigger -Principal $principal `
        -Settings $settings -Description "ALODBE Native AI $Version - yerel Türkçe asistan (127.0.0.1:$Port)" | Out-Null
    Write-Ok 'Görev kaydedildi (açılışta başlar)'

    Write-Step 'Servis başlatılıyor'
    Start-ScheduledTask -TaskName $script:TaskName
    $health = Wait-Health $Port 90
    if (-not $health) { Fail "Servis 90 saniyede yanıt vermedi. Günlük: $logDir\alodbe.log" }
    Write-Ok "Sağlık: $($health.status) · bellek: $($health.memory_db) · Job Object: $($health.job_object)"
    if (-not $health.job_object) { Write-Warn2 'Job Object bellek sınırı etkin görünmüyor; diagnose.ps1 çıktısını inceleyin.' }
} catch {
    Write-Host ''
    Write-Host "KURULUM BAŞARISIZ: $($_.Exception.Message)" -ForegroundColor Red
    if ($upgrade -and $prevApp) {
        Write-Host 'Önceki sürüme geri dönülüyor...' -ForegroundColor Yellow
        try {
            $app = Join-Path $Root 'app'; $venv = Join-Path $Root 'venv'
            if (Test-Path -LiteralPath $app) { Remove-Item -LiteralPath $app -Recurse -Force }
            Rename-Item -LiteralPath $prevApp -NewName 'app'
            if ($prevVenv) {
                if (Test-Path -LiteralPath $venv) { Remove-Item -LiteralPath $venv -Recurse -Force }
                Rename-Item -LiteralPath $prevVenv -NewName 'venv'
            }
            if (Get-ScheduledTask -TaskName $script:TaskName -ErrorAction SilentlyContinue) { Start-ScheduledTask -TaskName $script:TaskName }
            Write-Host 'Önceki sürüm geri yüklendi ve başlatıldı.' -ForegroundColor Yellow
        } catch {
            Write-Host "Geri alma tamamlanamadı: $($_.Exception.Message). Yedekler: $Root\data\backups" -ForegroundColor Red
        }
    } elseif ($createdRoot) {
        Write-Host "Yarım kalan yeni kurulum kaldırılıyor: $Root" -ForegroundColor Yellow
        if (Get-ScheduledTask -TaskName $script:TaskName -ErrorAction SilentlyContinue) {
            Stop-OurTask $Root
            Unregister-ScheduledTask -TaskName $script:TaskName -Confirm:$false
        }
        $keepLogs = Join-Path $env:TEMP "alodbe-install-logs-$Stamp"
        if (Test-Path -LiteralPath $logDir) { Copy-Item -LiteralPath $logDir -Destination $keepLogs -Recurse -Force; Write-Host "Günlükler: $keepLogs" }
        Remove-Item -LiteralPath $Root -Recurse -Force -ErrorAction SilentlyContinue
    }
    exit 1
}

# Başarılı güncellemede yalnızca bu kurulumun eski app/venv kopyaları temizlenir.
Get-ChildItem -LiteralPath $Root -Directory -Filter 'app.prev-*' | Sort-Object Name -Descending | Select-Object -Skip 1 | Remove-Item -Recurse -Force
Get-ChildItem -LiteralPath $Root -Directory -Filter 'venv.prev-*' | Remove-Item -Recurse -Force

Write-Host ''
Write-Host 'KURULUM TAMAMLANDI' -ForegroundColor Green
Write-Host "  Panel      : http://127.0.0.1:$Port  (yalnızca bu sunucudan; uzaktan erişim için RDP kullanın)"
Write-Host "  Klasör     : $Root"
Write-Host "  Yönetim    : $Root\start.ps1 | stop.ps1 | backup.ps1 | healthcheck.ps1 | train.ps1 | diagnose.ps1 | update.ps1 | rollback.ps1 | uninstall.ps1"
Write-Host '  Commerce AI: panelde "Commerce AI" sekmesi. Önce Kaynaklar bölümünden kullanmak istediklerinizi onaylayın.'
Write-Host '  Ana sayfa  : 3D AI Ofis (10 karakter). Model yoksa Modeller ekranından lisans onayıyla indirin (ör. Qwen3 4B).'
Write-Host ''
exit 0
