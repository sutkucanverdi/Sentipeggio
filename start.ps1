# ChainPulse AI: one-command start on Windows (PowerShell 5.1 or newer).
#
#   powershell -ExecutionPolicy Bypass -File .\start.ps1
#
# On the first run it creates backend\.env with freshly generated secrets and asks for
# your optional Gemini key. Then it builds and starts everything with Docker and opens
# the panel. Running it again only restarts; your settings and data are kept.

$ErrorActionPreference = 'Stop'
Set-Location -Path $PSScriptRoot

$EnvFile = Join-Path $PSScriptRoot 'backend\.env'
$Example = Join-Path $PSScriptRoot 'backend\.env.example'
$ExampleJwt = 'fake-development-jwt-secret-change-me-please'
$ExampleMaster = 'Y2hhaW5wdWxzZS1kZXYtb25seS1mYWtlLWtleS0wMDA='
$WebPort = if ($env:WEB_HOST_PORT) { $env:WEB_HOST_PORT } else { '8080' }
$PanelUrl = "http://localhost:$WebPort"

function Get-RandomBytes([int]$Count) {
    $bytes = New-Object byte[] $Count
    $rng = [System.Security.Cryptography.RandomNumberGenerator]::Create()
    $rng.GetBytes($bytes)
    $rng.Dispose()
    return $bytes
}

function New-MasterKey { [Convert]::ToBase64String((Get-RandomBytes 32)) }

function New-JwtSecret {
    ([Convert]::ToBase64String((Get-RandomBytes 48))).Replace('+', '-').Replace('/', '_').TrimEnd('=')
}

function Set-EnvValue([string[]]$Lines, [string]$Name, [string]$Value) {
    $found = $false
    $result = foreach ($line in $Lines) {
        if ($line -match "^\s*$([regex]::Escape($Name))=") { $found = $true; "$Name=$Value" } else { $line }
    }
    if (-not $found) { $result += "$Name=$Value" }
    return , $result
}

function Save-Lines([string]$Path, [string[]]$Lines) {
    # UTF-8 without a byte-order mark, which Windows PowerShell 5.1 would add otherwise.
    $text = ($Lines -join "`n") + "`n"
    [System.IO.File]::WriteAllText($Path, $text, (New-Object System.Text.UTF8Encoding $false))
}

Write-Host ''
Write-Host 'ChainPulse AI' -ForegroundColor Cyan
Write-Host '-------------'

if (-not (Get-Command docker -ErrorAction SilentlyContinue)) {
    Write-Host 'Docker bulunamadi. Once Docker Desktop kurun: https://www.docker.com/products/docker-desktop/' -ForegroundColor Yellow
    exit 1
}
docker info *> $null
if ($LASTEXITCODE -ne 0) {
    Write-Host 'Docker calismiyor. Docker Desktop''i acip bir dakika bekleyin, sonra tekrar deneyin.' -ForegroundColor Yellow
    exit 1
}

if (-not (Test-Path $EnvFile)) {
    Write-Host 'Ilk kurulum: ayar dosyasi olusturuluyor (backend\.env).'
    $lines = [System.IO.File]::ReadAllLines($Example)
    $lines = Set-EnvValue $lines 'MASTER_ENCRYPTION_KEY' (New-MasterKey)
    $lines = Set-EnvValue $lines 'JWT_SECRET' (New-JwtSecret)

    Write-Host ''
    Write-Host 'Gemini API anahtari haberleri Turkce ozetler ve botun karar vermesini saglar.'
    Write-Host 'Ucretsiz alinir: https://aistudio.google.com/apikey  (bos birakip sonra da ekleyebilirsiniz)'
    $gemini = Read-Host 'Gemini API anahtari (Enter = atla)'
    if ($gemini.Trim()) { $lines = Set-EnvValue $lines 'GEMINI_API_KEY' $gemini.Trim() }

    Write-Host ''
    Write-Host 'Panele kaydolacaginiz e-posta adresi, belge ekleme gibi yonetici islemlerini acar.'
    $email = Read-Host 'E-posta (Enter = atla)'
    if ($email.Trim()) { $lines = Set-EnvValue $lines 'OPERATOR_EMAILS' $email.Trim().ToLower() }

    Save-Lines $EnvFile $lines
    Write-Host 'Ayar dosyasi hazir. Gizli anahtarlar sizin icin uretildi.' -ForegroundColor Green
}
else {
    # An older .env may still hold the public example secrets; the server refuses them.
    $lines = [System.IO.File]::ReadAllLines($EnvFile)
    $changed = $false
    foreach ($line in $lines) {
        if ($line -eq "JWT_SECRET=$ExampleJwt") { $lines = Set-EnvValue $lines 'JWT_SECRET' (New-JwtSecret); $changed = $true }
        if ($line -eq "MASTER_ENCRYPTION_KEY=$ExampleMaster") { $lines = Set-EnvValue $lines 'MASTER_ENCRYPTION_KEY' (New-MasterKey); $changed = $true }
    }
    if ($changed) {
        Save-Lines $EnvFile $lines
        Write-Host 'Ornek gizli anahtarlar yenileriyle degistirildi.' -ForegroundColor Green
    }
}

Write-Host ''
Write-Host 'Uygulama hazirlaniyor. Ilk calistirma birkac dakika surebilir...'
docker compose up -d --build
if ($LASTEXITCODE -ne 0) {
    Write-Host 'Baslatma basarisiz oldu. Ayrintilar icin: docker compose logs api' -ForegroundColor Red
    exit 1
}

Write-Host 'Panelin acilmasi bekleniyor...'
$ready = $false
for ($i = 0; $i -lt 90; $i++) {
    try {
        $response = Invoke-WebRequest -Uri "$PanelUrl/api/v1/system" -UseBasicParsing -TimeoutSec 3
        if ($response.StatusCode -eq 200) { $ready = $true; break }
    }
    catch { }
    Start-Sleep -Seconds 2
}

Write-Host ''
if ($ready) {
    Write-Host "Hazir: $PanelUrl" -ForegroundColor Green
    Start-Process $PanelUrl
}
else {
    Write-Host "Panel henuz yanit vermedi. Biraz sonra $PanelUrl adresini deneyin." -ForegroundColor Yellow
    Write-Host 'Kayitlar: docker compose logs -f api'
}
Write-Host 'Durdurmak icin:  docker compose down   (verileriniz silinmez)'
