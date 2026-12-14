@echo off
setlocal DisableDelayedExpansion
title MiRAI Parakeet OpenAI-Compatible Server
powershell.exe -NoLogo -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\start-server.ps1" %*
set "RESULT=%ERRORLEVEL%"
echo.
echo Server stopped. Exit code: %RESULT%
pause
exit /b %RESULT%
