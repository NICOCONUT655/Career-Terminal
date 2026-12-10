@echo off
chcp 65001 >nul
cd /d "%~dp0"
if not exist .venv\Scripts\python.exe (echo Lancez setup_windows.cmd. & pause & exit /b 1)
.venv\Scripts\python.exe terminal.py export
set "career_result=%errorlevel%"
pause
exit /b %career_result%
