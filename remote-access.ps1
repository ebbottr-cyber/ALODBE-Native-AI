<#
.SYNOPSIS
    ALODBE-Native-AI panelini telefondan açılabilir yapar (Tailscale ile, şifreli).
.DESCRIPTION
    Panel yine yalnızca 127.0.0.1:8765'te dinler; Windows Güvenlik Duvarı'nda port AÇILMAZ.
    Tailscale 'serve', yalnızca sizin Tailscale hesabınızdaki cihazlardan gelen HTTPS isteğini panele iletir.
    Tailscale Funnel (herkese açık internet) kullanılmaz; ALODBE Funnel isteklerini ayrıca reddeder.
    Uzaktan girişte şifre istenir (en az 10 karakter). Sunucunun kendisinden erişim şifresiz kalır.

    Kullanım (Yönetici PowerShell):
      powershell -NoProfile -ExecutionPolicy Bypass -File C:\ALODBE-Native-AI\remote-access.ps1            # aç
      powershell -NoProfile -ExecutionPolicy Bypass -File C:\ALODBE-Native-AI\remote-access.ps1 -Islem Kapat
      powershell -NoProfile -ExecutionPolicy Bypass -File C:\ALODBE-Native-AI\remote-access.ps1 -Islem Durum
      ... -Islem Ac -SifreyiKoru   (adres değişti, şifre aynı kalsın)
#>
[CmdletBinding()]
param(
    [ValidateSet('Ac', 'Kapat', 'Durum')][string]$Islem = 'Ac',
    [string]$InstallDir = '',
    [switch]$SifreyiKoru
)
$ErrorActionPreference = 'Stop'
$ScriptDir = if ($PSScriptRoot) { $PSScriptRoot } elseif ($MyInvocation.MyCommand.Path) { Split-Path -Parent $MyInvocation.MyCommand.Path } else { 'C:\ALODBE-Native-AI' }
$common = Join-Path $ScriptDir 'scripts\common.ps1'
if (-not (Test-Path -LiteralPath $common)) { $common = 'C:\ALODBE-Native-AI\scripts\common.ps1' }
. $common
Set-StrictMode -Version 2.0

$ServePort = 8765

function Find-Tailscale {
    $cmd = Get-Command tailscale.exe -ErrorAction SilentlyContinue
    if ($cmd) { return $cmd.Source }
    foreach ($p in @("$env:ProgramFiles\Tailscale\tailscale.exe", "${env:ProgramFiles(x86)}\Tailscale\tailscale.exe")) {
        if ($p -and (Test-Path -LiteralPath $p)) { return $p }
    }
    return $null
}

function Invoke-Tailscale([string]$Exe, [string[]]$Arguments) {
    $old = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    try { $out = & $Exe @Arguments 2>&1 | ForEach-Object { "$_" } } finally { $ErrorActionPreference = $old }
    return [pscustomobject]@{ Code = $LASTEXITCODE; Text = ($out -join "`n") }
}

function Invoke-Alodbe([string]$Root, [string[]]$Arguments, [object]$StdIn = $null) {
    $py = Join-Path $Root 'venv\Scripts\python.exe'
    $old = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    $oldEnc = $OutputEncoding
    Push-Location (Join-Path $Root 'app')
    try {
        if ($null -ne $StdIn) {
            $global:OutputEncoding = New-Object Text.UTF8Encoding $false
            $out = $StdIn | & $py -m alodbe --root $Root @Arguments 2>&1 | ForEach-Object { "$_" }
        } else {
            $out = & $py -m alodbe --root $Root @Arguments 2>&1 | ForEach-Object { "$_" }
        }
        $code = $LASTEXITCODE
    } finally {
        Pop-Location
        $global:OutputEncoding = $oldEnc
        $ErrorActionPreference = $old
    }
    if ($code -ne 0) { Fail ("ALODBE ayarı başarısız: " + ($out -join ' ')) }
    return (($out | Select-Object -Last 1) | ConvertFrom-Json)
}

