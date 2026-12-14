@echo off
setlocal EnableExtensions
cd /d "%~dp0"
set "PYTHONPATH=%~dp0"
set "URL=http://127.0.0.1:8765"

where py >nul 2>&1
if errorlevel 1 (
  echo Python launcher "py" was not found. Install Python 3 and the py launcher.
  pause
  exit /b 1
)

py -3 -c "import urllib.request; urllib.request.urlopen(r'%URL%', timeout=1)" >nul 2>&1
if not errorlevel 1 (
  echo Already running at %URL%
  start "" "%URL%"
  exit /b 0
)

echo Starting coach advising at %URL%
start "Coach advising" cmd /k cd /d "%~dp0" ^& set "PYTHONPATH=%~dp0" ^& py -3 -m coach_app --host 127.0.0.1 --port 8765

set /a n=0
:wait
timeout /t 1 /nobreak >nul
set /a n+=1
py -3 -c "import urllib.request; urllib.request.urlopen(r'%URL%', timeout=1)" >nul 2>&1
if not errorlevel 1 goto open
if %n% geq 40 (
  echo The app did not open at %URL%.
  pause
  exit /b 1
)
goto wait

:open
start "" "%URL%"
exit /b 0
