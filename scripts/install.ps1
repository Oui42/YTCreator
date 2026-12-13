<#
.SYNOPSIS
  Przygotowuje YTCreator do pracy jako osobny program: instaluje zależności, buduje interfejs,
  tworzy ikonę i skrót "YTCreator" na pulpicie (uruchamia program bez okna konsoli).
  Uruchom ponownie po aktualizacji kodu.
.PARAMETER StartMenu
  Dodatkowo utwórz skrót w menu Start.
.PARAMETER NoShortcut
  Nie twórz skrótu na pulpicie.
#>
param([switch]$StartMenu, [switch]$NoShortcut)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$backend = Join-Path $root "backend"
$frontend = Join-Path $root "frontend"
$env:UV_SYSTEM_CERTS = "1"  # use Windows certificate store (works behind antivirus/proxy TLS inspection)

function Write-Step($text) { Write-Host "==> $text" -ForegroundColor Cyan }

if (-not (Get-Command python -ErrorAction SilentlyContinue)) { throw "Brak Pythona 3.12+. Zainstaluj go z python.org." }
if (-not (Get-Command npm -ErrorAction SilentlyContinue)) { throw "Brak Node.js. Zainstaluj go z nodejs.org." }
python -m uv --version *> $null
if ($LASTEXITCODE -ne 0) {
    Write-Step "Instaluję uv (menedżer pakietów Pythona)"
    python -m pip install --user --quiet uv
}

Write-Step "Instaluję zależności programu"
python -m uv sync --project $backend --quiet
if ($LASTEXITCODE -ne 0) { throw "Instalacja zależności nie powiodła się." }

Write-Step "Buduję interfejs"
if (-not (Test-Path (Join-Path $frontend "node_modules"))) { npm --prefix $frontend install --no-fund --no-audit }
npm --prefix $frontend run build
if ($LASTEXITCODE -ne 0) { throw "Budowanie interfejsu nie powiodło się." }

Write-Step "Tworzę ikonę"
Push-Location $backend
try { $icon = (python -m uv run python -m app.desktop.icon).Trim() } finally { Pop-Location }

$pythonw = Join-Path $backend ".venv\Scripts\pythonw.exe"
if (-not (Test-Path $pythonw)) { throw "Nie znaleziono $pythonw" }

function New-Shortcut($path) {
    $shell = New-Object -ComObject WScript.Shell
    $lnk = $shell.CreateShortcut($path)
    $lnk.TargetPath = $pythonw
    $lnk.Arguments = "-m app.desktop"
    $lnk.WorkingDirectory = $backend
    $lnk.IconLocation = "$icon,0"
    $lnk.Description = "YTCreator — asystent twórcy YouTube"
    $lnk.Save()
    Write-Host "    Skrót: $path"
}

if (-not $NoShortcut) {
    Write-Step "Tworzę skrót na pulpicie"
    New-Shortcut (Join-Path ([Environment]::GetFolderPath("Desktop")) "YTCreator.lnk")
}
if ($StartMenu) {
    Write-Step "Tworzę skrót w menu Start"
    New-Shortcut (Join-Path ([Environment]::GetFolderPath("Programs")) "YTCreator.lnk")
}

Write-Host ""
Write-Host "Gotowe! Uruchamiaj YTCreator skrótem na pulpicie." -ForegroundColor Green
