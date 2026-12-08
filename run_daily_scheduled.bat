@echo off
chcp 65001 >nul
setlocal EnableExtensions
rem Force UTF-8 stdio: stdout is redirected to a file below, where Windows Python
rem defaults to GBK and run_daily.py's print of child output raises UnicodeEncodeError.
set "PYTHONIOENCODING=utf-8"
set "ROOT=%~dp0"
set "PY=%ROOT%.venv\Scripts\python.exe"
set "LOGDIR=%ROOT%logs\scheduler"
if not exist "%LOGDIR%" mkdir "%LOGDIR%"
set "LOG=%LOGDIR%\scheduler.log"

>>"%LOG%" echo [%DATE% %TIME%] ==== scheduled run START ====
if not exist "%PY%" (
  >>"%LOG%" echo Python not found: %PY%
  exit /b 2
)

rem 允许透传参数，例如 run_daily_scheduled.bat --date 2026-12-05
"%PY%" "%ROOT%run_daily.py" %* >>"%LOG%" 2>&1
set "CODE=%ERRORLEVEL%"
>>"%LOG%" echo [%DATE% %TIME%] ==== scheduled run END exit=%CODE% ====
exit /b %CODE%
