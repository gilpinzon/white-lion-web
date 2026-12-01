@echo off
title White Lion Barberia & Care - Servidor Local
cd /d "%~dp0"

echo ===================================================
echo   WHITE LION BARBERIA ^& CARE - INICIANDO SERVIDOR
echo ===================================================
echo.

if not exist ".venv\Scripts\python.exe" (
    echo Creando entorno virtual...
    python -m venv .venv
)

echo Verificando dependencias...
".venv\Scripts\python.exe" -m pip install -q -r requirements.txt

echo.
echo Levantando servidor en http://127.0.0.1:8000
echo Panel Administrativo: http://127.0.0.1:8000/admin ^(PIN inicial: 1234^)
echo Presiona Ctrl+C para detener el servidor.
echo.

start "" "http://127.0.0.1:8000"
".venv\Scripts\python.exe" -m uvicorn app.main:app --host 127.0.0.1 --port 8000
pause
