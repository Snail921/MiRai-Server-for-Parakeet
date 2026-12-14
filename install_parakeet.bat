@echo off
setlocal DisableDelayedExpansion
title MiRai Parakeet Setup
powershell.exe -NoLogo -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\install.ps1"
set "RESULT=%ERRORLEVEL%"
echo.
if not "%RESULT%"=="0" echo Setup did not finish. See the message above and logs\install.log.
pause
exit /b %RESULT%
