@echo off
chcp 65001 >nul
cd /d "%~dp0"
if not exist .venv\Scripts\python.exe (echo Lancez setup_windows.cmd. & pause & exit /b 1)
rem Enregistre la colonne Action du rapport (poubelle, postule, favori), l envoie au cloud et regenere le rapport.
set PYTHONUTF8=1
.venv\Scripts\python.exe trier.py
pause
