@echo off
chcp 65001 >nul
title CartoApp - Chrome Bridge
cd /d "%~dp0"
echo ====================================================
echo   CartoApp - Chrome Bridge (Real Desktop)
echo ====================================================
echo.
python -u "%~dp0runner_client\dws_runner.py"
pause
