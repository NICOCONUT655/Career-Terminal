@echo off
chcp 65001 >nul
cd /d "%~dp0"
if not exist .venv\Scripts\python.exe (echo Lancez setup_windows.cmd. & pause & exit /b 1)
rem Recupere les donnees collectees dans le cloud (sauvegarde locale prealable), puis regenere le rapport avec votre classeur de controle.
.venv\Scripts\python.exe sync_local.py || (echo Synchronisation impossible. & pause & exit /b 1)
.venv\Scripts\python.exe terminal.py export
pause
