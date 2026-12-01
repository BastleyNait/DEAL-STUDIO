# Arranca el recortador de REVOLT. La primera vez arma el entorno de Python
# (fuera de OneDrive, en %LOCALAPPDATA%\revolt-studio) y descarga el modelo.
#
#   .\iniciar.ps1                     escucha los flyers del dashboard
#   .\iniciar.ps1 foto.jpg salida.png recorta una foto suelta

# uv escribe su progreso por stderr: con "Stop", PowerShell 5.1 lo toma como
# error y corta. Se revisa el código de salida de cada paso.
$ErrorActionPreference = "Continue"
$studioHome = Join-Path $env:LOCALAPPDATA "revolt-studio"
$venv = Join-Path $studioHome "venv"
$python = Join-Path $venv "Scripts\python.exe"
$env:U2NET_HOME = Join-Path $studioHome "models"
$env:PYTHONUTF8 = "1"
Set-Location $PSScriptRoot

function Stop-OnFailure([string]$step) {
  if ($LASTEXITCODE -ne 0) {
    Write-Host "Falló: $step (código $LASTEXITCODE)." -ForegroundColor Red
    exit 1
  }
}

function Invoke-Uv([string[]]$uvArgs) {
  $uv = (Get-Command uv -ErrorAction SilentlyContinue).Source
  if ($uv) { & $uv @uvArgs } else { & py -m uv @uvArgs }
}

if (-not (Test-Path ".env")) {
  Write-Host "Falta el archivo .env: copia .env.example a .env y pon la SUPABASE_SERVICE_ROLE_KEY." -ForegroundColor Yellow
  exit 1
}

if (-not (Test-Path $python)) {
  Write-Host "Primera vez: creando el entorno de Python 3.11 (unos minutos)..." -ForegroundColor Cyan
  New-Item -ItemType Directory -Force $studioHome | Out-Null
  if (-not (Get-Command uv -ErrorAction SilentlyContinue)) {
    & py -m pip install --user --quiet uv
    Stop-OnFailure "instalar uv"
  }
  Invoke-Uv @("venv", "--python", "3.11", $venv)
  Stop-OnFailure "crear el entorno de Python"
}

# Si requirements.txt cambió desde la última vez (p. ej. al pasar a la GPU),
# se actualizan las librerías.
$stamp = Join-Path $studioHome "requirements.sha256"
$hash = (Get-FileHash "requirements.txt" -Algorithm SHA256).Hash
$installed = if (Test-Path $stamp) { (Get-Content $stamp -Raw).Trim() } else { "" }
if ($installed -ne $hash) {
  Write-Host "Instalando/actualizando librerías..." -ForegroundColor Cyan
  $env:VIRTUAL_ENV = $venv
  # onnxruntime (solo CPU) y onnxruntime-directml (GPU) son el mismo módulo:
  # no pueden estar los dos. Si quedó el de CPU de antes, se saca.
  Invoke-Uv @("pip", "uninstall", "onnxruntime") 2>$null | Out-Null
  Invoke-Uv @("pip", "install", "-r", "requirements.txt")
  if ($LASTEXITCODE -ne 0) {
    # Que el próximo intento arme el entorno de cero.
    Remove-Item -Recurse -Force $venv -ErrorAction SilentlyContinue
    Stop-OnFailure "instalar las librerías"
  }
  Set-Content -Path $stamp -Value $hash -Encoding ascii
}

& $python -m studio @args
