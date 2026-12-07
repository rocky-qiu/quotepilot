@echo off
rem QuotePilot one-click launcher: double click -> Web UI at http://127.0.0.1:8765
rem Keep this file PURE ASCII. cmd.exe parses .bat in the system codepage (GBK/936);
rem UTF-8 Chinese literals in the file itself will garble. chcp 65001 below only
rem makes the Python process's own Chinese output render correctly.
chcp 65001 >nul
cd /d "%~dp0"
title QuotePilot - AI RFQ-to-Quote Pipeline

rem Prefer WorkBuddy Python 3.13: PyMuPDF installed, PDF samples work.
rem Fallback to PATH python; last resort py -3 launcher.
set "PY=C:\Users\ASUS\.workbuddy\binaries\python\versions\3.13.12\python.exe"
if exist "%PY%" goto pyready
where python >nul 2>&1
if not errorlevel 1 (
    set "PY=python"
) else (
    set "PY=py"
    set "PYARGS=-3"
)
:pyready

rem Port already occupied? An earlier instance is still alive: do not start a
rem second one (would crash with "address already in use"). Just open the UI.
netstat -ano | findstr /R /C:"TCP.*127.0.0.1:8765.*LISTENING" >nul 2>&1
if not errorlevel 1 (
    echo QuotePilot is already running. Opening browser...
    start "" http://127.0.0.1:8765
    goto end
)

echo Starting QuotePilot, browser opens automatically.
echo Stop it with Ctrl+C in this window.
echo.
if "%PYARGS%"=="" (
    "%PY%" "%~dp0scripts\serve.py" --open
) else (
    "%PY%" %PYARGS% "%~dp0scripts\serve.py" --open
)

:end
echo.
pause
