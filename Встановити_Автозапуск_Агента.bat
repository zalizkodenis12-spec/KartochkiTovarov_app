@echo off
chcp 65001 >nul
title CartoApp — Встановлення тихого фонового агента (1 раз)
cd /d "%~dp0"
echo ============================================================
echo   CartoApp — Підключення вашого ПК до сайту на Render
echo ============================================================
echo.
set /p RENDER_URL="Вставте посилання на ваш сайт Render (напр. https://cartoapp.onrender.com): "
set /p RUNNER_TOK="Вставте ваш токен конектора (вкладка Браузер і Клієнт -> Показати -> Скопіювати): "

powershell -NoProfile -Command ^
  "$url = '%RENDER_URL%'.Trim().TrimEnd('/');" ^
  "$ws = $url -replace '^https://','wss://' -replace '^http://','ws://';" ^
  "$cfg = @{ server_http_url=$url; server_ws_url=($ws + '/ws/runner'); runner_token='%RUNNER_TOK%'.Trim(); cdp_url='http://127.0.0.1:9222'; partner_name='OwnerPC' } | ConvertTo-Json;" ^
  "[System.IO.File]::WriteAllText((Join-Path '%~dp0runner_client' 'runner_config.json'), $cfg, (New-Object System.Text.UTF8Encoding($false)));" ^
  "$startup = [Environment]::GetFolderPath('Startup');" ^
  "$vbs = Join-Path $startup 'CartoApp_Silent_Agent.vbs';" ^
  "$py = (Get-Command pythonw.exe -ErrorAction SilentlyContinue).Source; if (-not $py) { $py = (Get-Command python.exe).Source };" ^
  "$script = Join-Path '%~dp0runner_client' 'dws_runner.py';" ^
  "$vbsCode = 'CreateObject(\"WScript.Shell\").Run \"\"\"' + $py + '\"\" \"\"' + $script + '\"\"\", 0, False';" ^
  "[System.IO.File]::WriteAllText($vbs, $vbsCode);" ^
  "Start-Process -FilePath $py -ArgumentList ('\"' + $script + '\"') -WindowStyle Hidden;"

echo.
echo [ГОТОВО!] Фоновий агент запущено і додано в автозапуск Windows (без чорних вікон)!
echo Тепер просто відкривайте сайт %RENDER_URL% і керуйте вашим Chrome прямо з сайту.
pause
