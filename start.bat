@echo off
rem QuotePilot one-click launcher: double click -> Web UI at http://127.0.0.1:8765
rem KEEP THIS FILE PURE ASCII AND CRLF. cmd.exe needs CRLF; LF-only makes
rem goto/if blocks fail silently and the server never starts.
chcp 65001 >nul
cd /d "%~dp0"
title QuotePilot - AI RFQ-to-Quote Pipeline

rem Prefer WorkBuddy Python 3.13 (PyMuPDF installed). Fallback: PATH python, then py -3.
set "PY=C:\Users\ASUS\.workbuddy\binaries\python\versions\3.13.12\python.exe"
if exist "%PY%" goto pyready
where python >nul 2>&1
if not errorlevel 1 goto usepython
set "PY=py"
set "PYARGS=-3"
goto pyready
:usepython
set "PY=python"
:pyready

rem Port already bound? Reuse only if the app really answers /api/health.
netstat -ano | findstr /R /C:"TCP.*127.0.0.1:8765.*LISTENING" >nul 2>&1
if errorlevel 1 goto startserver

powershell -NoProfile -ExecutionPolicy Bypass -Command "try { $r = Invoke-WebRequest -UseBasicParsing -TimeoutSec 3 'http://127.0.0.1:8765/api/health'; if ($r.StatusCode -eq 200) { exit 0 } } catch {}; exit 1" >nul 2>&1
if not errorlevel 1 goto openonly

echo Port 8765 is held by a stale process - restarting it...
for /f "tokens=5" %%p in ('netstat -ano ^| findstr /R /C:"TCP.*127.0.0.1:8765.*LISTENING"') do taskkill /F /PID %%p >nul 2>&1
timeout /t 2 /nobreak >nul

:startserver
echo Starting QuotePilot, browser opens automatically.
echo Stop it with Ctrl+C in this window.
echo.
if "%PYARGS%"=="" (
    "%PY%" "%~dp0scripts\serve.py" --open
) else (
    "%PY%" %PYARGS% "%~dp0scripts\serve.py" --open
)
echo.
echo Server exited. Read the messages above for the reason.
goto end

:openonly
echo QuotePilot is already running. Opening browser...
start "" http://127.0.0.1:8765

:end
echo.
pause