function Restart-Alodbe([string]$Root, [int]$Port) {
    Write-Step 'ALODBE yeniden başlatılıyor (ayar yüklensin)'
    Stop-OurTask $Root
    Start-ScheduledTask -TaskName $script:TaskName
    $health = Wait-Health $Port 120
    if (-not $health) { Fail "Servis yanıt vermedi. Günlük: $Root\data\logs\alodbe.log" }
    Write-Ok "Çalışıyor · sürüm $($health.version)"
}

function Read-NewPassword {
    while ($true) {
        $a = Read-Host -AsSecureString 'Telefondan giriş şifresi (en az 10 karakter)'
        $b = Read-Host -AsSecureString 'Şifre (tekrar)'
        $pa = [Runtime.InteropServices.Marshal]::PtrToStringBSTR([Runtime.InteropServices.Marshal]::SecureStringToBSTR($a))
        $pb = [Runtime.InteropServices.Marshal]::PtrToStringBSTR([Runtime.InteropServices.Marshal]::SecureStringToBSTR($b))
        if ($pa -ne $pb) { Write-Warn2 'Şifreler aynı değil; tekrar deneyin.'; continue }
        if ($pa.Length -lt 10) { Write-Warn2 'Şifre en az 10 karakter olmalı.'; continue }
        return $pa
    }
}

Assert-Admin
$Root = Resolve-InstallRoot $InstallDir $ScriptDir
$info = Get-InstallInfo $Root
$Port = [int]$info.Port
if ($Port -ne $ServePort) { Write-Warn2 "Panel portu $Port; Tailscale adresi de bu portu kullanacak." ; $ServePort = $Port }
if (-not (Get-OurTask $Root)) { Fail "'$($script:TaskName)' görevi yok; önce install.ps1/update.ps1." }
$ts = Find-Tailscale

if ($Islem -eq 'Durum') {
    $st = Invoke-Alodbe $Root @('remote', 'status')
    Write-Host ("ALODBE uzaktan erişim: " + $(if ($st.enabled) { 'AÇIK' } else { 'KAPALI' }) + " · adres: " + (($st.hosts | ForEach-Object { "https://$($_):$ServePort" }) -join ', '))
    if ($ts) { Write-Host ((Invoke-Tailscale $ts @('serve', 'status')).Text) } else { Write-Host 'Tailscale kurulu değil.' }
    exit 0
}

if ($Islem -eq 'Kapat') {
    Write-Step 'Telefondan erişim kapatılıyor'
    if ($ts) {
        $r = Invoke-Tailscale $ts @('serve', "--https=$ServePort", 'off')
        if ($r.Code -eq 0) { Write-Ok "Tailscale serve ($ServePort) kapatıldı" } else { Write-Warn2 "Tailscale: $($r.Text)" }
    }
    $null = Invoke-Alodbe $Root @('remote', 'disable')
    Write-Ok 'ALODBE uzaktan erişim kapalı'
    Restart-Alodbe $Root $Port
    exit 0
}

# ---- Aç ------------------------------------------------------------------------------------------
Write-Host "ALODBE telefondan erişim kurulumu (Tailscale)" -ForegroundColor White
Write-Step 'Tailscale denetimi'
if (-not $ts) {
    Write-Host @"

Tailscale bu sunucuda kurulu değil. Ücretsizdir; şu adımları yapın:
  1. Sunucuda https://tailscale.com/download/windows adresinden Tailscale'i indirip kurun.
  2. Görev çubuğundaki Tailscale simgesinden 'Log in' ile oturum açın (Google/Microsoft/GitHub hesabı).
  3. Telefonunuza App Store / Google Play'den 'Tailscale' uygulamasını kurup AYNI hesapla girin.
  4. Bu betiği yeniden çalıştırın.
"@
    exit 1
}
$statusRaw = Invoke-Tailscale $ts @('status', '--json')
if ($statusRaw.Code -ne 0) { Fail "Tailscale durumu okunamadı: $($statusRaw.Text)" }
$status = $statusRaw.Text | ConvertFrom-Json
if ($status.BackendState -ne 'Running') {
    Fail "Tailscale bağlı değil (durum: $($status.BackendState)). Görev çubuğundaki Tailscale simgesinden oturum açın ve tekrar çalıştırın."
}
$dns = ([string]$status.Self.DNSName).TrimEnd('.').ToLowerInvariant()
if (-not $dns -or -not $dns.EndsWith('.ts.net')) {
    Fail "Sunucunun Tailscale adı bulunamadı. Tailscale yönetim panelinde (login.tailscale.com > DNS) MagicDNS'i açın."
}
Write-Ok "Tailscale bağlı · sunucu adı: $dns"

