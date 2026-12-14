@echo off
setlocal DisableDelayedExpansion
title MiRai Parakeet - Existing Windows Environment
powershell.exe -NoLogo -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\install-existing.ps1" %*
set "RESULT=%ERRORLEVEL%"
echo.
if not "%RESULT%"=="0" echo Setup did not finish. Read the messages above.
pause
exit /b %RESULT%
