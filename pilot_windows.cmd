@echo off
chcp 65001 >nul
cd /d "%~dp0"
if not exist .venv\Scripts\python.exe (echo Lance setup_windows.cmd d'abord. & pause & exit /b 1)
.venv\Scripts\python.exe terminal.py scan
if errorlevel 1 echo Scan incomplet ou erreur. Consulte output\scan.log et le fichier Excel s'il existe.
pause
