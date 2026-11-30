# Arranca el recortador de REVOLT. La primera vez arma el entorno de Python
# (fuera de OneDrive, en %LOCALAPPDATA%\revolt-studio) y descarga el modelo.
$ErrorActionPreference = "Stop"
$home_dir = Join-Path $env:LOCALAPPDATA "revolt-studio"
$venv = Join-Path $home_dir "venv"
$python = Join-Path $venv "Scripts\python.exe"
$env:U2NET_HOME = Join-Path $home_dir "models"
Set-Location $PSScriptRoot

if (-not (Test-Path ".env")) {
  Write-Host "Falta el archivo .env: copia .env.example a .env y pon la SUPABASE_SERVICE_ROLE_KEY." -ForegroundColor Yellow
  exit 1
}

if (-not (Test-Path $python)) {
  Write-Host "Primera vez: creando el entorno de Python 3.11..." -ForegroundColor Cyan
  New-Item -ItemType Directory -Force $home_dir | Out-Null
  $uv = (Get-Command uv -ErrorAction SilentlyContinue).Source
  if (-not $uv) {
    py -m pip install --user --quiet uv
    $uv = "py -m uv"
  }
  if ($uv -eq "py -m uv") { py -m uv venv --python 3.11 $venv } else { & $uv venv --python 3.11 $venv }
  $env:VIRTUAL_ENV = $venv
  if ($uv -eq "py -m uv") { py -m uv pip install -r requirements.txt } else { & $uv pip install -r requirements.txt }
}

& $python -m studio @args
