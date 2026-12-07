@echo off
rem ============================================================================
rem  start_web-server.bat : lance la ludotheque (Windows)
rem  Utilisation : app\start_web-server.bat [port]     (defaut 8000, acces local seulement)
rem  macOS, Linux : app/start_web-server.sh
rem ============================================================================
chcp 65001 >nul
cd /d "%~dp0.."
set "PORT=8000"
if not "%~1"=="" set "PORT=%~1"
where py >nul 2>nul
if %errorlevel%==0 (set "PY=py -3") else (set "PY=python")
echo Ludotheque : http://localhost:%PORT%   (Ctrl+C pour arreter)
start "" cmd /c "timeout /t 2 /nobreak >nul & start http://localhost:%PORT%"
%PY% app\server.py --port %PORT%
