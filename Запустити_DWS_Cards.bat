@echo off
chcp 65001 >nul
title DWS Cards — Автокомбайн карток товарів
cd /d "%~dp0"
echo ============================================================
echo   DWS Cards — DenisWeb Studio
echo   Запуск локального сервера та веб-панелі...
echo ============================================================
python main.py
pause
