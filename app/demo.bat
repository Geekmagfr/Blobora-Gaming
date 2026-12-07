@echo off
rem ============================================================================
rem  demo.bat : cree la ludotheque de demonstration ROM-DEMO (Windows)
rem  Utilisation : app\demo.bat            cree la demo
rem                app\demo.bat --remove   supprime ROM-DEMO
rem  macOS, Linux : app/demo.sh
rem ============================================================================
chcp 65001 >nul
cd /d "%~dp0.."
where py >nul 2>nul
if %errorlevel%==0 (set "PY=py -3") else (set "PY=python")
%PY% app\demo.py %*
