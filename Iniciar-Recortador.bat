@echo off
rem Enciende el recortador de fondos de REVOLT (DEAL-STUDIO). Doble click.
rem La primera vez arma el entorno de Python y baja el modelo: tarda unos minutos.
cd /d "%~dp0"
title Recortador - REVOLT

powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0iniciar.ps1" %*

echo.
echo El recortador se detuvo. Puedes cerrar esta ventana.
pause
