@echo off
setlocal
chcp 65001 >nul
title Aftercare Assistant
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\start-local.ps1" %*
set "launcherExit=%errorlevel%"
if not "%launcherExit%"=="0" (
    echo.
    echo Startup failed. See the message above.
    pause
)
exit /b %launcherExit%