# Aynı portta başka bir Tailscale yönlendirmesi varsa dokunma.
$serveRaw = Invoke-Tailscale $ts @('serve', 'status', '--json')
if ($serveRaw.Code -eq 0 -and $serveRaw.Text.Trim() -and $serveRaw.Text.Trim() -ne '{}') {
    $serve = $serveRaw.Text | ConvertFrom-Json
    $key = "${dns}:$ServePort"
    $web = $null
    if ($serve.PSObject.Properties['Web'] -and $serve.Web.PSObject.Properties[$key]) { $web = $serve.Web.$key }
    if ($web) {
        $target = ($web | ConvertTo-Json -Depth 6)
        if ($target -notmatch [regex]::Escape("127.0.0.1:$Port")) {
            Fail "Tailscale'de $ServePort portu başka bir hedefe yönlendirilmiş; dokunulmadı. 'tailscale serve status' ile inceleyin."
        }
    }
    if ($serve.PSObject.Properties['AllowFunnel'] -and $serve.AllowFunnel.PSObject.Properties[$key] -and $serve.AllowFunnel.$key) {
        Fail "Bu port için Tailscale Funnel (herkese açık internet) açık görünüyor. Güvenlik için önce kapatın: tailscale funnel --https=$ServePort off"
    }
}

Write-Step 'Giriş şifresi'
$st = Invoke-Alodbe $Root @('remote', 'status')
if ($SifreyiKoru -and $st.password_set) {
    $null = Invoke-Alodbe $Root @('remote', 'enable', '--host', $dns, '--keep-password')
    Write-Ok 'Mevcut şifre korundu'
} else {
    $plain = Read-NewPassword
    try { $null = Invoke-Alodbe $Root @('remote', 'enable', '--host', $dns) $plain } finally { $plain = $null }
    Write-Ok 'Şifre özeti kaydedildi (PBKDF2; düz metin saklanmaz)'
}

Restart-Alodbe $Root $Port

Write-Step "Tailscale serve: https://${dns}:$ServePort -> http://127.0.0.1:$Port"
Write-Host '    (İlk kullanımda Tailscale HTTPS sertifikası onayı için bir bağlantı gösterebilir; açıp onaylayın.)'
# Çıktı canlı gösterilir: Tailscale onay bağlantısı verirse kullanıcı hemen görür.
$oldPref = $ErrorActionPreference
$ErrorActionPreference = 'Continue'
try { & $ts serve --bg "--https=$ServePort" "http://127.0.0.1:$Port" 2>&1 | ForEach-Object { "    $_" } | Out-Host; $serveCode = $LASTEXITCODE }
finally { $ErrorActionPreference = $oldPref }
if ($serveCode -ne 0) {
    Fail "Tailscale serve başlatılamadı. Tailscale yönetim panelinde DNS > HTTPS Certificates'ı etkinleştirip tekrar deneyin."
}
Write-Ok 'Tailscale yönlendirmesi etkin (yalnızca sizin cihazlarınız; Funnel kapalı)'

Write-Host ''
Write-Host 'TELEFONDAN AÇMA' -ForegroundColor Green
Write-Host '  1. Telefonda Tailscale uygulamasını açın ve sunucuyla aynı hesapla bağlanın (Connected).'
Write-Host "  2. Tarayıcıda açın:  https://${dns}:$ServePort" -ForegroundColor Green
Write-Host '  3. Belirlediğiniz şifreyle giriş yapın.'
Write-Host '  Kapatmak için: remote-access.ps1 -Islem Kapat'
