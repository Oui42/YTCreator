<#
.SYNOPSIS
  Uruchamia YTCreator: Ollamę (jeśli nie działa), backend i interfejs w przeglądarce.
.PARAMETER Dev
  Tryb deweloperski: backend z automatycznym przeładowaniem + serwer Vite (http://localhost:5173).
.PARAMETER NoBrowser
  Nie otwieraj przeglądarki.
#>
param([switch]$Dev, [switch]$NoBrowser)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$backend = Join-Path $root "backend"
$frontend = Join-Path $root "frontend"
$port = 8765
$env:UV_SYSTEM_CERTS = "1"  # use Windows certificate store (works behind antivirus/proxy TLS inspection)

function Write-Step($text) { Write-Host "==> $text" -ForegroundColor Cyan }

# --- Requirements -----------------------------------------------------------
if (-not (Get-Command python -ErrorAction SilentlyContinue)) { throw "Brak Pythona 3.12+. Zainstaluj go z python.org." }
if (-not (Get-Command npm -ErrorAction SilentlyContinue)) { throw "Brak Node.js. Zainstaluj go z nodejs.org." }
python -m uv --version *> $null
if ($LASTEXITCODE -ne 0) {
    Write-Step "Instaluję uv (menedżer pakietów Pythona)"
    python -m pip install --user --quiet uv
}

# --- Ollama -----------------------------------------------------------------
function Test-Ollama {
    try { Invoke-RestMethod -Uri "http://127.0.0.1:11434/api/version" -TimeoutSec 2 | Out-Null; return $true } catch { return $false }
}
if (-not (Test-Ollama)) {
    $ollama = (Get-Command ollama -ErrorAction SilentlyContinue).Source
    if (-not $ollama) { $ollama = Join-Path $env:LOCALAPPDATA "Programs\Ollama\ollama.exe" }
    if (Test-Path $ollama) {
        Write-Step "Uruchamiam Ollamę"
        Start-Process -FilePath $ollama -ArgumentList "serve" -WindowStyle Hidden
    } else {
        Write-Warning "Nie znaleziono Ollamy — AI nie zadziała. Zainstaluj ją z https://ollama.com"
    }
}

# --- Backend dependencies ---------------------------------------------------
Write-Step "Sprawdzam zależności backendu"
python -m uv sync --project $backend --quiet
if (-not (Test-Path (Join-Path $backend ".env"))) {
    Copy-Item (Join-Path $backend ".env.example") (Join-Path $backend ".env")
}

# --- Frontend -----------------------------------------------------------------
if (-not (Test-Path (Join-Path $frontend "node_modules"))) {
    Write-Step "Instaluję zależności interfejsu (jednorazowo)"
    npm --prefix $frontend install --no-fund --no-audit
}

if ($Dev) {
    Write-Step "Tryb deweloperski: Vite na http://localhost:5173"
    Start-Process -FilePath "powershell" -ArgumentList "-NoExit", "-Command", "npm --prefix '$frontend' run dev"
    $url = "http://localhost:5173"
} else {
    $dist = Join-Path $frontend "dist\index.html"
    $newest = Get-ChildItem (Join-Path $frontend "src"), (Join-Path $frontend "index.html") -Recurse -File |
        Sort-Object LastWriteTime -Descending | Select-Object -First 1
    if (-not (Test-Path $dist) -or $newest.LastWriteTime -gt (Get-Item $dist).LastWriteTime) {
        Write-Step "Buduję interfejs"
        npm --prefix $frontend run build
        if ($LASTEXITCODE -ne 0) { throw "Budowanie interfejsu nie powiodło się." }
    }
    $url = "http://127.0.0.1:$port"
}

# --- Browser + server ---------------------------------------------------------
if (-not $NoBrowser) {
    Start-Job -ScriptBlock {
        param($u, $p)
        for ($i = 0; $i -lt 60; $i++) {
            try { Invoke-RestMethod "http://127.0.0.1:$p/api/system/health" -TimeoutSec 1 | Out-Null; Start-Process $u; return } catch { Start-Sleep -Milliseconds 500 }
        }
    } -ArgumentList $url, $port | Out-Null
}

Write-Step "YTCreator działa: $url  (zamknij to okno albo Ctrl+C, żeby zakończyć)"
Push-Location $backend
try {
    $uvArgs = @("-m", "uv", "run", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", "$port")
    if ($Dev) { $uvArgs += "--reload" }
    python @uvArgs
} finally {
    Pop-Location
}
