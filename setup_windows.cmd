@echo off
chcp 65001 >nul
cd /d "%~dp0"
where git >nul 2>nul || (echo Installer Git for Windows, puis relancer. & pause & exit /b 1)
py -3.12 --version || (echo Installer Python 3.12 avec le lanceur py, puis relancer. & pause & exit /b 1)
py -3.12 -m pip install uv || goto fail
if not exist jobfeed-upstream\requirements.lock (
  git clone https://github.com/mcs0002/jobfeed.git jobfeed-upstream || goto fail
)
py -3.12 -m uv venv --python 3.12 .venv || goto fail
py -3.12 -m uv pip sync --python .venv\Scripts\python.exe jobfeed-upstream\requirements.lock || goto fail
py -3.12 -m uv pip install --python .venv\Scripts\python.exe xlsxwriter || goto fail
.venv\Scripts\python.exe -m unittest discover -s tests -v || goto fail
echo Installation terminee. Lance ensuite pilot_windows.cmd.
pause
exit /b 0
:fail
echo Echec. Consultez le message ci-dessus.
pause
exit /b 1
