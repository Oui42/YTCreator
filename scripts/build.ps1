<#
.SYNOPSIS
  Buduje samodzielny program YTCreator (dist\YTCreator\YTCreator.exe) i — jeśli jest Inno Setup —
  instalator dist\YTCreator-<wersja>-setup.exe. Użytkownik końcowy nie potrzebuje Pythona ani Node.
.PARAMETER NoInstaller
  Tylko folder z programem, bez instalatora.
#>
param([switch]$NoInstaller)

# native tools write progress/warnings to stderr; with "Stop" PowerShell 5.1 would treat that as an error
# when the output is redirected — failures are detected through $LASTEXITCODE instead
$ErrorActionPreference = "Continue"
$root = Split-Path -Parent $PSScriptRoot
$backend = Join-Path $root "backend"
$frontend = Join-Path $root "frontend"
$env:UV_SYSTEM_CERTS = "1"

function Write-Step($text) { Write-Host "==> $text" -ForegroundColor Cyan }

$version = (Select-String -Path (Join-Path $backend "app\__init__.py") -Pattern '__version__ = "(.+)"').Matches[0].Groups[1].Value
Write-Host "YTCreator $version"

Write-Step "Instaluję zależności (z narzędziami do budowania)"
python -m uv sync --project $backend --quiet
if ($LASTEXITCODE -ne 0) { throw "Instalacja zależności nie powiodła się." }

Write-Step "Buduję interfejs"
if (-not (Test-Path (Join-Path $frontend "node_modules"))) { npm --prefix $frontend install --no-fund --no-audit }
npm --prefix $frontend run build
if ($LASTEXITCODE -ne 0) { throw "Budowanie interfejsu nie powiodło się." }

Write-Step "Tworzę ikonę"
Push-Location $backend
try { python -m uv run python -m app.desktop.icon | Out-Null } finally { Pop-Location }

Write-Step "Pakuję program (PyInstaller) — to potrwa kilka minut"
Push-Location $backend
try {
    python -m uv run pyinstaller --noconfirm --clean `
        --distpath (Join-Path $root "dist") --workpath (Join-Path $root "build") `
        (Join-Path $root "packaging\ytcreator.spec")
    if ($LASTEXITCODE -ne 0) { throw "Pakowanie nie powiodło się." }
} finally { Pop-Location }
# PyInstaller's work folder holds a YTCreator.exe that cannot run (no _internal next to it) — remove it,
# so only the real program in dist\YTCreator is left
Remove-Item -Recurse -Force (Join-Path $root "build") -ErrorAction SilentlyContinue
Write-Host "    Program: $(Join-Path $root 'dist\YTCreator\YTCreator.exe')"

if ($NoInstaller) { return }
$iscc = @(
    (Join-Path $env:LOCALAPPDATA "Programs\Inno Setup 6\ISCC.exe"),
    (Join-Path ${env:ProgramFiles(x86)} "Inno Setup 6\ISCC.exe"),
    (Join-Path $env:ProgramFiles "Inno Setup 6\ISCC.exe")
) | Where-Object { $_ -and (Test-Path $_) } | Select-Object -First 1
if (-not $iscc) {
    Write-Host "Nie znaleziono Inno Setup 6 — pomijam instalator (folder dist\YTCreator działa bez niego)." -ForegroundColor Yellow
    return
}
Write-Step "Tworzę instalator (Inno Setup)"
& $iscc /Q "/DAppVersion=$version" (Join-Path $root "packaging\ytcreator.iss")
if ($LASTEXITCODE -ne 0) { throw "Tworzenie instalatora nie powiodło się." }
Write-Host "    Instalator: $(Join-Path $root "dist\YTCreator-$version-setup.exe")"
