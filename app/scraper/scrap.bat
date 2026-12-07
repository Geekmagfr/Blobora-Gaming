@echo off
rem ============================================================================
rem  scrap.bat : lance le scraper (Windows)
rem  Utilisation : app\scraper\scrap.bat [--roms ROM-DEMO] [--systems switch2 nes] [--help]
rem  macOS, Linux : app/scraper/scrap.sh
rem ============================================================================
chcp 65001 >nul
cd /d "%~dp0..\.."
where py >nul 2>nul
if %errorlevel%==0 (set "PY=py -3") else (set "PY=python")
%PY% -c "import requests" 2>nul
if errorlevel 1 (
  echo Le module requests est absent. Installez-le : %PY% -m pip install requests
  exit /b 1
)
echo Scrap de la ludotheque
%PY% "app\scraper\scraper.py" %*
